from collections.abc import Generator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.application.ports.event_repository import EventRepository
from app.core.config import Settings, get_settings
from app.core.errors import AppError, new_correlation_id
from app.infrastructure.db.repositories.event_repository import (
    SqlAlchemyEventRepository,
)
from app.infrastructure.db.session import get_engine, get_session_factory

SettingsDep = Annotated[Settings, Depends(get_settings)]


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: UUID
    roles: set[str]


def get_correlation_id(
    request: Request,
    x_correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
) -> str:
    correlation_id = x_correlation_id or new_correlation_id()
    request.state.correlation_id = correlation_id
    return correlation_id


CorrelationIdDep = Annotated[str, Depends(get_correlation_id)]


def get_current_user() -> AuthenticatedUser:
    raise AppError(
        status_code=401, code="UNAUTHORIZED", message="Authentication required"
    )


CurrentUserDep = Annotated[AuthenticatedUser, Depends(get_current_user)]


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
