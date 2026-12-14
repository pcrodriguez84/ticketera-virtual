from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ToolContext:
    """Provided by the authenticated caller, never decoded from tool arguments."""

    subject: UUID
    roles: frozenset[str]
    bearer: str = field(repr=False)
    correlationId: str


class ToolError(Exception):
    def __init__(self, status: int, code: str, message: str, ctx: ToolContext):
        super().__init__(message)
        self.status = status
        self.body = dict(code=code, message=message, correlationId=ctx.correlationId)


type Handler = Callable[[dict, ToolContext], dict]
