from time import time
from uuid import UUID

import httpx

from app.application.ports.sales_readiness import (
    InventoryReadiness,
    SalesReadinessClient,
)
from app.application.ports.service_token_provider import ServiceTokenProvider
from app.core.config import Settings
from app.core.errors import AppError


class HttpSalesReadinessClient(SalesReadinessClient):
    def __init__(
        self,
        settings: Settings,
        token_provider: ServiceTokenProvider,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._token_provider = token_provider
        self._transport = transport

    def get_inventory_readiness(
        self, event_id: UUID, *, correlation_id: str
    ) -> InventoryReadiness:
        base_url = self._settings.sales_base_url.rstrip("/")
        if not self._settings.internal_url_allowed(base_url):
            raise AppError(503, "SALES_UNAVAILABLE", "Sales service unavailable")
        token = self._token_provider.get_token(correlation_id)
        url = f"{base_url}/internal/v1/events/{event_id}/inventory-readiness"
        headers = {
            "Authorization": f"Bearer {token.bearer}",
            "X-Correlation-ID": correlation_id,
            "Accept": "application/json",
        }
        try:
            with httpx.Client(
                timeout=self._settings.sales_readiness_timeout_seconds,
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.get(url, headers=headers)
                if response.status_code == 401 and time() >= token.expires_at:
                    # Ordinary acquisition already ignores expired entries and
                    # preserves a newer generation obtained by another request.
                    token = self._token_provider.get_token(correlation_id)
                    headers["Authorization"] = f"Bearer {token.bearer}"
                    response = client.get(url, headers=headers)
        except AppError:
            raise
        except (httpx.TimeoutException, httpx.RequestError):
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            ) from None
        except Exception:
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            ) from None

        if response.status_code != 200:
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            )

        try:
            payload = response.json()
        except ValueError:
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            ) from None

        if not isinstance(payload, dict):
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            )

        ready = payload.get("ready")
        payload_event_id = payload.get("eventId")
        if not isinstance(ready, bool) or not isinstance(payload_event_id, str):
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            )
        try:
            parsed_event_id = UUID(payload_event_id)
        except ValueError:
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            ) from None
        if parsed_event_id != event_id:
            raise AppError(
                status_code=503,
                code="SALES_UNAVAILABLE",
                message="Sales service unavailable",
            )

        return InventoryReadiness(event_id=event_id, ready=ready)
