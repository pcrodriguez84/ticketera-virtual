from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import (
    AuthenticatedUser,
    CatalogCacheDep,
    CatalogMetricsDep,
    CorrelationIdDep,
    CurrentServiceDep,
    EventRepositoryDep,
    JWTVerifierDep,
    SalesReadinessClientDep,
    SettingsDep,
    get_current_user,
)
from app.application.use_cases import events as use_cases
from app.schemas.event import Event, EventCreate, EventList, EventPatch, InternalEvent

router = APIRouter(tags=["Events"])


def get_optional_user(
    request: Request, settings: SettingsDep, verifier: JWTVerifierDep
) -> AuthenticatedUser | None:
    override = request.app.dependency_overrides.get(get_current_user)
    if override is not None:
        return override()

    auth = request.headers.get("Authorization")
    if not auth:
        return None
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        from app.core.errors import AppError

        raise AppError(status_code=401, code="UNAUTHORIZED", message="Invalid token")
    principal = verifier.verify(
        token.strip(), expected_audience=settings.jwt_user_audience
    )
    allowed = {"ADMIN", "EVENT_OWNER", "CUSTOMER"}
    if (
        principal.user_id is None
        or not principal.roles
        or not principal.roles.issubset(allowed)
    ):
        from app.core.errors import AppError

        raise AppError(status_code=401, code="UNAUTHORIZED", message="Invalid token")
    return AuthenticatedUser(user_id=principal.user_id, roles=principal.roles)


OptionalUserDep = Annotated[AuthenticatedUser | None, Depends(get_optional_user)]
RequiredUserDep = Annotated[AuthenticatedUser, Depends(get_current_user)]


@router.post("/v1/events", response_model=Event, status_code=201)
def create_event(
    payload: EventCreate,
    _: CorrelationIdDep,
    actor: RequiredUserDep,
    repo: EventRepositoryDep,
) -> Event:
    return use_cases.create_event(payload, actor, repo)


@router.get("/v1/events", response_model=EventList)
def list_events(
    request: Request,
    _: CorrelationIdDep,
    repo: EventRepositoryDep,
    actor: OptionalUserDep,
    cache: CatalogCacheDep,
    metrics: CatalogMetricsDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100, alias="pageSize"),
    mine: bool = Query(default=False),
) -> EventList:
    return use_cases.list_events(
        page=page,
        page_size=page_size,
        mine=mine,
        actor=actor,
        repo=repo,
        cache=None if "authorization" in request.headers else cache,
        metrics=metrics,
    )


@router.get("/v1/events/{id}", response_model=Event)
def get_event(
    id: UUID,
    _: CorrelationIdDep,
    repo: EventRepositoryDep,
    actor: OptionalUserDep,
) -> Event:
    return use_cases.get_event(id, actor, repo)


@router.patch("/v1/events/{id}", response_model=Event)
def update_event(
    id: UUID,
    payload: EventPatch,
    _: CorrelationIdDep,
    actor: RequiredUserDep,
    repo: EventRepositoryDep,
) -> Event:
    return use_cases.update_event(id, payload, actor, repo)


@router.get("/internal/v1/events/{id}", response_model=InternalEvent, tags=["Internal"])
def get_internal_event(
    id: UUID,
    _: CorrelationIdDep,
    __: CurrentServiceDep,
    repo: EventRepositoryDep,
) -> InternalEvent:
    return use_cases.get_internal_event(id, repo)


@router.post("/v1/events/{id}/publish", response_model=Event)
def publish_event(
    id: UUID,
    correlation_id: CorrelationIdDep,
    actor: RequiredUserDep,
    repo: EventRepositoryDep,
    sales_readiness: SalesReadinessClientDep,
    cache: CatalogCacheDep,
    metrics: CatalogMetricsDep,
) -> Event:
    return use_cases.publish_event(
        id,
        actor,
        repo,
        sales_readiness,
        correlation_id=correlation_id,
        cache=cache,
        metrics=metrics,
    )
