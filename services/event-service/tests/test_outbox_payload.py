from datetime import UTC, datetime
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.application.ports.event_repository import EventRecord
from app.domain.event import EventStatus
from app.infrastructure.messaging.outbox_payload import (
    EVENT_PUBLISHED_SCHEMA,
    build_event_published_payload,
)


def _event_record():
    return EventRecord(
        id=uuid4(),
        owner_id=uuid4(),
        title="Concierto",
        description="desc",
        starts_at=datetime(2026, 12, 1, 20, 0, tzinfo=UTC),
        ends_at=datetime(2026, 12, 1, 23, 0, tzinfo=UTC),
        venue={"name": "Teatro", "city": "Bahia Blanca", "address": "Calle 1"},
        status=EventStatus.DRAFT,
        version=1,
        created_at=datetime(2026, 11, 22, tzinfo=UTC),
        updated_at=datetime(2026, 11, 22, tzinfo=UTC),
        published_at=None,
    )


def test_build_event_published_payload_matches_contract():
    event = _event_record()
    message_id = uuid4()
    occurred_at = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)

    payload = build_event_published_payload(
        message_id=message_id,
        event=event,
        occurred_at=occurred_at,
        aggregate_version=2,
    )

    Draft202012Validator(EVENT_PUBLISHED_SCHEMA).validate(payload)
    assert payload == {
        "messageId": str(message_id),
        "eventId": str(event.id),
        "version": 2,
        "occurredAt": "2026-11-22T12:00:00Z",
        "data": {
            "title": "Concierto",
            "startsAt": "2026-12-01T20:00:00Z",
            "endsAt": "2026-12-01T23:00:00Z",
            "venue": {"name": "Teatro", "city": "Bahia Blanca", "address": "Calle 1"},
        },
    }


def test_build_event_published_payload_omits_optional_address_when_absent():
    event = _event_record()
    event.venue = {"name": "Teatro", "city": "Bahia Blanca"}

    payload = build_event_published_payload(
        message_id=uuid4(),
        event=event,
        occurred_at=datetime(2026, 11, 22, 12, 0, tzinfo=UTC),
        aggregate_version=2,
    )

    Draft202012Validator(EVENT_PUBLISHED_SCHEMA).validate(payload)
    assert "address" not in payload["data"]["venue"]


def test_packaged_event_published_schema_is_loadable():
    import json
    from importlib import resources

    resource = resources.files("app.infrastructure.messaging").joinpath(
        "contracts", "event.published.v1.schema.json"
    )
    with resource.open("r", encoding="utf-8") as fh:
        packaged = json.load(fh)

    assert packaged["title"] == "event.published.v1"
    assert packaged["additionalProperties"] is False
    assert set(packaged["required"]) == {
        "messageId",
        "eventId",
        "version",
        "occurredAt",
        "data",
    }
