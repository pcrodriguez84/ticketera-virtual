import logging
import shutil
import subprocess
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.api.deps import (
    AuthenticatedUser,
    get_catalog_cache,
    get_event_repository,
)
from app.application.ports.catalog_cache import CatalogCache, CatalogCacheError
from app.application.ports.event_repository import EventRecord, EventRepository
from app.application.ports.sales_readiness import InventoryReadiness
from app.application.use_cases import events
from app.core.catalog_metrics import CatalogMetrics
from app.domain.event import EventStatus
from app.infrastructure.cache.redis_catalog import RedisCatalogCache
from app.main import app


def _record(title="Publicado", status=EventStatus.PUBLISHED):
    now = datetime.now(UTC)
    return EventRecord(
        id=uuid4(),
        owner_id=uuid4(),
        title=title,
        description=None,
        starts_at=now,
        ends_at=now + timedelta(hours=1),
        venue={"name": "Teatro", "city": "La Plata"},
        status=status,
        version=1,
        created_at=now,
        updated_at=now,
        published_at=now if status == EventStatus.PUBLISHED else None,
    )


def _start_redis(socket, directory):
    binary = shutil.which("redis-server")
    if binary is None:
        pytest.skip("redis-server required for isolated B3 integration")
    process = subprocess.Popen(
        [
            binary,
            "--unixsocket",
            socket,
            "--port",
            "0",
            "--save",
            "",
            "--appendonly",
            "no",
            "--dir",
            str(directory),
        ]
    )
    client = Redis(unix_socket_path=socket, socket_timeout=0.1)
    for _ in range(100):
        assert process.poll() is None
        try:
            client.ping()
            return process, client
        except RedisConnectionError:
            time.sleep(0.02)
    process.kill()
    process.wait()
    pytest.fail("Isolated Redis did not start")


def _stop_redis(process):
    process.terminate()
    process.wait(timeout=3)


@pytest.fixture
def redis_env(tmp_path):
    socket = str(tmp_path / "redis.sock")
    process, client = _start_redis(socket, tmp_path)
    state = {"process": process, "client": client, "socket": socket}
    try:
        yield state
    finally:
        client.close()
        if process.poll() is None:
            process.kill()
            process.wait()


@pytest.fixture
def pg_repo(migrated_database):
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE events.outbox_messages CASCADE"))
        conn.execute(text("TRUNCATE TABLE events.events CASCADE"))
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    try:
        from app.infrastructure.db.repositories.event_repository import (
            SqlAlchemyEventRepository,
        )

        yield SqlAlchemyEventRepository(session), engine
    finally:
        session.close()


class ReadySales:
    def get_inventory_readiness(self, event_id, *, correlation_id):
        return InventoryReadiness(event_id=event_id, ready=True)


def test_pg_origin_during_redis_outage(pg_repo, redis_env):
    repo, _ = pg_repo
    published = repo.create(_record())
    cache = RedisCatalogCache(redis_env["client"], 30)
    metrics = CatalogMetrics()

    def catalog():
        return events.list_events(
            page=1,
            page_size=20,
            mine=False,
            actor=None,
            repo=repo,
            cache=cache,
            metrics=metrics,
        )

    cold = catalog()
    assert [item.id for item in cold.items] == [published.id]
    assert catalog() == cold
    assert (metrics.misses, metrics.hits, metrics.origin_reads) == (1, 1, 1)
    _stop_redis(redis_env["process"])
    assert catalog() == cold
    assert metrics.errors >= 1 and metrics.origin_reads == 2


def test_ttl_expires_and_next_request_refills(redis_env):
    cache = RedisCatalogCache(redis_env["client"], 1)
    record = _record()
    repo = Mock(spec=EventRepository)
    repo.list_published.side_effect = lambda page, size: ([record], 1)
    metrics = CatalogMetrics()

    cold = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    warm = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    assert warm == cold
    assert (metrics.misses, metrics.hits, metrics.origin_reads) == (1, 1, 1)
    time.sleep(1.2)
    after_ttl = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    assert after_ttl == cold
    assert (metrics.misses, metrics.hits, metrics.origin_reads) == (2, 1, 2)


def test_post_commit_invalidation_and_rollback(pg_repo, redis_env, monkeypatch):
    repo, engine = pg_repo
    cache = RedisCatalogCache(redis_env["client"], 30)
    draft = repo.create(_record("A publicar", EventStatus.DRAFT))
    actor = AuthenticatedUser(user_id=draft.owner_id, roles={"EVENT_OWNER"})
    metrics = CatalogMetrics()

    before = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    assert before.total == 0
    first_generation = cache.current_generation()
    assert cache.get(first_generation, 1, 20) == before

    published = events.publish_event(
        draft.id,
        actor,
        repo,
        ReadySales(),
        correlation_id="publish-1",
        cache=cache,
        metrics=metrics,
    )
    assert published.status == EventStatus.PUBLISHED
    assert cache.current_generation() != first_generation
    assert (metrics.invalidations, metrics.errors) == (1, 0)
    refreshed = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    assert [item.id for item in refreshed.items] == [draft.id]
    assert metrics.misses == 2

    second = repo.create(_record("Con rollback", EventStatus.DRAFT))
    stable_generation = cache.current_generation()
    list_before = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
    )
    assert second.id not in [item.id for item in list_before.items]

    original = repo._to_outbox_model_dict

    def fail(*args, **kwargs):
        raise RuntimeError("outbox insert failed")

    monkeypatch.setattr(repo, "_to_outbox_model_dict", fail)
    with pytest.raises(RuntimeError, match="outbox insert failed"):
        events.publish_event(
            second.id,
            AuthenticatedUser(user_id=second.owner_id, roles={"EVENT_OWNER"}),
            repo,
            ReadySales(),
            correlation_id="publish-rollback",
            cache=cache,
            metrics=metrics,
        )
    monkeypatch.setattr(repo, "_to_outbox_model_dict", original)

    assert cache.current_generation() == stable_generation
    assert metrics.invalidations == 1
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, version FROM events.events WHERE id=:id"),
            {"id": second.id},
        ).one()
        outbox = conn.execute(
            text("SELECT COUNT(*) FROM events.outbox_messages WHERE aggregate_id=:id"),
            {"id": second.id},
        ).scalar_one()
    assert tuple(row) == ("DRAFT", 1)
    assert outbox == 0


def test_reader_cannot_repopulate_current_generation_with_stale_page(
    redis_env, monkeypatch
):
    inner = RedisCatalogCache(redis_env["client"], 30)
    stale = _record("Anterior")
    fresh = _record("Nuevo")
    records = [stale]
    repo = Mock(spec=EventRepository)
    repo.list_published.side_effect = lambda page, size: (list(records), len(records))
    read_old = threading.Event()
    allow_put = threading.Event()
    errors = []

    class PausingCache:
        def current_generation(self):
            return inner.current_generation()

        def invalidate(self):
            inner.invalidate()

        def get(self, generation, page, page_size):
            return inner.get(generation, page, page_size)

        def put(self, generation, listing):
            read_old.set()
            assert allow_put.wait(5)
            inner.put(generation, listing)

    cache = PausingCache()

    def read():
        try:
            events.list_events(
                page=1, page_size=20, mine=False, actor=None, repo=repo, cache=cache
            )
        except Exception as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    thread = threading.Thread(target=read)
    thread.start()
    assert read_old.wait(5)
    old_generation = inner.current_generation()
    records[:] = [fresh]
    inner.invalidate()
    assert inner.current_generation() != old_generation
    allow_put.set()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert not errors

    result = events.list_events(
        page=1, page_size=20, mine=False, actor=None, repo=repo, cache=cache
    )
    assert [item.title for item in result.items] == ["Nuevo"]
    assert inner.get(old_generation, 1, 20).items[0].title == "Anterior"


def test_redis_outage_keeps_catalog_and_publish_working_then_recovers(redis_env):
    process = redis_env["process"]
    cache = RedisCatalogCache(redis_env["client"], 30)
    repo = Mock(spec=EventRepository)
    records = [_record("Uno")]
    draft = replace(records[0], status=EventStatus.DRAFT, published_at=None)
    repo.list_published.side_effect = lambda page, size: (list(records), len(records))
    repo.get_by_id.return_value = draft
    repo.publish_draft_with_outbox.side_effect = lambda *a, **k: replace(
        draft, status=EventStatus.PUBLISHED
    )
    metrics = CatalogMetrics()
    first = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    assert first.total == 1

    _stop_redis(process)
    during = events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=cache,
        metrics=metrics,
    )
    assert during == first
    assert metrics.errors >= 1
    assert metrics.origin_reads == 2

    published = events.publish_event(
        draft.id,
        AuthenticatedUser(user_id=draft.owner_id, roles={"EVENT_OWNER"}),
        repo,
        ReadySales(),
        correlation_id="redis-down",
        cache=cache,
        metrics=metrics,
    )
    assert published.status == EventStatus.PUBLISHED
    assert metrics.invalidations == 0
    assert metrics.errors >= 2

    process2, client2 = _start_redis(
        redis_env["socket"], redis_env["socket"].rsplit("/", 1)[0]
    )
    redis_env["process"] = process2
    redis_env["client"] = client2
    try:
        recovered = events.list_events(
            page=1,
            page_size=20,
            mine=False,
            actor=None,
            repo=repo,
            cache=cache,
            metrics=metrics,
        )
        assert recovered == during
        hit_metrics = CatalogMetrics()
        events.list_events(
            page=1,
            page_size=20,
            mine=False,
            actor=None,
            repo=repo,
            cache=cache,
            metrics=hit_metrics,
        )
        assert hit_metrics.hits == 1
    finally:
        client2.close()
        _stop_redis(process2)


def test_metrics_distinguish_hit_miss_bypass_error_and_invalidation(redis_env):
    inner = RedisCatalogCache(redis_env["client"], 30)
    repo = Mock(spec=EventRepository)
    repo.list_published.return_value = ([_record()], 1)
    repo.list_by_owner.return_value = ([], 0)
    metrics = CatalogMetrics()

    events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=inner,
        metrics=metrics,
    )
    events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=inner,
        metrics=metrics,
    )
    events.list_events(
        page=1,
        page_size=20,
        mine=True,
        actor=AuthenticatedUser(user_id=uuid4(), roles={"EVENT_OWNER"}),
        repo=repo,
        cache=inner,
        metrics=metrics,
    )
    failing = Mock(spec=CatalogCache)
    failing.current_generation.side_effect = CatalogCacheError()
    events.list_events(
        page=1,
        page_size=20,
        mine=False,
        actor=None,
        repo=repo,
        cache=failing,
        metrics=metrics,
    )
    assert (
        metrics.hits,
        metrics.misses,
        metrics.bypass,
        metrics.errors,
        metrics.origin_reads,
    ) == (1, 1, 1, 1, 3)

    assert inner.current_generation()
    inner.invalidate()
    assert inner.current_generation()


def test_http_log_reports_catalog_metrics(redis_env, monkeypatch):
    repo = Mock(spec=EventRepository)
    repo.list_published.return_value = ([_record()], 1)
    cache = RedisCatalogCache(redis_env["client"], 30)
    monkeypatch.setitem(app.dependency_overrides, get_event_repository, lambda: repo)
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: cache)
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = Capture()
    logger = logging.getLogger("app.request")
    logger.addHandler(handler)
    try:
        with TestClient(app) as client:
            assert client.get("/v1/events").status_code == 200
            assert client.get("/v1/events").status_code == 200
    finally:
        logger.removeHandler(handler)
        app.dependency_overrides.pop(get_event_repository, None)
        app.dependency_overrides.pop(get_catalog_cache, None)

    metrics = [r.json_fields["catalog"] for r in records if hasattr(r, "json_fields")]
    assert metrics[-2]["misses"] == 1
    assert metrics[-1]["hits"] == 1
    assert metrics[-1]["origin_reads"] == 0
