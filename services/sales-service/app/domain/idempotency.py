from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class IdempotencyOperation(StrEnum):
    RESERVATION_CREATE = "RESERVATION_CREATE"
    PURCHASE_CREATE = "PURCHASE_CREATE"


class IdempotencyResult(StrEnum):
    RESERVATION_CREATED = "RESERVATION_CREATED"
    PURCHASE_CONFIRMED = "PURCHASE_CONFIRMED"
    PAYMENT_DECLINED = "PAYMENT_DECLINED"
    RESERVATION_EXPIRED = "RESERVATION_EXPIRED"
    RESERVATION_NOT_HELD = "RESERVATION_NOT_HELD"


RESULT_RESPONSE_STATUS: dict[IdempotencyResult, int] = {
    IdempotencyResult.RESERVATION_CREATED: 201,
    IdempotencyResult.PURCHASE_CONFIRMED: 201,
    IdempotencyResult.PAYMENT_DECLINED: 409,
    IdempotencyResult.RESERVATION_EXPIRED: 409,
    IdempotencyResult.RESERVATION_NOT_HELD: 409,
}

RESERVATION_TERMINAL_RESULTS = frozenset({IdempotencyResult.RESERVATION_CREATED})
PURCHASE_TERMINAL_RESULTS = frozenset(
    {
        IdempotencyResult.PURCHASE_CONFIRMED,
        IdempotencyResult.PAYMENT_DECLINED,
        IdempotencyResult.RESERVATION_EXPIRED,
        IdempotencyResult.RESERVATION_NOT_HELD,
    }
)


@dataclass(frozen=True, slots=True)
class IdempotencyRecord:
    id: UUID
    operation: IdempotencyOperation
    customer_id: UUID
    key: str
    request_hash: str
    result: IdempotencyResult
    response_status: int
    response_body: Mapping[str, Any]
    created_at: datetime
