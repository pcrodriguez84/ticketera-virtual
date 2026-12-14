"""Internal, closed dispatch; no tool can reach a Sales write client."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic_core import to_json

from . import models as m
from .context import Handler, ToolContext, ToolError
from .reads import CatalogReads, SalesReads


class RegistryPort(Protocol):
    def register(self, name: str, handler: Handler) -> None: ...


def recommendation_handler(recommend: Callable) -> Handler:
    """Adapt A's app.state.recommend; the ranker returns native UUIDs."""

    def invoke(args, ctx):
        try:
            return recommend(
                args["query"],
                args["preferences"],
                args["limit"],
                ctx.subject,
                ctx.bearer,
                ctx.correlationId,
            )
        except httpx.TimeoutException:
            raise ToolError(
                504, "CATALOG_TIMEOUT", "Tiempo de espera agotado", ctx
            ) from None
        except Exception as exc:
            # ServiceError from A; keep stable status/code, not private details.
            if getattr(exc, "status", None) in (401, 403, 422, 503, 504):
                raise ToolError(
                    exc.status, exc.code, "Recomendaciones no disponibles", ctx
                ) from None
            raise

    return invoke


@dataclass(frozen=True)
class Dependencies:
    catalog: CatalogReads
    history: SalesReads
    recommend: Handler
    prepare_reservation: Handler | None = None
    prepare_purchase: Handler | None = None


_TYPES = {
    "list_events": (m.ListEvents, m.EventPage),
    "get_event": (m.ByEvent, m.Event),
    "get_availability": (m.ByEvent, m.Availability),
    "get_my_history": (m.HistoryQuery, m.HistoryPage),
    "get_recommendations": (m.RecommendationQuery, m.Recommendations),
    "prepare_reservation": (m.Selection, m.ReserveDraft),
    "prepare_purchase": (m.ByReservation, m.PurchaseDraft),
}


class Registry:
    def __init__(self):
        self._handlers: dict[str, Handler] = {}

    def register(self, name: str, handler: Handler):
        if name not in _TYPES or name in self._handlers:
            raise ValueError("Unknown or duplicate tool")
        self._handlers[name] = handler

    def invoke(self, call: dict, ctx: ToolContext):
        if (
            not isinstance(call, dict)
            or call.keys() != {"name", "args"}
            or not isinstance(call["name"], str)
            or call["name"] not in self._handlers
        ):
            raise ToolError(422, "VALIDATION_ERROR", "Herramienta inválida", ctx)
        return self._handlers[call["name"]](call["args"], ctx)


def _handler(name, fn):
    input_type, output_type = _TYPES[name]

    def invoke(args, ctx):
        if not ctx.bearer or not ctx.subject:
            raise ToolError(401, "UNAUTHORIZED", "Se requiere sesión", ctx)
        if "CUSTOMER" not in ctx.roles:
            raise ToolError(403, "FORBIDDEN", "Se requiere rol CUSTOMER", ctx)
        try:
            query = input_type.model_validate_json(json.dumps(args))
            args = query.model_dump(mode="json", exclude_none=True)
        except (TypeError, ValueError):
            raise ToolError(
                422, "VALIDATION_ERROR", "Argumentos inválidos", ctx
            ) from None
        if fn is None:
            raise ToolError(503, "TOOL_UNAVAILABLE", "Herramienta no disponible", ctx)
        try:
            result = output_type.model_validate_json(to_json(fn(args, ctx)))
            if isinstance(result, m.HistoryPage):
                if len(result.items) > query.limit or any(
                    p.customerId != ctx.subject for p in result.items
                ):
                    raise ValueError("Invalid history page")
            if isinstance(result, m.EventPage) and (
                (result.page, result.pageSize) != (query.page, query.pageSize)
                or len(result.items) > query.pageSize
            ):
                raise ValueError("Invalid catalog page")
            if isinstance(result, m.Event) and result.id != query.eventId:
                raise ValueError("Invalid event")
            if isinstance(result, m.Availability) and result.eventId != query.eventId:
                raise ValueError("Invalid event")
            if isinstance(query, m.Selection) and (
                result.eventId != query.eventId or result.selections != query.selections
            ):
                raise ValueError("Invalid proposal")
            if (
                isinstance(result, m.PurchaseDraft)
                and result.reservationId != query.reservationId
            ):
                raise ValueError("Invalid reservation")
            if isinstance(result, m.Recommendations) and (
                result.correlationId != ctx.correlationId
                or len(result.items) > query.limit
            ):
                raise ValueError("Invalid correlation")
            return result.model_dump(mode="json", exclude_unset=True)
        except ToolError:
            raise
        except Exception:
            raise ToolError(
                503, "TOOL_UNAVAILABLE", "Resultado no verificable", ctx
            ) from None

    return invoke


def register_tools(registry: RegistryPort, deps: Dependencies) -> None:
    handlers = {
        "list_events": deps.catalog.list_events,
        "get_event": deps.catalog.get_event,
        "get_availability": deps.history.get_availability,
        "get_my_history": deps.history.get_my_history,
        "get_recommendations": deps.recommend,
        "prepare_reservation": deps.prepare_reservation,
        "prepare_purchase": deps.prepare_purchase,
    }
    for name, fn in handlers.items():
        registry.register(name, _handler(name, fn))
