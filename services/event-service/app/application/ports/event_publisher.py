from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.domain.outbox import OutboxMessageRecord


class PublishOutcome(StrEnum):
    ACKED = "ACKED"
    NACKED = "NACKED"
    RETURNED_UNROUTABLE = "RETURNED_UNROUTABLE"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class PublishResult:
    outcome: PublishOutcome
    error: str | None = None


class EventPublisher(Protocol):
    def publish(self, message: OutboxMessageRecord) -> PublishResult: ...

    def close(self) -> None: ...
