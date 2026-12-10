import json
import logging
import sys
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import Request, Response

from app.core.config import Settings
from app.core.errors import new_correlation_id

REQUEST_LOGGER_NAME = "app.request"
_configured = False


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        fields = getattr(record, "json_fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(settings: Settings) -> None:
    global _configured

    root = logging.getLogger()
    root.setLevel(settings.log_level)
    # HTTP libraries may expose headers at DEBUG; credentials never need them.
    logging.getLogger("httpx").setLevel(logging.INFO)
    logging.getLogger("httpcore").setLevel(logging.INFO)
    logging.getLogger("hpack").setLevel(logging.WARNING)
    if not _configured:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
        _configured = True


def request_correlation_id(request: Request) -> str:
    current = getattr(request.state, "correlation_id", None)
    if isinstance(current, str) and current:
        return current
    correlation_id = request.headers.get("X-Correlation-ID") or new_correlation_id()
    request.state.correlation_id = correlation_id
    return correlation_id


async def correlation_logging_middleware(request: Request, call_next) -> Response:
    correlation_id = request_correlation_id(request)
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception:
        duration_ms = round((time.perf_counter() - started) * 1000, 3)
        _log_request(request, correlation_id, status_code, duration_ms)
        raise

    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    response.headers["X-Correlation-ID"] = correlation_id
    _log_request(request, correlation_id, status_code, duration_ms)
    return response


def _log_request(
    request: Request,
    correlation_id: str,
    status_code: int,
    duration_ms: float,
) -> None:
    settings = getattr(request.app.state, "settings", None)
    service_name = getattr(settings, "service_name", "sales-service")
    logging.getLogger(REQUEST_LOGGER_NAME).info(
        "http_request",
        extra={
            "json_fields": {
                "service": service_name,
                "correlationId": correlation_id,
                "method": request.method,
                "path": request.url.path,
                "statusCode": status_code,
                "durationMs": duration_ms,
            }
        },
    )
