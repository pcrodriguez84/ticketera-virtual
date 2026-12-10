import json
import re
from datetime import datetime
from importlib import resources
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from app.application.ports.published_events import EventPublishedMessage

EVENT_PUBLISHED_EVENT_TYPE = "event.published.v1"
_SCHEMA_FILENAME = "event.published.v1.schema.json"
_RFC3339_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?"
    r"(?:[Zz]|[+-]\d{2}:\d{2})$"
)


class InvalidEventPublishedMessage(ValueError):
    pass


def _load_schema() -> dict:
    schema_resource = resources.files("app.infrastructure.messaging").joinpath(
        "contracts", _SCHEMA_FILENAME
    )
    with schema_resource.open("r", encoding="utf-8") as schema_file:
        return json.load(schema_file)


EVENT_PUBLISHED_SCHEMA = _load_schema()
Draft202012Validator.check_schema(EVENT_PUBLISHED_SCHEMA)
EVENT_PUBLISHED_VALIDATOR = Draft202012Validator(
    EVENT_PUBLISHED_SCHEMA, format_checker=FormatChecker()
)


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


def _parse_datetime(value: str) -> datetime:
    if _RFC3339_DATETIME.fullmatch(value) is None:
        raise ValueError("date-time must follow RFC 3339")
    normalized = value[:10] + "T" + value[11:]
    if normalized[-1] in ("Z", "z"):
        normalized = normalized[:-1] + "+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("date-time must include a timezone")
    return parsed


def decode_event_published(
    body: bytes,
    *,
    message_id: str | None,
    event_type: str | None,
    content_type: str | None,
    content_encoding: str | None,
) -> EventPublishedMessage:
    if content_type is None or content_type.split(";", 1)[0].strip().lower() != (
        "application/json"
    ):
        raise InvalidEventPublishedMessage("unsupported content type")
    if content_encoding is not None and content_encoding.lower() != "utf-8":
        raise InvalidEventPublishedMessage("unsupported content encoding")
    if event_type != EVENT_PUBLISHED_EVENT_TYPE:
        raise InvalidEventPublishedMessage("unexpected event type")

    try:
        text = body.decode("utf-8")
        payload = json.loads(text, parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise InvalidEventPublishedMessage("invalid UTF-8 JSON body") from exc

    try:
        EVENT_PUBLISHED_VALIDATOR.validate(payload)
        parsed_message_id = UUID(payload["messageId"])
        parsed_event_id = UUID(payload["eventId"])
        occurred_at = _parse_datetime(payload["occurredAt"])
        starts_at = _parse_datetime(payload["data"]["startsAt"])
        ends_at = _parse_datetime(payload["data"]["endsAt"])
        if message_id is None or UUID(message_id) != parsed_message_id:
            raise InvalidEventPublishedMessage("AMQP and payload message IDs differ")
    except InvalidEventPublishedMessage:
        raise
    except (ValidationError, KeyError, TypeError, ValueError) as exc:
        raise InvalidEventPublishedMessage(
            "event payload violates its contract"
        ) from exc

    return EventPublishedMessage(
        message_id=parsed_message_id,
        event_id=parsed_event_id,
        version=payload["version"],
        occurred_at=occurred_at,
        title=payload["data"]["title"],
        starts_at=starts_at,
        ends_at=ends_at,
        venue=payload["data"]["venue"],
        payload=payload,
    )
