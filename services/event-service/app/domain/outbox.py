from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class OutboxStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SENT = "SENT"
    FAILED = "FAILED"


@dataclass(slots=True)
class OutboxMessageRecord:
    id: UUID
    aggregate_type: str
    aggregate_id: UUID
    event_type: str
    aggregate_version: int
    payload: dict
    status: OutboxStatus
    attempts: int
    available_at: datetime
    locked_at: datetime | None
    locked_by: str | None
    last_error: str | None
    correlation_id: str | None
    created_at: datetime
    published_at: datetime | None
