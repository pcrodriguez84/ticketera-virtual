from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class InventoryReadiness:
    event_id: UUID
    ready: bool


class SalesReadinessClient(Protocol):
    def get_inventory_readiness(
        self, event_id: UUID, *, correlation_id: str
    ) -> InventoryReadiness: ...
