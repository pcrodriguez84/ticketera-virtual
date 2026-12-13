import base64
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.core.errors import AppError
from app.core.purchase_cursor import decode_cursor, encode_cursor


def test_cursor_roundtrip_and_subject_binding():
    owner, identifier, stamp = uuid4(), uuid4(), datetime.now(UTC)
    cursor = encode_cursor(owner, stamp, identifier)
    assert decode_cursor(cursor, owner) == (stamp, identifier)
    with pytest.raises(AppError) as error:
        decode_cursor(cursor, uuid4())
    assert error.value.status_code == 422


@pytest.mark.parametrize("value", ["!", "e30", "bnVsbA", "W10", "abcdef"])
def test_cursor_rejects_malformed(value):
    with pytest.raises(AppError) as error:
        decode_cursor(value, uuid4())
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    "parts",
    [
        None,
        {},
        "abcd",
        [],
        [1, "owner", "date"],
        [True, "OWNER", "DATE", "ID"],
        [1.0, "OWNER", "DATE", "ID"],
        [1, {}, "DATE", "ID"],
        [1, "OWNER", [], "ID"],
        *[[1, "OWNER", "DATE", value] for value in (123, True, None, [], {})],
    ],
)
def test_cursor_rejects_json_types(parts):
    owner, identifier = uuid4(), uuid4()
    if isinstance(parts, list):
        parts = [
            str(owner)
            if part == "OWNER"
            else datetime.now(UTC).isoformat()
            if part == "DATE"
            else str(identifier)
            if part == "ID"
            else part
            for part in parts
        ]
    value = base64.urlsafe_b64encode(json.dumps(parts).encode()).decode()
    with pytest.raises(AppError) as error:
        decode_cursor(value, owner)
    assert error.value.status_code == 422
