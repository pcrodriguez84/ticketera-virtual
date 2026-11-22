from datetime import UTC, datetime

import pytest

from app.domain.event import EventStatus, validate_event_window


def test_validate_event_window_accepts_timezone_aware_dates() -> None:
    validate_event_window(
        datetime(2026, 12, 1, 18, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 20, 0, tzinfo=UTC),
    )


def test_validate_event_window_rejects_naive_dates() -> None:
    with pytest.raises(ValueError, match="timezone"):
        validate_event_window(
            datetime(2026, 12, 1, 18, 0),
            datetime(2026, 12, 1, 20, 0),
        )


def test_validate_event_window_rejects_invalid_range() -> None:
    with pytest.raises(ValueError, match="startsAt must be earlier than endsAt"):
        validate_event_window(
            datetime(2026, 12, 1, 20, 0, tzinfo=UTC),
            datetime(2026, 12, 1, 18, 0, tzinfo=UTC),
        )


def test_event_status_values() -> None:
    assert EventStatus.DRAFT.value == "DRAFT"
    assert EventStatus.PUBLISHED.value == "PUBLISHED"
