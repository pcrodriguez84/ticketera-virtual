import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from app.infrastructure.messaging.event_published import (
    EVENT_PUBLISHED_EVENT_TYPE,
    InvalidEventPublishedMessage,
    decode_event_published,
)


def valid_payload(**overrides) -> dict:
    payload = {
        "messageId": str(uuid4()),
        "eventId": str(uuid4()),
        "version": 2,
        "occurredAt": "2026-12-09T12:00:00.123456Z",
        "data": {
            "title": "Evento publicado",
            "startsAt": "2026-12-10T20:00:00Z",
            "endsAt": "2026-12-10T22:00:00+00:00",
            "venue": {"name": "Teatro", "city": "La Plata"},
        },
    }
    payload.update(overrides)
    return payload


def decode(payload: dict, **metadata):
    values = {
        "message_id": payload["messageId"],
        "event_type": EVENT_PUBLISHED_EVENT_TYPE,
        "content_type": "application/json",
        "content_encoding": "utf-8",
    }
    values.update(metadata)
    return decode_event_published(json.dumps(payload).encode(), **values)


def test_valid_message_decodes_contract_and_optional_address() -> None:
    payload = valid_payload()

    message = decode(payload)

    assert str(message.message_id) == payload["messageId"]
    assert str(message.event_id) == payload["eventId"]
    assert message.version == 2
    assert message.occurred_at.microsecond == 123456
    assert message.venue == {"name": "Teatro", "city": "La Plata"}
    assert message.payload == payload


def test_packaged_schema_is_identical_to_shared_contract() -> None:
    root = Path(__file__).resolve().parents[3]
    shared = root / "docs/events/event.published.v1.schema.json"
    packaged = (
        root
        / "services/sales-service/app/infrastructure/messaging/contracts"
        / "event.published.v1.schema.json"
    )

    assert packaged.read_bytes() == shared.read_bytes()


@pytest.mark.parametrize(
    "path,value",
    [
        (("version",), 0),
        (("messageId",), "not-a-uuid"),
        (("eventId",), "not-a-uuid"),
        (("occurredAt",), "not-a-date"),
        (("occurredAt",), "2026-12-09 12:00:00Z"),
        (("data", "title"), "x"),
        (("data", "startsAt"), "2026-13-40T25:00:00Z"),
        (("data", "startsAt"), "2026-12-10T20:00:00"),
        (("data", "venue", "address"), None),
        (("data", "venue", "extra"), "not-allowed"),
        (("extra",), "not-allowed"),
    ],
)
def test_schema_and_formats_reject_invalid_payloads(path, value) -> None:
    payload = valid_payload()
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    with pytest.raises(InvalidEventPublishedMessage):
        decode(payload)


def test_missing_required_field_is_rejected() -> None:
    payload = valid_payload()
    del payload["data"]["venue"]["city"]

    with pytest.raises(InvalidEventPublishedMessage):
        decode(payload)


@pytest.mark.parametrize(
    "metadata",
    [
        {"content_type": "text/plain"},
        {"content_encoding": "utf-16"},
        {"event_type": "event.other.v1"},
        {"message_id": None},
        {"message_id": str(uuid4())},
    ],
)
def test_invalid_amqp_metadata_is_rejected(metadata) -> None:
    with pytest.raises(InvalidEventPublishedMessage):
        decode(valid_payload(), **metadata)


@pytest.mark.parametrize("body", [b"{", b"\xff", b'{"messageId":NaN}'])
def test_invalid_json_is_rejected(body) -> None:
    with pytest.raises(InvalidEventPublishedMessage):
        decode_event_published(
            body,
            message_id=str(uuid4()),
            event_type=EVENT_PUBLISHED_EVENT_TYPE,
            content_type="application/json",
            content_encoding="utf-8",
        )


def test_contract_validation_does_not_mutate_payload() -> None:
    payload = valid_payload()
    original = deepcopy(payload)

    decode(payload)

    assert payload == original
