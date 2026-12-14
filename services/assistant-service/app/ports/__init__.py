"""Contratos internos; no dependen del encoder ni del motor de persistencia."""

from typing import Protocol
from uuid import UUID

from app.domain import SemanticMatch

type Vector = tuple[float, ...]


class TextEncoder(Protocol):
    def encode(self, text: str) -> Vector: ...


class SemanticIndex(Protocol):
    def nearest(self, vector: Vector, *, limit: int) -> list[SemanticMatch]: ...


class HistoryUnavailable(Exception):
    pass


class CatalogUnavailable(Exception):
    def __init__(self, timed_out: bool):
        self.timed_out = timed_out


class PurchaseHistory(Protocol):
    def recent(self, subject: UUID, token: str, cid: str) -> list[UUID]: ...
