from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy.orm import Session

from app.application.ports.published_events import (
    EventPublishedMessage,
    PublishedEventRepository,
)


class EventConsumptionResult(StrEnum):
    APPLIED = "APPLIED"
    DUPLICATE = "DUPLICATE"
    STALE = "STALE"


def consume_event_published(
    message: EventPublishedMessage,
    *,
    repo: PublishedEventRepository,
    session: Session,
    received_at: datetime | None = None,
) -> EventConsumptionResult:
    timestamp = received_at or datetime.now(UTC)
    with session.begin():
        inserted = repo.register_inbox(message, received_at=timestamp)
        if not inserted:
            return EventConsumptionResult.DUPLICATE

        applied = repo.apply_projection(message, projected_at=timestamp)
        if applied:
            return EventConsumptionResult.APPLIED
        return EventConsumptionResult.STALE
