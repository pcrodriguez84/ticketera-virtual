from typing import Annotated, Literal
from uuid import UUID

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.ports import HistoryUnavailable


class _Ticket(BaseModel):
    id: UUID
    eventId: UUID
    zoneCode: str


class _Purchase(BaseModel):
    id: UUID
    reservationId: UUID
    customerId: UUID
    status: Literal["CONFIRMED"]
    createdAt: AwareDatetime
    tickets: list[_Ticket]


class _Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[_Purchase] = Field(max_length=20)
    nextCursor: Annotated[str, Field(min_length=1, max_length=1024)] | None


class SalesHistory:
    def __init__(self, client: httpx.Client):
        self.client = client

    def recent(self, subject: UUID, token: str, cid: str) -> list[UUID]:
        try:
            response = self.client.get(
                "/v1/purchases",
                params={"limit": 20},
                headers={"Authorization": f"Bearer {token}", "X-Correlation-ID": cid},
            )
            if response.status_code != 200:
                raise HistoryUnavailable
            page = _Page.model_validate(response.json())
            if any(p.customerId != subject for p in page.items):
                raise HistoryUnavailable
            # Una compra no pesa más por tener varios tickets del mismo evento.
            return [
                event
                for p in page.items
                for event in dict.fromkeys(t.eventId for t in p.tickets)
            ]
        except (httpx.HTTPError, ValueError):
            raise HistoryUnavailable from None
