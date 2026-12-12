from typing import Protocol
from uuid import UUID

from app.schemas.event import EventList


class CatalogCacheError(Exception):
    """Cache unavailable or unusable; the caller can use the authoritative origin."""


class CatalogCache(Protocol):
    def current_generation(self) -> UUID: ...

    def invalidate(self) -> None: ...

    def get(self, generation: UUID, page: int, page_size: int) -> EventList | None: ...

    def put(self, generation: UUID, listing: EventList) -> None: ...
