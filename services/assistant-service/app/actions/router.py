"""A injects its authenticated context; no second JWT implementation."""

from typing import Annotated, Literal
from uuid import UUID

from app.tools.errors import ToolError
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_boolean(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean true required")
        return value


def create_router(confirmations, authenticated_context):
    router = APIRouter()

    @router.post("/v1/assistant/actions/{actionId}/confirm")
    def confirm(
        actionId: UUID,
        body: Confirmation,
        ctx: Annotated[object, Depends(authenticated_context)],
    ):
        try:
            return confirmations.confirm(str(actionId), ctx)
        except ToolError as exc:
            return JSONResponse(
                status_code=exc.status, content=exc.body(ctx.correlationId)
            )

    return router
