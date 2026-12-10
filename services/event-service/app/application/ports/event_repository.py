from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.event import EventStatus
from app.domain.outbox import OutboxMessageRecord


@dataclass(slots=True)
class EventRecord:
    id: UUID
    owner_id: UUID
    title: str
    description: str | None
    starts_at: datetime
    ends_at: datetime
    venue: dict
    status: EventStatus
    version: int
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None


class EventRepository(Protocol):
    def create(self, event: EventRecord) -> EventRecord: ...

    def get_by_id(self, event_id: UUID) -> EventRecord | None: ...

    def list_published(
        self, page: int, page_size: int
    ) -> tuple[list[EventRecord], int]: ...

    def list_by_owner(
        self, owner_id: UUID, page: int, page_size: int
    ) -> tuple[list[EventRecord], int]: ...

    def update(self, event: EventRecord) -> EventRecord: ...

    def publish_draft_with_outbox(
        self,
        event_id: UUID,
        *,
        expected_version: int,
        published_at: datetime,
        updated_at: datetime,
        outbox_message: OutboxMessageRecord,
    ) -> EventRecord | None: ...
