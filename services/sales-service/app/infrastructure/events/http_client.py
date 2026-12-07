from datetime import datetime
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.application.ports.event_catalog import EventSnapshot
from app.core.config import Settings
from app.core.errors import AppError


class _InternalEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: UUID
    owner_id: UUID = Field(alias="ownerId")
    status: str
    version: int = Field(ge=1)
    starts_at: datetime = Field(alias="startsAt")
    ends_at: datetime | None = Field(default=None, alias="endsAt")


class HttpEventCatalogClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot:
        token = self._settings.service_token.strip()
        if not token:
            raise AppError(
                status_code=503,
                code="EVENT_SERVICE_UNAVAILABLE",
                message="Event service unavailable",
            )

        base_url = self._settings.event_service_base_url.rstrip("/")
        url = f"{base_url}/internal/v1/events/{event_id}"
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Correlation-ID": correlation_id,
            "Accept": "application/json",
        }
        try:
            with httpx.Client(
                timeout=self._settings.event_service_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.get(url, headers=headers)
        except AppError:
            raise
        except (httpx.TimeoutException, httpx.RequestError):
            raise AppError(
                status_code=503,
                code="EVENT_SERVICE_UNAVAILABLE",
                message="Event service unavailable",
            ) from None
        except Exception:
            raise AppError(
                status_code=503,
                code="EVENT_SERVICE_UNAVAILABLE",
                message="Event service unavailable",
            ) from None

        if response.status_code == 404:
            raise AppError(
                status_code=404,
                code="EVENT_NOT_FOUND",
                message="Event not found",
            )
        if response.status_code != 200:
            raise AppError(
                status_code=503,
                code="EVENT_SERVICE_UNAVAILABLE",
                message="Event service unavailable",
            )

        try:
            payload = _InternalEvent.model_validate(response.json())
        except (ValueError, ValidationError):
            raise AppError(
                status_code=503,
                code="EVENT_SERVICE_UNAVAILABLE",
                message="Event service unavailable",
            ) from None

        if payload.id != event_id:
            raise AppError(
                status_code=503,
                code="EVENT_SERVICE_UNAVAILABLE",
                message="Event service unavailable",
            )

        return EventSnapshot(
            id=payload.id,
            owner_id=payload.owner_id,
            status=payload.status,
            version=payload.version,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
        )
