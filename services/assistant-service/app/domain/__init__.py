"""Tipos internos de descubrimiento de eventos públicos."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class SemanticMatch:
    event_id: UUID
    similarity: float
