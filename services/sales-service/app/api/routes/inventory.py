from uuid import UUID

from fastapi import APIRouter

from app.api.deps import (
    CorrelationIdDep,
    CurrentUserDep,
    DbSessionDep,
    EventCatalogClientDep,
    InventoryRepositoryDep,
    SettingsDep,
)
from app.application.use_cases import inventory as use_cases
from app.schemas.inventory import Availability, Inventory, InventoryPut

router = APIRouter(tags=["Inventory"])


@router.put(
    "/v1/events/{id}/inventory",
    response_model=Inventory,
    response_model_exclude_none=True,
)
def put_inventory(
    id: UUID,
    payload: InventoryPut,
    correlation_id: CorrelationIdDep,
    actor: CurrentUserDep,
    repo: InventoryRepositoryDep,
    session: DbSessionDep,
    event_catalog: EventCatalogClientDep,
    settings: SettingsDep,
) -> Inventory:
    return use_cases.put_inventory(
        id,
        payload,
        actor,
        repo=repo,
        session=session,
        event_catalog=event_catalog,
        correlation_id=correlation_id,
        seat_batch_size=settings.inventory_seat_batch_size,
    )


@router.get(
    "/v1/events/{id}/availability",
    response_model=Availability,
    response_model_exclude_none=True,
)
def get_availability(
    id: UUID,
    repo: InventoryRepositoryDep,
) -> Availability:
    return use_cases.get_availability(id, repo=repo)
