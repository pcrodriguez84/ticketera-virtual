"""Intención acotada que el proveedor puede proponer; nunca una herramienta."""

from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

type IntentName = Literal[
    "availability", "reserve", "purchase", "history", "recommendations", "clarify"
]
type IntentReference = Literal["explicit", "previous", "own_reservation", "none"]

SeatCode = Annotated[
    str, Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
]


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("duplicate values")
    return values


class Intent(BaseModel):
    """Salida mínima del modelo; el servidor resuelve identidades y disponibilidad."""

    model_config = ConfigDict(extra="forbid", strict=True)

    intent: IntentName
    event: str = Field(max_length=200)
    reference: IntentReference
    zone: str = Field(max_length=40)
    quantity: int = Field(ge=0, le=99)
    seatCodes: Annotated[list[SeatCode], Field(max_length=20), AfterValidator(_unique)]

    @field_validator("event", "zone")
    @classmethod
    def normalize(cls, value: str) -> str:
        return " ".join(value.split())

    @model_validator(mode="after")
    def compatible(self):
        if self.reference == "own_reservation" and self.intent != "purchase":
            raise ValueError("Referencia incompatible")
        if self.intent not in ("reserve", "availability") and (
            self.quantity or self.seatCodes
        ):
            raise ValueError("Selección inesperada")
        if (self.reference == "explicit") != bool(self.event):
            raise ValueError("Referencia y evento incompatibles")
        if (
            self.intent == "reserve"
            and self.seatCodes
            and self.quantity
            not in (
                0,
                len(self.seatCodes),
            )
        ):
            raise ValueError("Cantidad incompatible con asientos")
        return self
