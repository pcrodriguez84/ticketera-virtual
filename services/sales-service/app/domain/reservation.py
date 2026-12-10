from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ReservationStatus(StrEnum):
    HELD = "HELD"
    EXPIRED = "EXPIRED"
    CONSUMED = "CONSUMED"
    CANCELLED = "CANCELLED"


class ReservationValidationError(ValueError):
    pass


class InvalidSelectionError(ReservationValidationError):
    pass


class ReservationConflictError(ReservationValidationError):
    pass


class InsufficientCapacityError(ReservationConflictError):
    pass


class SeatUnavailableError(ReservationConflictError):
    pass


@dataclass(frozen=True, slots=True)
class ReservationSelectionDraft:
    zone_code: str
    quantity: int | None = None
    seat_codes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        has_quantity = self.quantity is not None
        has_seats = bool(self.seat_codes)
        if has_quantity == has_seats:
            raise ReservationValidationError(
                "selection must define exactly one of quantity or seat codes"
            )
        if has_quantity and self.quantity < 1:
            raise ReservationValidationError("quantity must be >= 1")
        if len(set(self.seat_codes)) != len(self.seat_codes):
            raise ReservationValidationError("duplicate seat code in selection")


@dataclass(frozen=True, slots=True)
class ReservationDraft:
    event_id: UUID
    customer_id: UUID
    selections: tuple[ReservationSelectionDraft, ...]

    def __post_init__(self) -> None:
        if not self.selections:
            raise ReservationValidationError("at least one selection is required")

        zone_codes = [selection.zone_code for selection in self.selections]
        if len(set(zone_codes)) != len(zone_codes):
            raise ReservationValidationError("duplicate zone code")

        seat_codes = [
            seat_code
            for selection in self.selections
            for seat_code in selection.seat_codes
        ]
        if len(set(seat_codes)) != len(seat_codes):
            raise ReservationValidationError("duplicate seat code across selections")


@dataclass(frozen=True, slots=True)
class Reservation:
    id: UUID
    event_id: UUID
    customer_id: UUID
    status: ReservationStatus
    expires_at: datetime
    selections: tuple[ReservationSelectionDraft, ...]
