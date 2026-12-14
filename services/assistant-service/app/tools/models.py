"""Tipos de frontera de tools.yaml. Los nombres JSON se conservan al despachar."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Projection(BaseModel):
    # No propagar campos nuevos/no declarados de Event o Sales.
    model_config = ConfigDict(extra="ignore", strict=True)


def unique(values: list):
    if len(set(values)) != len(values):
        raise ValueError("duplicate values")
    return values


Positive = Annotated[int, Field(ge=1)]
PageSize = Annotated[int, Field(ge=1, le=100)]
Count = Annotated[int, Field(ge=0)]
Cursor = Annotated[str, Field(min_length=1, max_length=1024)]


class ListEvents(Closed):
    page: Positive = 1
    pageSize: PageSize = 20


class ByEvent(Closed):
    eventId: UUID


class ByReservation(Closed):
    reservationId: UUID


class HistoryQuery(Closed):
    limit: PageSize = 20
    cursor: Cursor = Field(default=None)


class RecommendationQuery(Closed):
    query: str = Field(min_length=1, max_length=500)
    preferences: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        default_factory=list, max_length=10
    )
    limit: int = Field(default=3, ge=1, le=10)


class General(Closed):
    zoneCode: str
    quantity: Positive


class Numbered(Closed):
    zoneCode: str
    seatCodes: Annotated[list[str], Field(min_length=1), AfterValidator(unique)]


class Selection(ByEvent):
    selections: list[General | Numbered] = Field(min_length=1)


class Venue(Closed):
    name: str = Field(min_length=1, max_length=160)
    city: str = Field(min_length=1, max_length=120)
    address: Annotated[str, Field(max_length=300)] | None = Field(default=None)


class Event(Projection):
    id: UUID
    ownerId: UUID
    title: str
    description: Annotated[str, Field(max_length=5000)] | None = Field(default=None)
    startsAt: AwareDatetime
    endsAt: AwareDatetime
    venue: Venue
    status: Literal["PUBLISHED"]
    version: Positive
    createdAt: AwareDatetime
    updatedAt: AwareDatetime
    publishedAt: AwareDatetime | None = None


class EventPage(Projection):
    items: list[Event]
    page: Positive
    pageSize: PageSize
    total: Count


class Zone(Projection):
    code: str
    kind: Literal["GENERAL", "NUMBERED"]
    capacity: Count
    available: Count
    availableSeats: list[str] = Field(default=None)


class Availability(Projection):
    eventId: UUID
    zones: list[Zone]


class Ticket(Projection):
    id: UUID
    eventId: UUID
    zoneCode: str
    seatCode: str = Field(default=None)


class Purchase(Projection):
    id: UUID
    reservationId: UUID
    customerId: UUID
    status: Literal["CONFIRMED"]
    createdAt: AwareDatetime
    tickets: list[Ticket]


class HistoryPage(Closed):
    items: list[Purchase]
    nextCursor: Cursor | None


class Recommendation(ByEvent):
    title: str
    reason: str = Field(min_length=1)


class Recommendations(Closed):
    items: list[Recommendation] = Field(max_length=10)
    signals: Annotated[
        list[Literal["query", "preferences", "history"]], AfterValidator(unique)
    ]
    warnings: Annotated[
        list[
            Literal[
                "HISTORY_UNAVAILABLE",
                "LLM_UNAVAILABLE",
                "INDEX_STALE",
                "TOOL_UNAVAILABLE",
            ]
        ],
        AfterValidator(unique),
    ]
    correlationId: str


class ReserveDraft(Selection):
    actionId: UUID
    operation: Literal["reserve"]
    title: str
    expiresAt: AwareDatetime
    notice: Literal["Compra simulada · precio no informado"]


class PurchaseDraft(ReserveDraft):
    operation: Literal["purchase"]
    reservationId: UUID
