import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel

from app.domain.idempotency import IdempotencyRecord

CORRELATION_ID_FIELDS = ("correlationId", "correlation_id")


@dataclass(frozen=True, slots=True)
class IdempotentResponse:
    status_code: int
    body: dict[str, Any]


def canonical_request_payload(
    payload: BaseModel | Mapping[str, Any],
) -> dict[str, Any]:
    if isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json", by_alias=True, exclude_none=True)
    else:
        data = jsonable_encoder(payload, exclude_none=True)

    if not isinstance(data, dict):
        raise TypeError("payload must encode to a JSON object")

    data = dict(data)
    for field in CORRELATION_ID_FIELDS:
        data.pop(field, None)
    return data


def canonical_request_json(payload: BaseModel | Mapping[str, Any]) -> str:
    return json.dumps(
        canonical_request_payload(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def canonical_request_hash(payload: BaseModel | Mapping[str, Any]) -> str:
    canonical = canonical_request_json(payload)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def terminal_error_body(
    *,
    code: str,
    message: str,
    correlation_id: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "code": code,
        "message": message,
        "correlationId": correlation_id,
    }
    if details is not None:
        body["details"] = details
    return body


def rehydrate_idempotent_response(
    record: IdempotencyRecord,
    *,
    correlation_id: str,
) -> IdempotentResponse:
    body = deepcopy(dict(record.response_body))
    if record.response_status >= 400:
        body["correlationId"] = correlation_id
    return IdempotentResponse(status_code=record.response_status, body=body)
