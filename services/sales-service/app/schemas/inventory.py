from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ZoneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["GENERAL", "NUMBERED"]
    capacity: int = Field(ge=1)
    seats: list[str] | None = None

    @field_validator("code", "name")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("seats")
    @classmethod
    def _validate_seat_labels(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        for seat in value:
            if not seat.strip():
                raise ValueError("seat code must not be blank")
            if len(seat) > 30:
                raise ValueError("seat code must be at most 30 characters")
        return value

    @model_validator(mode="after")
    def _validate_kind(self) -> "ZoneInput":
        if self.kind == "GENERAL":
            if self.seats:
                raise ValueError("GENERAL zones must not define seats")
            return self

        seats = self.seats or []
        if len(seats) != self.capacity:
            raise ValueError(
                f"NUMBERED zone {self.code} must have exactly {self.capacity} seats"
            )
        if len(set(seats)) != len(seats):
            raise ValueError(f"duplicate seat code in zone {self.code}")
        return self


class InventoryPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zones: list[ZoneInput] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_zone_codes(self) -> "InventoryPut":
        codes = [zone.code for zone in self.zones]
        if len(set(codes)) != len(codes):
            raise ValueError("duplicate zone code")
        return self


class Inventory(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    event_id: UUID = Field(alias="eventId")
    ready: bool
    zones: list[ZoneInput]


class ZoneAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    code: str
    kind: Literal["GENERAL", "NUMBERED"]
    capacity: int = Field(ge=0)
    available: int = Field(ge=0)
    available_seats: list[str] | None = Field(default=None, alias="availableSeats")


class Availability(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    event_id: UUID = Field(alias="eventId")
    zones: list[ZoneAvailability]


class InventoryReadiness(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    event_id: UUID = Field(alias="eventId")
    ready: bool
    reasons: list[str]
