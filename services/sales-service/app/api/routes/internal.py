from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentServiceDep, InventoryRepositoryDep
from app.application.use_cases import inventory as use_cases
from app.schemas.inventory import InventoryReadiness

router = APIRouter(prefix="/internal/v1", tags=["Internal"])


@router.get(
    "/events/{id}/inventory-readiness",
    response_model=InventoryReadiness,
)
def get_inventory_readiness(
    id: UUID,
    _service: CurrentServiceDep,
    repo: InventoryRepositoryDep,
) -> InventoryReadiness:
    return use_cases.get_inventory_readiness(id, repo=repo)
