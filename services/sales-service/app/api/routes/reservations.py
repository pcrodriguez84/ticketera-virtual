from typing import Annotated

from fastapi import APIRouter, Header

from app.api.deps import (
    CorrelationIdDep,
    CurrentUserDep,
    DbSessionDep,
    EventCatalogClientDep,
    InventoryRepositoryDep,
    ReservationRepositoryDep,
    SettingsDep,
)
from app.application.use_cases import reservations as use_cases
from app.schemas.reservation import Reservation, ReservationCreate

router = APIRouter(tags=["Reservations"])


@router.post(
    "/v1/reservations",
    response_model=Reservation,
    response_model_exclude_none=True,
    status_code=201,
)
def create_reservation(
    payload: ReservationCreate,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=128,
        ),
    ],
    correlation_id: CorrelationIdDep,
    actor: CurrentUserDep,
    repo: ReservationRepositoryDep,
    inventory_repo: InventoryRepositoryDep,
    session: DbSessionDep,
    event_catalog: EventCatalogClientDep,
    settings: SettingsDep,
) -> Reservation:
    return use_cases.create_reservation(
        payload,
        actor,
        idempotency_key=idempotency_key,
        correlation_id=correlation_id,
        repo=repo,
        inventory_repo=inventory_repo,
        session=session,
        event_catalog=event_catalog,
        reservation_ttl_seconds=settings.reservation_ttl_seconds,
    )
