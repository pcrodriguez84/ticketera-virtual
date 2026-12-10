from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.reservation import ReservationStatus


class ReservationSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    zone_code: str = Field(alias="zoneCode")
    quantity: int | None = Field(default=None, ge=1)
    seat_codes: list[str] | None = Field(default=None, alias="seatCodes", min_length=1)

    @model_validator(mode="after")
    def _validate_choice(self) -> "ReservationSelection":
        has_quantity = self.quantity is not None
        has_seats = self.seat_codes is not None
        if has_quantity == has_seats:
            raise ValueError(
                "selection must define exactly one of quantity or seatCodes"
            )
        if self.seat_codes is not None and len(set(self.seat_codes)) != len(
            self.seat_codes
        ):
            raise ValueError("seatCodes must not contain duplicates")
        return self


class ReservationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    event_id: UUID = Field(alias="eventId")
    selections: list[ReservationSelection] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_selections(self) -> "ReservationCreate":
        zone_codes = [selection.zone_code for selection in self.selections]
        if len(set(zone_codes)) != len(zone_codes):
            raise ValueError("zoneCode must not be repeated across selections")

        seat_codes = [
            seat_code
            for selection in self.selections
            for seat_code in (selection.seat_codes or [])
        ]
        if len(set(seat_codes)) != len(seat_codes):
            raise ValueError("seatCodes must not be repeated across selections")
        return self


class Reservation(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: UUID
    event_id: UUID = Field(alias="eventId")
    customer_id: UUID = Field(alias="customerId")
    status: ReservationStatus
    expires_at: datetime = Field(alias="expiresAt")
    selections: list[ReservationSelection]
