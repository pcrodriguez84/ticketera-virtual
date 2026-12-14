from collections.abc import Callable
from typing import Protocol
from uuid import UUID

import httpx
from pydantic import BaseModel

from .context import ToolContext, ToolError


class PublicDetail(Protocol):
    def published(self, event_id: UUID) -> BaseModel | None: ...


def _get(
    client: httpx.Client,
    path: str,
    ctx: ToolContext,
    service: str,
    *,
    params=None,
    private=False,
):
    headers = {"X-Correlation-ID": ctx.correlationId}
    if private:
        headers["Authorization"] = f"Bearer {ctx.bearer}"
    try:
        response = client.get(
            path, params=params, headers=headers, follow_redirects=False
        )
        if response.status_code == 200:
            return response.json()
        codes = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            422: "VALIDATION_ERROR",
        }
        if response.status_code in codes:
            raise ToolError(
                response.status_code,
                codes[response.status_code],
                "Consulta rechazada",
                ctx,
            )
        if response.status_code == 504:
            raise ToolError(504, f"{service}_TIMEOUT", "Tiempo de espera agotado", ctx)
    except httpx.TimeoutException:
        raise ToolError(
            504, f"{service}_TIMEOUT", "Tiempo de espera agotado", ctx
        ) from None
    except (httpx.HTTPError, ValueError):
        pass
    raise ToolError(503, f"{service}_UNAVAILABLE", "Consulta no disponible", ctx)


class CatalogReads:
    def __init__(
        self,
        client: httpx.Client,
        catalog_factory: Callable[[httpx.Client, str], PublicDetail],
    ):
        self._client, self._catalog = client, catalog_factory

    def list_events(self, args, ctx):
        return _get(self._client, "/v1/events", ctx, "CATALOG", params=args)

    def get_event(self, args, ctx):
        # HttpCatalog.published (A) already checks public visibility and identity.
        try:
            event = self._catalog(self._client, ctx.correlationId).published(
                UUID(args["eventId"])
            )
        except Exception as exc:
            # CatalogUnavailable from A exposes timed_out, without upstream bodies.
            if getattr(exc, "timed_out", False):
                raise ToolError(
                    504, "CATALOG_TIMEOUT", "Tiempo de espera agotado", ctx
                ) from None
            raise ToolError(
                503, "CATALOG_UNAVAILABLE", "Evento no verificable", ctx
            ) from None
        if event is None:
            raise ToolError(404, "EVENT_NOT_FOUND", "Evento no disponible", ctx)
        return event.model_dump(mode="json", exclude_none=True)


class SalesReads:
    def __init__(self, client: httpx.Client):
        self._client = client

    def get_availability(self, args, ctx):
        return _get(
            self._client, f"/v1/events/{args['eventId']}/availability", ctx, "SALES"
        )

    def get_my_history(self, args, ctx):
        return _get(
            self._client, "/v1/purchases", ctx, "SALES", params=args, private=True
        )
