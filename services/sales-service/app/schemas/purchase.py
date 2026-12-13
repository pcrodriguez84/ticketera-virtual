from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.purchase import PurchaseStatus


class PurchaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    reservation_id: UUID = Field(alias="reservationId")


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: UUID
    event_id: UUID = Field(alias="eventId")
    zone_code: str = Field(alias="zoneCode")
    seat_code: str | None = Field(default=None, alias="seatCode")


class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: UUID
    reservation_id: UUID = Field(alias="reservationId")
    customer_id: UUID = Field(alias="customerId")
    status: PurchaseStatus
    created_at: datetime = Field(alias="createdAt")
    tickets: list[Ticket]


class PurchasePage(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    items: list[Purchase]
    next_cursor: str | None = Field(alias="nextCursor")
