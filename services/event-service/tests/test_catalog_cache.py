import shutil
import subprocess
import time
from datetime import UTC, datetime
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from pydantic import ValidationError
from redis import Redis, RedisError
from redis.exceptions import TimeoutError as RedisTimeout

from app.application.ports.catalog_cache import CatalogCache, CatalogCacheError
from app.core.config import Settings
from app.infrastructure.cache.redis_catalog import RedisCatalogCache, open_catalog_cache
from app.schemas.event import Event, EventList


def listing(status="PUBLISHED"):
    now = datetime.now(UTC)
    item = Event(
        id=uuid4(),
        ownerId=uuid4(),
        title="Concierto",
        startsAt=now,
        endsAt=now,
        venue={"name": "Teatro", "city": "La Plata"},
        version=1,
        status=status,
        createdAt=now,
        updatedAt=now,
    )
    return EventList(items=[item], page=1, pageSize=20, total=1)


def test_disabled_never_constructs_client(monkeypatch):
    monkeypatch.delenv("CATALOG_CACHE_ENABLED", raising=False)
    with patch("app.infrastructure.cache.redis_catalog.Redis") as redis:
        with open_catalog_cache(Settings()) as cache:
            assert cache is None
        redis.assert_not_called()


def test_enabled_uses_external_settings_and_closes(monkeypatch):
    monkeypatch.setenv("CATALOG_CACHE_ENABLED", "true")
    monkeypatch.setenv("CATALOG_CACHE_HOST", "redis-test")
    monkeypatch.setenv("CATALOG_CACHE_PORT", "6380")
    monkeypatch.setenv("CATALOG_CACHE_TIMEOUT_MS", "25")
    with patch("app.infrastructure.cache.redis_catalog.Redis") as redis:
        with open_catalog_cache(Settings()) as cache:
            assert cache is not None
            cache.put(uuid4(), listing())
        kwargs = redis.call_args.kwargs
        assert (kwargs["host"], kwargs["port"]) == ("redis-test", 6380)
        assert kwargs["socket_timeout"] == kwargs["socket_connect_timeout"] == 0.025
        assert (
            redis.return_value.__enter__.return_value.set.call_args.kwargs["ex"] == 30
        )
        redis.return_value.__exit__.assert_called_once()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CATALOG_CACHE_TTL_SECONDS", "0"),
        ("CATALOG_CACHE_TIMEOUT_MS", "101"),
        ("CATALOG_CACHE_PORT", "65536"),
    ],
)
def test_invalid_config(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_adapter_translates_timeout_and_refuses_private_data():
    client = Mock(spec=Redis)
    cache = RedisCatalogCache(client, 30)
    generation = uuid4()
    with pytest.raises(CatalogCacheError):
        cache.put(generation, listing("DRAFT"))
    client.set.assert_not_called()
    client.set.side_effect = client.get.side_effect = RedisTimeout("sensitive")
    with pytest.raises(CatalogCacheError, match="^Unable to store catalog page$"):
        cache.put(generation, listing())
    with pytest.raises(CatalogCacheError, match="^Unable to read catalog page$"):
        cache.get(generation, 1, 20)


def test_real_redis(tmp_path, monkeypatch):
    binary = shutil.which("redis-server")
    if not binary:
        pytest.skip("redis-server required for isolated Unix socket test")
    socket = str(tmp_path / "cache.sock")
    process = subprocess.Popen(
        [
            binary,
            "--port",
            "0",
            "--unixsocket",
            socket,
            "--unixsocketperm",
            "700",
            "--save",
            "",
            "--appendonly",
            "no",
            "--dir",
            str(tmp_path),
        ]
    )
    try:
        with Redis(unix_socket_path=socket, socket_timeout=0.1) as client:
            for _ in range(100):
                assert process.poll() is None
                try:
                    if client.ping():
                        break
                except RedisError:
                    time.sleep(0.02)
            else:
                pytest.fail("Isolated redis-server did not start")
            monkeypatch.setenv("CATALOG_CACHE_TTL_SECONDS", "12")
            cache: CatalogCache = RedisCatalogCache(
                client, Settings().catalog_cache_ttl_seconds
            )
            generation = uuid4()
            key = f"catalog:v1:{generation}:1:20"
            expected = listing()
            assert cache.get(generation, 1, 20) is None
            cache.put(generation, expected)
            assert cache.get(generation, 1, 20) == expected
            assert 0 < client.ttl(key) <= 12
            assert cache.get(uuid4(), 1, 20) is None
            for raw in (
                b"bad json",
                listing("DRAFT").model_dump_json(by_alias=True),
                b'{"items":[],"page":2,"pageSize":20,"total":0}',
            ):
                client.set(key, raw)
                with pytest.raises(CatalogCacheError):
                    cache.get(generation, 1, 20)
            process.terminate()
            process.wait(timeout=3)
            with pytest.raises(CatalogCacheError):
                cache.get(generation, 1, 20)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
