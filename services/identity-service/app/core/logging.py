import json
import logging
import re
import sys
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import error_response

LOGGER = logging.getLogger("identity-service.http")
LOGGER.propagate = False


def configure_logging(level: str) -> None:
    if not LOGGER.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        LOGGER.addHandler(handler)
    LOGGER.setLevel(level)


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        supplied = request.headers.get("X-Correlation-ID", "")
        correlation_id = (
            supplied
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", supplied)
            else str(uuid4())
        )
        request.state.correlation_id = correlation_id
        started = perf_counter()
        status = 500
        response_started = False

        async def send_response(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != b"x-correlation-id"
                ]
                message["headers"] = headers + [
                    (b"x-correlation-id", correlation_id.encode("ascii"))
                ]
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        except Exception as exc:
            traceback = exc.__traceback__
            while traceback is not None and traceback.tb_next is not None:
                traceback = traceback.tb_next
            # Read only code location metadata, never exception text or locals.
            LOGGER.error(
                json.dumps(
                    {
                        "timestamp": datetime.now(UTC).isoformat(),
                        "correlation_id": correlation_id,
                        "exception_type": type(exc).__name__,
                        "module": (
                            traceback.tb_frame.f_globals.get("__name__")
                            if traceback is not None
                            else None
                        ),
                        "function": (
                            traceback.tb_frame.f_code.co_name
                            if traceback is not None
                            else None
                        ),
                        "line": traceback.tb_lineno if traceback is not None else None,
                    }
                )
            )
            if response_started:
                raise
            response = error_response(
                request, 500, "INTERNAL_ERROR", "Internal server error"
            )
            await response(scope, receive, send_response)
        finally:
            route = scope.get("route")
            # Templates avoid logging arbitrary URL segments and query secrets.
            LOGGER.info(
                json.dumps(
                    {
                        "timestamp": datetime.now(UTC).isoformat(),
                        "service": self.settings.service_name,
                        "method": scope["method"],
                        "route": getattr(route, "path", "<unmatched>"),
                        "status": status,
                        "duration_ms": round((perf_counter() - started) * 1000, 3),
                        "correlation_id": correlation_id,
                    }
                )
            )
