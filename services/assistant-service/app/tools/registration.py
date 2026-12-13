"""Seven validated handlers; the write client is deliberately absent."""

from jsonschema import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from .dependencies import Registry, ToolDependencies
from .errors import ToolError, customer


def register_tools(registry: Registry, deps: ToolDependencies) -> None:
    handlers = {
        "list_events": deps.catalog.list,
        "get_event": lambda args, ctx: deps.catalog.detail(args["eventId"], ctx),
        "get_availability": lambda args, ctx: deps.history.availability(
            args["eventId"], ctx
        ),
        "get_my_history": deps.history.page,
        "get_recommendations": deps.recommend,
        "prepare_reservation": deps.preparations.reservation,
        "prepare_purchase": deps.preparations.purchase,
    }
    for name, handler in handlers.items():

        def checked(args, ctx, name=name, handler=handler):
            customer(ctx)
            try:
                deps.contracts.call({"name": name, "args": args})
            except ValidationError as exc:
                raise ToolError(
                    422, "INVALID_TOOL_ARGUMENTS", "Argumentos inválidos."
                ) from exc
            try:
                value = handler(args, ctx)
            except SQLAlchemyError as exc:
                raise ToolError(
                    503, "STORAGE_UNAVAILABLE", "Almacenamiento no disponible."
                ) from exc
            try:
                deps.contracts.result(name, value)
            except ValidationError as exc:
                raise ToolError(
                    503, "INVALID_TOOL_RESULT", "Resultado inválido."
                ) from exc
            return value

        registry.register(name, checked)
