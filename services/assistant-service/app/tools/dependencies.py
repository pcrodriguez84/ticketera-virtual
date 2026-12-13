"""Synchronous in-process seams supplied by composition, with no write capability.

Block A can structurally implement these protocols; no inheritance is required.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from .contracts import Contracts

JsonObject = dict[str, Any]


class Context(Protocol):
    subject: str | UUID
    roles: set[str] | frozenset[str]
    bearer: str
    correlationId: str


Handler = Callable[[JsonObject, Context], JsonObject]


class Registry(Protocol):
    def register(self, name: str, handler: Handler) -> None: ...


class CatalogPort(Protocol):
    def list(self, args: JsonObject, ctx: Context) -> JsonObject: ...
    def detail(self, event_id: str, ctx: Context) -> JsonObject: ...


class HistoryPort(Protocol):
    def page(self, args: JsonObject, ctx: Context) -> JsonObject: ...
    def availability(self, event_id: str, ctx: Context) -> JsonObject: ...


class PreparationPort(Protocol):
    def reservation(self, args: JsonObject, ctx: Context) -> JsonObject: ...
    def purchase(self, args: JsonObject, ctx: Context) -> JsonObject: ...


@dataclass(frozen=True)
class ToolDependencies:
    contracts: Contracts
    catalog: CatalogPort
    history: HistoryPort
    recommend: Handler
    preparations: PreparationPort
