from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

from pydantic import ValidationError
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.application.ports.catalog_cache import CatalogCache, CatalogCacheError
from app.core.config import Settings
from app.domain.event import EventStatus
from app.schemas.event import EventList

GENERATION_KEY = "catalog:v1:generation"


def _key(generation: UUID, page: int, page_size: int) -> str:
    return f"catalog:v1:{generation}:{page}:{page_size}"


def _check_public(listing: EventList) -> None:
    if any(item.status != EventStatus.PUBLISHED for item in listing.items):
        raise CatalogCacheError("Non-public catalog entry")


class RedisCatalogCache:
    def __init__(self, client: Redis, ttl_seconds: int):
        self._client = client
        self._ttl = ttl_seconds

    def current_generation(self) -> UUID:
        key = GENERATION_KEY
        try:
            raw = self._client.get(key)
            if raw is None:
                candidate = uuid4()
                if self._client.set(key, str(candidate), nx=True):
                    return candidate
                raw = self._client.get(key)
            if raw is None:
                raise CatalogCacheError("Missing catalog generation")
            return UUID(raw.decode("ascii"))
        except (RedisError, ValueError):
            raise CatalogCacheError("Unable to read catalog generation") from None

    def invalidate(self) -> None:
        try:
            self._client.set(GENERATION_KEY, str(uuid4()))
        except RedisError:
            raise CatalogCacheError("Unable to invalidate catalog") from None

    def get(self, generation: UUID, page: int, page_size: int) -> EventList | None:
        try:
            raw = self._client.get(_key(generation, page, page_size))
            if raw is None:
                return None
            listing = EventList.model_validate_json(raw, strict=True)
        except (RedisError, ValidationError):
            raise CatalogCacheError("Unable to read catalog page") from None
        if (listing.page, listing.page_size) != (page, page_size):
            raise CatalogCacheError("Mismatched catalog page")
        _check_public(listing)
        return listing

    def put(self, generation: UUID, listing: EventList) -> None:
        _check_public(listing)
        try:
            self._client.set(
                _key(generation, listing.page, listing.page_size),
                listing.model_dump_json(by_alias=True),
                ex=self._ttl,
            )
        except RedisError:
            raise CatalogCacheError("Unable to store catalog page") from None


@contextmanager
def open_catalog_cache(settings: Settings) -> Iterator[CatalogCache | None]:
    if not settings.catalog_cache_enabled:
        yield None
        return
    timeout = settings.catalog_cache_timeout_ms / 1000
    with Redis(
        host=settings.catalog_cache_host,
        port=settings.catalog_cache_port,
        socket_timeout=timeout,
        socket_connect_timeout=timeout,
        retry=Retry(NoBackoff(), 0),
    ) as client:
        yield RedisCatalogCache(client, settings.catalog_cache_ttl_seconds)
