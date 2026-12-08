from collections.abc import Generator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.application.ports.event_catalog import EventCatalogClient
from app.application.ports.service_token_provider import ServiceTokenProvider
from app.core.config import Settings, get_settings
from app.core.errors import AppError, new_correlation_id
from app.infrastructure.auth.jwt import JWTVerifier
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.infrastructure.db.repositories.purchase_repository import (
    SqlAlchemyPurchaseRepository,
)
from app.infrastructure.db.repositories.reservation_repository import (
    SqlAlchemyReservationRepository,
)
from app.infrastructure.db.session import get_db_session as _get_db_session
from app.infrastructure.events.http_client import HttpEventCatalogClient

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
    current = getattr(request.state, "correlation_id", None)
    if isinstance(current, str) and current:
        return current
    correlation_id = x_correlation_id or new_correlation_id()
    request.state.correlation_id = correlation_id
    return correlation_id


CorrelationIdDep = Annotated[str, Depends(get_correlation_id)]


def get_jwt_verifier(settings: SettingsDep) -> JWTVerifier:
    cache = getattr(get_jwt_verifier, "_cache", {})
    key = (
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
    roles_claim = principal.claims.get("roles")
    if (
        not isinstance(roles_claim, list)
        or "SERVICE" not in roles_claim
        or principal.subject != "event-service"
    ):
        raise AppError(
            status_code=403, code="FORBIDDEN", message="Service not authorized"
        )
    return ServicePrincipal(
        subject=principal.subject, roles=roles, audience=principal.audience
    )


CurrentServiceDep = Annotated[ServicePrincipal, Depends(get_current_service)]


def get_db_session() -> Generator[Session, None, None]:
    yield from _get_db_session()


DbSessionDep = Annotated[Session, Depends(get_db_session)]


def get_inventory_repository(session: DbSessionDep) -> SqlAlchemyInventoryRepository:
    return SqlAlchemyInventoryRepository(session)


InventoryRepositoryDep = Annotated[
    SqlAlchemyInventoryRepository, Depends(get_inventory_repository)
]


def get_reservation_repository(
    session: DbSessionDep,
) -> SqlAlchemyReservationRepository:
    return SqlAlchemyReservationRepository(session)


ReservationRepositoryDep = Annotated[
    SqlAlchemyReservationRepository, Depends(get_reservation_repository)
]


def get_purchase_repository(session: DbSessionDep) -> SqlAlchemyPurchaseRepository:
    return SqlAlchemyPurchaseRepository(session)


PurchaseRepositoryDep = Annotated[
    SqlAlchemyPurchaseRepository, Depends(get_purchase_repository)
]


def get_service_token_provider(request: Request) -> ServiceTokenProvider:
    return request.app.state.service_tokens


ServiceTokenProviderDep = Annotated[
    ServiceTokenProvider, Depends(get_service_token_provider)
]


def get_event_catalog_client(
    settings: SettingsDep, token_provider: ServiceTokenProviderDep
) -> EventCatalogClient:
    return HttpEventCatalogClient(settings, token_provider)


EventCatalogClientDep = Annotated[EventCatalogClient, Depends(get_event_catalog_client)]
