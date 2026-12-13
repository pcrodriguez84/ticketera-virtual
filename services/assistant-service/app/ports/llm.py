"""Solo datos del catálogo público verificado; el registro de herramientas es local."""

from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

type Language = Literal["es", "en"]

# Vocabulario de presentación: una cita válida no autoriza otras afirmaciones.
LEADS = {
    "es": ("Podés explorar", "En el catálogo encontré", "Te puede interesar"),
    "en": ("You could explore", "In the catalog I found", "You might like"),
}


@dataclass(frozen=True, slots=True)
class PublicSource:
    event_id: UUID
    title: str


@dataclass(frozen=True, slots=True)
class Tokens:
    input: int | None = None
    output: int | None = None
    total: int | None = None


@dataclass(frozen=True, slots=True)
class Generated:
    text: str
    tokens: Tokens


@dataclass(frozen=True, slots=True)
class Unavailable:
    reason: Literal[
        "disabled",
        "missing_key",
        "timeout",
        "quota",
        "provider_error",
        "invalid_response",
        "unsafe_input",
    ]


class LanguageModel(Protocol):
    async def generate(
        self,
        sources: tuple[PublicSource, ...],
        *,
        cid: str,
        language: Language | None = None,
    ) -> Generated | Unavailable: ...
