import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field

from app.application.chat import chat
from app.domain.errors import ServiceError
from app.tools.context import ToolContext, ToolError
from app.tools.models import Closed

router = APIRouter()


class Turn(Closed):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=2000)


class EventFocus(Closed):
    eventId: str = Field(pattern=r"^[\da-fA-F]{8}-(?:[\da-fA-F]{4}-){3}[\da-fA-F]{12}$")
    title: str = Field(min_length=1, max_length=200)


class ChatInput(Closed):
    message: str = Field(min_length=1, max_length=2000)
    context: list[Turn] = Field(default_factory=list, max_length=8)
    focus: EventFocus = Field(default=None)


@router.post("/v1/assistant/chat", operation_id="chat")
async def respond(
    body: ChatInput,
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(auto_error=False, scheme_name="bearerAuth")),
    ],
):
    state, cid = request.app.state, request.state.cid
    if credentials is None:
        raise ServiceError(401, "UNAUTHORIZED", "Se requiere sesión")
    token = credentials.credentials
    subject = await asyncio.to_thread(state.verifier.verify, token, cid)
    if not hasattr(state, "registry"):
        raise ServiceError(503, "TOOL_UNAVAILABLE", "Herramientas no disponibles")
    ctx = ToolContext(subject, frozenset({"CUSTOMER"}), token, cid)
    try:
        return await chat(
            body.message,
            ctx,
            state.registry,
            state.llm,
            focus=body.focus.model_dump() if body.focus else None,
            store=getattr(state, "action_store", None),
        )
    except ToolError as exc:
        return JSONResponse(exc.body, status_code=exc.status)
