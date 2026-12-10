from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class EventSnapshot:
    id: UUID
    owner_id: UUID
    status: str
    version: int
    starts_at: datetime
    ends_at: datetime | None


class EventCatalogClient(Protocol):
    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot: ...
