from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

import httpx
from pydantic import AwareDatetime, BaseModel, Field

from app.application.catalog_sync import PublicDocument
from app.ports import CatalogUnavailable

Positive = Annotated[int, Field(strict=True, ge=1)]


class _Venue(BaseModel):
    name: str
    city: str


class _Event(BaseModel):
    id: UUID
    ownerId: UUID
    title: str
    description: str | None = None
    venue: _Venue
    startsAt: AwareDatetime
    endsAt: AwareDatetime
    createdAt: AwareDatetime
    updatedAt: AwareDatetime
    status: Literal["PUBLISHED", "DRAFT"]
    version: Positive

    def document(self):
        if self.status != "PUBLISHED":
            raise ValueError("Listado público contiene evento no publicado")
        text = "\n".join(
            (
                self.title,
                self.description or "",
                self.venue.name,
                self.venue.city,
                self.startsAt.isoformat(),
            )
        )
        return PublicDocument(self.id, self.version, text)


class _Page(BaseModel):
    page: Positive
    pageSize: Positive
    total: Annotated[int, Field(strict=True, ge=0)]
    items: list[_Event]


class _Error(BaseModel):
    code: str
    message: str
    correlationId: str


class HttpCatalog:
    def __init__(
        self, client: httpx.Client, correlation_id: str, *, budget: float | None = None
    ):
        self.client = client
        self.headers = {"X-Correlation-ID": correlation_id}
        self.budget = budget
        self.deadline = None

    def page(self, number: int, size: int) -> tuple[int, list[PublicDocument]]:
        response = self.client.get(
            "/v1/events",
            params={"page": number, "pageSize": size},
            headers=self.headers,
        )
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Respuesta de listado incompleta")
        page = _Page.model_validate(response.json())
        if (page.page, page.pageSize) != (number, size):
            raise ValueError("Paginación inesperada")
        return page.total, [event.document() for event in page.items]

    def published(self, event_id: UUID) -> _Event | None:
        try:
            return self._published(event_id)
        except (httpx.HTTPError, ValueError) as exc:
            raise CatalogUnavailable(isinstance(exc, httpx.TimeoutException)) from None

    def _published(self, event_id: UUID) -> _Event | None:
        timeout = self.client.timeout
        if self.budget is not None:
            if self.deadline is None:
                self.deadline = monotonic() + self.budget
            remaining = self.deadline - monotonic()
            if remaining <= 0:
                raise httpx.ReadTimeout("Verificación de catálogo agotada")
            timeout = httpx.Timeout(remaining)
        response = self.client.get(
            f"/v1/events/{event_id}", headers=self.headers, timeout=timeout
        )
        if response.status_code == 404:
            _Error.model_validate(response.json())
            return None
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Respuesta de detalle incompleta")
        event = _Event.model_validate(response.json())
        if event.id != event_id:
            raise ValueError("Detalle con identidad inesperada")
        return event if event.status == "PUBLISHED" else None

    def detail(self, event_id: UUID) -> PublicDocument | None:
        event = self._published(event_id)
        return event.document() if event else None
