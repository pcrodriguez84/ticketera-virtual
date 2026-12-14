from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import StrictBool, field_validator

from app.tools.context import ToolContext, ToolError
from app.tools.models import Closed

router = APIRouter()


class Consent(Closed):
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def explicit(cls, value):
        if not value:
            raise ValueError("Se requiere confirmación explícita")
        return value


@router.post("/v1/assistant/actions/{actionId}/confirm", operation_id="confirmAction")
def confirm(
    actionId: UUID,
    body: Consent,
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
):
    state, cid = request.app.state, request.state.cid
    headers = {"Cache-Control": "private, no-store"}
    if credentials is None:
        return JSONResponse(
            {
                "code": "UNAUTHORIZED",
                "message": "Se requiere sesión",
                "correlationId": cid,
            },
            status_code=401,
            headers=headers,
        )
    # A's verifier validates the JWT and requires CUSTOMER; shared handler
    # renders its ServiceError. Never derive identity from the submitted body.
    subject = state.verifier.verify(credentials.credentials, cid)
    ctx = ToolContext(subject, frozenset({"CUSTOMER"}), credentials.credentials, cid)
    try:
        receipt = state.confirmation.confirm(actionId, ctx)
        return JSONResponse(receipt, headers=headers)
    except ToolError as exc:
        return JSONResponse(exc.body, status_code=exc.status, headers=headers)
