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
    items: list[Purchase]
    next_cursor: str | None = Field(alias="nextCursor")


class PurchasePageQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=1024)
