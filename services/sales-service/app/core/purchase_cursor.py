"""Opaque keyset cursors; ownership is also checked against Sales."""

import base64
import json
from datetime import datetime
from uuid import UUID

from app.core.errors import AppError


def encode_cursor(subject: UUID, created_at: datetime, purchase_id: UUID) -> str:
    value = [1, str(subject), created_at.isoformat(), str(purchase_id)]
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")


def decode_cursor(value: str, subject: UUID) -> tuple[datetime, UUID]:
    try:
        raw = base64.b64decode(
            value + "=" * (-len(value) % 4), altchars=b"-_", validate=True
        )
        parts = json.loads(raw)
        if not isinstance(parts, list) or len(parts) != 4:
            raise ValueError
        version, owner, date, identifier = parts
        if type(version) is not int or not all(
            isinstance(part, str) for part in (owner, date, identifier)
        ):
            raise ValueError
        stamp = datetime.fromisoformat(date)
        if version != 1 or owner != str(subject) or stamp.utcoffset() is None:
            raise ValueError
        return stamp, UUID(identifier)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise AppError(
            status_code=422, code="INVALID_CURSOR", message="Invalid cursor"
        ) from exc
