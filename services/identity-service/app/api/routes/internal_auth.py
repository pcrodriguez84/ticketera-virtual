from typing import Annotated

from fastapi import APIRouter, Header, Request

from app.api.schemas import ServiceTokenRequest, ServiceTokenResponse
from app.application.service_tokens import (
    InvalidServiceCredentialsError,
    ServiceClientDisabledError,
    ServiceTokenUnavailableError,
)
from app.core.errors import AppError, ErrorResponse

router = APIRouter()


@router.post(
    "/internal/v1/auth/service-token",
    response_model=ServiceTokenResponse,
    operation_id="issueServiceToken",
    tags=["Internal"],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def issue_service_token(
    body: ServiceTokenRequest,
    request: Request,
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    try:
        service = request.app.state.auth_runtime.service_token()
        token = service.execute(body.client_id, body.client_secret.get_secret_value())
    except InvalidServiceCredentialsError:
        raise AppError(401, "UNAUTHORIZED", "Invalid service credentials") from None
    except ServiceClientDisabledError:
        raise AppError(403, "FORBIDDEN", "Service client not enabled") from None
    except (ServiceTokenUnavailableError, ValueError):
        raise AppError(
            503, "SERVICE_TOKEN_UNAVAILABLE", "Service token unavailable"
        ) from None
    return ServiceTokenResponse(
        accessToken=token, tokenType="Bearer", expiresIn=service.expires_in
    )
