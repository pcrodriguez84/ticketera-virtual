from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class EventPublishedMessage:
    message_id: UUID
    event_id: UUID
    version: int
    occurred_at: datetime
    title: str
    starts_at: datetime
    ends_at: datetime
    venue: dict
    payload: dict


class PublishedEventRepository(Protocol):
    def register_inbox(
        self, message: EventPublishedMessage, *, received_at: datetime
    ) -> bool: ...

    def apply_projection(
        self, message: EventPublishedMessage, *, projected_at: datetime
    ) -> bool: ...
