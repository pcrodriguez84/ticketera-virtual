import shutil
import subprocess
import time
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock, call
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.api.deps import (
    AuthenticatedUser,
    get_catalog_cache,
    get_current_user,
    get_event_repository,
)
from app.application.ports.catalog_cache import CatalogCache, CatalogCacheError
from app.application.ports.event_repository import EventRecord, EventRepository
from app.core.errors import AppError
from app.domain.event import EventStatus
from app.infrastructure.cache.redis_catalog import RedisCatalogCache
from app.main import app

URL = "/v1/events"


@pytest.fixture
def api(monkeypatch):
    repo = Mock(spec=EventRepository)
    now = datetime.now(UTC)
    first = EventRecord(
        uuid4(),
        uuid4(),
        "Zeta",
        None,
        now,
        now,
        {"name": "Teatro", "city": "La Plata"},
        EventStatus.PUBLISHED,
        1,
        now,
        now,
        now,
    )
    records = [first, replace(first, id=uuid4(), title="Alfa")]
    repo.list_published.side_effect = lambda page, size: (
        records[(page - 1) * size : page * size],
        len(records),
    )
    repo.list_by_owner.return_value = ([replace(first, status=EventStatus.DRAFT)], 1)
    repo.get_by_id.return_value = first
    monkeypatch.setitem(app.dependency_overrides, get_event_repository, lambda: repo)
    with TestClient(app) as client:
        yield client, repo


@pytest.fixture
def isolated_redis(tmp_path):
    binary = shutil.which("redis-server")
    if binary is None:
        pytest.skip("redis-server required for HTTP/Redis integration")
    socket = str(tmp_path / "redis.sock")
    with subprocess.Popen(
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
            str(tmp_path),
        ]
    ) as proc:
        try:
            with Redis(unix_socket_path=socket, socket_timeout=0.1) as client:
                for _ in range(100):
                    assert proc.poll() is None
                    try:
                        client.ping()
                        break
                    except RedisConnectionError:
                        time.sleep(0.02)
                else:
                    pytest.fail("Isolated Redis not ready")
                yield client
        finally:
            proc.terminate()


def test_http_disabled_miss_hit_and_page_isolation(api, isolated_redis, monkeypatch):
    client, repo = api
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: None)
    baseline = client.get(URL)
    cache = RedisCatalogCache(isolated_redis, 30)
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: cache)
    cold = client.get(URL, headers={"X-Correlation-ID": "cold"})
    hot = client.get(
        URL + "?mine=0&pageSize=020&page=01", headers={"X-Correlation-ID": "hot"}
    )
    assert baseline.status_code == cold.status_code == hot.status_code == 200
    assert baseline.content == cold.content == hot.content
    assert [e["title"] for e in hot.json()["items"]] == ["Zeta", "Alfa"]
    assert cold.headers["X-Correlation-ID"] == "cold"
    assert hot.headers["X-Correlation-ID"] == "hot"
    assert repo.list_published.call_args_list == [call(1, 20)] * 2

    for page, expected in [(1, ["Zeta"]), (2, ["Alfa"]), (3, [])]:
        url = f"{URL}?page={page}&pageSize=1"
        response = client.get(url)
        assert response.status_code == 200
        assert [e["title"] for e in response.json()["items"]] == expected
        assert response.json()["total"] == 2
        assert client.get(url).content == response.content
    assert repo.list_published.call_args_list[2:] == [call(i, 1) for i in (1, 2, 3)]

    key = f"catalog:v1:{cache.current_generation()}:1:20"
    isolated_redis.set(key, b"broken")
    assert client.get(URL).content == baseline.content
    assert repo.list_published.call_count == 6


def test_bypass_and_errors_do_not_touch_warm_cache(api, monkeypatch):
    client, repo = api
    cache = Mock(spec=CatalogCache)
    cache.get.return_value = None
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: cache)
    assert client.get(URL).status_code == 200
    cache.get.return_value = cache.put.call_args.args[1]
    cache.reset_mock()
    assert (
        client.get(URL, headers={"Authorization": "Basic invalid"}).status_code == 401
    )
    assert client.get(URL + "?mine=true").status_code == 401
    assert client.get(URL + "?pageSize=101").status_code == 422
    assert client.get(URL, headers={"Authorization": ""}).status_code == 200
    owner = repo.get_by_id.return_value.owner_id
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: AuthenticatedUser(user_id=owner, roles={"EVENT_OWNER"}),
    )
    assert client.get(URL, headers={"Authorization": "Bearer test"}).status_code == 200
    assert client.get(URL + "?mine=true").json()["items"][0]["status"] == "DRAFT"
    repo.list_by_owner.assert_called_once_with(owner, 1, 20)
    assert client.get(f"{URL}/{repo.get_by_id.return_value.id}").status_code == 200
    assert repo.list_published.call_count == 3
    assert not cache.mock_calls


@pytest.mark.parametrize("operation", ["current_generation", "get", "put"])
def test_cache_failure_preserves_origin_response(api, monkeypatch, operation):
    client, repo = api
    cache = Mock(spec=CatalogCache)
    cache.get.return_value = None
    getattr(cache, operation).side_effect = CatalogCacheError()
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: None)
    baseline = client.get(URL)
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: cache)
    fallback = client.get(URL)
    assert baseline.status_code == fallback.status_code == 200
    assert baseline.content == fallback.content
    assert repo.list_published.call_count == 2
    assert cache.put.call_count == int(operation == "put")


def test_origin_error_never_fills_page(api, monkeypatch):
    client, repo = api
    cache = Mock(spec=CatalogCache)
    cache.get.return_value = None
    monkeypatch.setitem(app.dependency_overrides, get_catalog_cache, lambda: cache)
    repo.list_published.side_effect = AppError(
        status_code=503, code="TEST", message="test"
    )
    response = client.get(URL, headers={"X-Correlation-ID": "origin-failed"})
    assert response.status_code == 503
    assert response.json()["correlationId"] == "origin-failed"
    cache.put.assert_not_called()
