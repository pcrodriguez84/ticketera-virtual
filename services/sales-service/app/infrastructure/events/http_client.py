from datetime import datetime
from time import time
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.application.ports.event_catalog import EventSnapshot
from app.application.ports.service_token_provider import ServiceTokenProvider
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


def _unavailable() -> AppError:
    return AppError(
        status_code=503,
        code="EVENT_SERVICE_UNAVAILABLE",
        message="Event service unavailable",
    )


class HttpEventCatalogClient:
    def __init__(
        self,
        settings: Settings,
        token_provider: ServiceTokenProvider,
        transport: httpx.BaseTransport | None = None,
        clock=time,
    ) -> None:
        self._settings = settings
        self._token_provider = token_provider
        self._transport = transport
        self._clock = clock

    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot:
        if not self._settings.internal_url_allowed(
            self._settings.event_service_base_url
        ):
            raise _unavailable()
        base_url = self._settings.event_service_base_url.rstrip("/")
        url = f"{base_url}/internal/v1/events/{event_id}"

        try:
            token = self._token_provider.get_token(correlation_id)
            headers = {
                "Authorization": f"Bearer {token.bearer}",
                "X-Correlation-ID": correlation_id,
                "Accept": "application/json",
            }
            with httpx.Client(
                timeout=self._settings.event_service_timeout_seconds,
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.get(url, headers=headers)
                if response.status_code == 401 and self._clock() >= token.expires_at:
                    # The provider naturally ignores expired entries and keeps
                    # any newer generation obtained by another request.
                    token = self._token_provider.get_token(correlation_id)
                    headers["Authorization"] = f"Bearer {token.bearer}"
                    response = client.get(url, headers=headers)
        except AppError:
            raise
        except Exception:
            raise _unavailable() from None

        if response.status_code == 404:
            raise AppError(
                status_code=404,
                code="EVENT_NOT_FOUND",
                message="Event not found",
            )
        if response.status_code != 200:
            raise _unavailable()

        try:
            payload = _InternalEvent.model_validate(response.json())
        except (ValueError, ValidationError):
            raise _unavailable() from None

        if payload.id != event_id:
            raise _unavailable()

        return EventSnapshot(
            id=payload.id,
            owner_id=payload.owner_id,
            status=payload.status,
            version=payload.version,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
        )
