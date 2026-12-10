from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime
from importlib import resources
from uuid import UUID

from jsonschema import Draft202012Validator

from app.application.ports.event_repository import EventRecord

EVENT_PUBLISHED_EVENT_TYPE = "event.published.v1"
_SCHEMA_FILENAME = "event.published.v1.schema.json"


def _load_schema() -> dict:
    schema_resource = resources.files("app.infrastructure.messaging").joinpath(
        "contracts", _SCHEMA_FILENAME
    )
    with schema_resource.open("r", encoding="utf-8") as fh:
        return json.load(fh)


EVENT_PUBLISHED_SCHEMA: dict = _load_schema()
EVENT_PUBLISHED_VALIDATOR = Draft202012Validator(EVENT_PUBLISHED_SCHEMA)


def build_event_published_payload(
    *,
    message_id: UUID,
    event: EventRecord,
    occurred_at: datetime,
    aggregate_version: int,
) -> dict:
    occurred = occurred_at.astimezone(UTC)
    venue = {
        "name": event.venue.get("name"),
        "city": event.venue.get("city"),
    }
    if event.venue.get("address") is not None:
        venue["address"] = event.venue.get("address")

    payload = {
        "messageId": str(message_id),
        "eventId": str(event.id),
        "version": aggregate_version,
        "occurredAt": occurred.isoformat().replace("+00:00", "Z"),
        "data": {
            "title": event.title,
            "startsAt": event.starts_at.astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z"),
            "endsAt": event.ends_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "venue": venue,
        },
    }
    validate_event_published_payload(payload)
    return payload


def validate_event_published_payload(payload: dict) -> None:
    errors = sorted(EVENT_PUBLISHED_VALIDATOR.iter_errors(payload), key=str)
    if errors:
        messages = "; ".join(error.message for error in errors[:3])
        raise ValueError(f"Invalid event.published.v1 payload: {messages}")


def schema_contract() -> dict:
    return deepcopy(EVENT_PUBLISHED_SCHEMA)
