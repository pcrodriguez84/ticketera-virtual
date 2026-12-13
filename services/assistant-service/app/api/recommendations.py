import logging
import re
from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
import psycopg
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from app.domain.errors import ServiceError

router = APIRouter()
log = logging.getLogger(__name__)


class RecommendationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=1, max_length=500)
    preferences: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        default_factory=list, max_length=10
    )
    limit: int = Field(default=3, ge=1, le=10)


class Item(BaseModel):
    eventId: UUID
    title: str
    reason: str


class Recommendations(BaseModel):
    items: list[Item]
    signals: list[Literal["query", "preferences", "history"]]
    warnings: list[Literal["HISTORY_UNAVAILABLE", "INDEX_STALE"]]
    correlationId: str


def configure_http(app: FastAPI):
    @app.middleware("http")
    async def observe(request: Request, call_next):
        raw = request.headers.get("X-Correlation-ID", "")
        cid = raw if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", raw) else str(uuid4())
        request.state.cid = cid
        start = perf_counter()
        response = await call_next(request)
        elapsed = (perf_counter() - start) * 1000
        response.headers["X-Correlation-ID"] = cid
        response.headers["Server-Timing"] = f"assistant;dur={elapsed:.2f}"
        if request.url.path in {"/v1/assistant/recommendations", "/v1/assistant/chat"}:
            response.headers["Cache-Control"] = "private, no-store"
            log.info(
                "%s status=%d latency_ms=%.2f correlation=%s",
                request.url.path.rsplit("/", 1)[1],
                response.status_code,
                elapsed,
                cid,
            )
        return response

    @app.exception_handler(ServiceError)
    async def error(request: Request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": exc.message,
                "correlationId": request.state.cid,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return await error(
            request, ServiceError(422, "VALIDATION_ERROR", "Solicitud inválida")
        )

    app.include_router(router)


@router.post("/v1/assistant/recommendations", operation_id="recommend")
def recommendations(
    body: RecommendationInput,
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(auto_error=False, scheme_name="bearerAuth")),
    ],
) -> Recommendations:
    state, cid = request.app.state, request.state.cid
    if credentials is None:
        raise ServiceError(401, "UNAUTHORIZED", "Se requiere sesión")
    token = credentials.credentials
    subject = state.verifier.verify(token, cid)
    if not hasattr(state, "open_index"):
        raise ServiceError(503, "INDEX_UNAVAILABLE", "Índice no disponible")
    try:
        result = state.recommend(
            body.query, body.preferences, body.limit, subject, token, cid
        )
        return Recommendations(**result)
    except httpx.TimeoutException:
        raise ServiceError(504, "CATALOG_TIMEOUT", "Tiempo de espera agotado") from None
    except (httpx.HTTPError, ValueError, psycopg.Error, RuntimeError):
        raise ServiceError(
            503, "RECOMMENDATIONS_UNAVAILABLE", "Recomendaciones no disponibles"
        ) from None
