from datetime import datetime
from enum import StrEnum


class EventStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


def validate_event_window(starts_at: datetime, ends_at: datetime) -> None:
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise ValueError("Event dates must include timezone information")
    if starts_at >= ends_at:
        raise ValueError("startsAt must be earlier than endsAt")
