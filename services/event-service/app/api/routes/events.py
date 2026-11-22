from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import (
    AuthenticatedUser,
    CorrelationIdDep,
    EventRepositoryDep,
    get_current_user,
)
from app.application.use_cases import events as use_cases
from app.core.errors import AppError
from app.schemas.event import Event, EventCreate, EventList, EventPatch

router = APIRouter(tags=["Events"])


def get_optional_user(request: Request) -> AuthenticatedUser | None:
    has_auth = request.headers.get("Authorization") is not None
    has_override = get_current_user in request.app.dependency_overrides
    if not has_auth and not has_override:
        return None
    override = request.app.dependency_overrides.get(get_current_user)
    dep = override or get_current_user
    try:
        return dep()
    except AppError as exc:
        if exc.status_code == 401:
            return None
        raise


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
    _: CorrelationIdDep,
    repo: EventRepositoryDep,
    actor: OptionalUserDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100, alias="pageSize"),
    mine: bool = Query(default=False),
) -> EventList:
    return use_cases.list_events(
        page=page, page_size=page_size, mine=mine, actor=actor, repo=repo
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
