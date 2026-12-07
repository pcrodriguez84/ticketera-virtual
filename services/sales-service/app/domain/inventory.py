from dataclasses import dataclass, field
from enum import StrEnum


class ZoneKind(StrEnum):
    GENERAL = "GENERAL"
    NUMBERED = "NUMBERED"


class SeatStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    HELD = "HELD"
    SOLD = "SOLD"


class InventoryValidationError(ValueError):
    pass


class InventoryConflictError(InventoryValidationError):
    pass


@dataclass(frozen=True, slots=True)
class ZoneDraft:
    code: str
    name: str
    kind: ZoneKind | str
    capacity: int
    seats: tuple[str, ...] = field(default_factory=tuple)
