"""Puerto de interpretación; el proveedor no recibe herramientas ni identidad."""

from typing import Protocol

from app.domain.intents import Intent
from app.ports.llm import Unavailable


class IntentInterpreter(Protocol):
    async def interpret(self, message: str, *, cid: str) -> Intent | Unavailable: ...
