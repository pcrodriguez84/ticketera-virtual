from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from app.api.schemas import RegisterRequest, UserResponse
from app.application.errors import DuplicateEmailError, InvalidRegistrationError
from app.application.register import RegisterCommand, RegisterCustomer
from app.core.errors import AppError, ErrorResponse

router = APIRouter()


def get_registration_service(request: Request) -> RegisterCustomer:
    return request.app.state.registration_service


@router.post(
    "/v1/auth/register",
    status_code=201,
    response_model=UserResponse,
    operation_id="registerCustomer",
    tags=["Auth"],
    summary="Registrar cliente",
    responses={
        409: {"model": ErrorResponse, "description": "Email registrado"},
        422: {"model": ErrorResponse, "description": "Error de validación"},
    },
)
def register_customer(
    body: RegisterRequest,
    service: Annotated[RegisterCustomer, Depends(get_registration_service)],
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    failure = None
    try:
        user = service.execute(
            RegisterCommand(
                email=body.email,
                password=body.password.get_secret_value(),
                display_name=body.display_name,
            )
        )
    except DuplicateEmailError:
        failure = AppError(409, "EMAIL_ALREADY_REGISTERED", "Email already registered")
    except InvalidRegistrationError:
        failure = AppError(422, "VALIDATION_ERROR", "Request validation failed")
    if failure is not None:
        raise failure from None
    return UserResponse.from_user(user)
