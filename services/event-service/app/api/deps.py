from collections.abc import Generator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.application.ports.catalog_cache import CatalogCache
from app.application.ports.event_repository import EventRepository
from app.application.ports.sales_readiness import SalesReadinessClient
from app.application.ports.service_token_provider import ServiceTokenProvider
from app.core.catalog_metrics import CatalogMetrics
from app.core.config import Settings, get_settings
from app.core.errors import AppError, new_correlation_id
from app.infrastructure.auth.jwt import JWTVerifier
from app.infrastructure.db.repositories.event_repository import (
    SqlAlchemyEventRepository,
)
from app.infrastructure.db.session import get_engine, get_session_factory
from app.infrastructure.sales.readiness_http_client import HttpSalesReadinessClient

SettingsDep = Annotated[Settings, Depends(get_settings)]


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: UUID
    roles: set[str]


class ServicePrincipal(BaseModel):
    model_config = ConfigDict(frozen=True)

    subject: str
    roles: set[str]
    audience: str | list[str]


def get_correlation_id(
    request: Request,
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> str:
    correlation_id = x_correlation_id or new_correlation_id()
    request.state.correlation_id = correlation_id
    return correlation_id


CorrelationIdDep = Annotated[str, Depends(get_correlation_id)]


def get_jwt_verifier(settings: SettingsDep) -> JWTVerifier:
    # Cache verifier/client per settings identity to avoid per-request JWKS setup.
    cache = getattr(get_jwt_verifier, "_cache", {})
    key = (
        settings.environment,
        settings.allow_insecure_internal_http,
        settings.jwt_jwks_url,
        settings.jwt_jwks_cache_ttl_seconds,
        settings.jwt_jwks_timeout_seconds,
        settings.jwt_issuer,
        settings.jwt_user_audience,
        settings.jwt_internal_audience,
        tuple(settings.jwt_algorithms),
    )
    verifier = cache.get(key)
    if verifier is None:
        verifier = JWTVerifier(settings)
        cache[key] = verifier
        get_jwt_verifier._cache = cache
    return verifier


JWTVerifierDep = Annotated[JWTVerifier, Depends(get_jwt_verifier)]


def _bearer_token(request: Request) -> str:
    auth = request.headers.get("Authorization")
    if not auth:
        raise AppError(
            status_code=401, code="UNAUTHORIZED", message="Authentication required"
        )
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AppError(status_code=401, code="UNAUTHORIZED", message="Invalid token")
    return token.strip()


def get_current_user(
    request: Request, settings: SettingsDep, verifier: JWTVerifierDep
) -> AuthenticatedUser:
    token = _bearer_token(request)
    principal = verifier.verify(token, expected_audience=settings.jwt_user_audience)
    allowed = {"ADMIN", "EVENT_OWNER", "CUSTOMER"}
    if (
        principal.user_id is None
        or not principal.roles
        or not principal.roles.issubset(allowed)
    ):
        raise AppError(status_code=401, code="UNAUTHORIZED", message="Invalid token")
    return AuthenticatedUser(user_id=principal.user_id, roles=principal.roles)


CurrentUserDep = Annotated[AuthenticatedUser, Depends(get_current_user)]


def get_current_service(
    request: Request, settings: SettingsDep, verifier: JWTVerifierDep
) -> ServicePrincipal:
    token = _bearer_token(request)
    principal = verifier.verify(token, expected_audience=settings.jwt_internal_audience)
    roles = set(principal.roles)
    if (
        "SERVICE" not in (principal.claims.get("roles") or [])
        or principal.subject != "sales-service"
    ):
        raise AppError(
            status_code=403, code="FORBIDDEN", message="Service not authorized"
        )
    if not principal.subject.strip():
        raise AppError(status_code=401, code="UNAUTHORIZED", message="Invalid token")
    return ServicePrincipal(
        subject=principal.subject, roles=roles, audience=principal.audience
    )


CurrentServiceDep = Annotated[ServicePrincipal, Depends(get_current_service)]


def get_db_session() -> Generator[Session, None, None]:
    engine = get_engine()
    session_factory = get_session_factory(engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


DbSessionDep = Annotated[Session, Depends(get_db_session)]


def get_event_repository(session: DbSessionDep) -> EventRepository:
    return SqlAlchemyEventRepository(session)


EventRepositoryDep = Annotated[EventRepository, Depends(get_event_repository)]


def get_catalog_cache(request: Request) -> CatalogCache | None:
    return getattr(request.state, "catalog_cache", None)


CatalogCacheDep = Annotated[CatalogCache | None, Depends(get_catalog_cache)]


def get_catalog_metrics(request: Request) -> CatalogMetrics:
    metrics = CatalogMetrics()
    request.state.catalog_metrics = metrics
    return metrics


CatalogMetricsDep = Annotated[CatalogMetrics, Depends(get_catalog_metrics)]


def get_service_token_provider(request: Request) -> ServiceTokenProvider:
    return request.state.service_tokens


ServiceTokenProviderDep = Annotated[
    ServiceTokenProvider, Depends(get_service_token_provider)
]


def get_sales_readiness_client(
    settings: SettingsDep, token_provider: ServiceTokenProviderDep
) -> SalesReadinessClient:
    return HttpSalesReadinessClient(settings, token_provider)


SalesReadinessClientDep = Annotated[
    SalesReadinessClient, Depends(get_sales_readiness_client)
]
