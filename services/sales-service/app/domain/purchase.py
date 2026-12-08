from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class PurchaseStatus(StrEnum):
    CONFIRMED = "CONFIRMED"


class PaymentDecision(StrEnum):
    APPROVED = "APPROVED"
    DECLINED = "DECLINED"


class PurchaseStateError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Ticket:
    id: UUID
    event_id: UUID
    zone_code: str
    seat_code: str | None = None


@dataclass(frozen=True, slots=True)
class Purchase:
    id: UUID
    reservation_id: UUID
    customer_id: UUID
    status: PurchaseStatus
    created_at: datetime
    tickets: tuple[Ticket, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class PurchaseDraft:
    reservation_id: UUID
