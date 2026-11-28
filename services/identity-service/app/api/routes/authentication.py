from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from app.api.auth import authenticated, get_tokens
from app.api.schemas import Jwks, LoginRequest, TokenResponse, UserResponse
from app.application.auth import GetProfile, InvalidCredentialsError, Login
from app.core.errors import AppError, ErrorResponse
from app.infrastructure.tokens import Principal, TokenService

router = APIRouter()


def get_login(request: Request):
    return request.app.state.auth_runtime.login()


def get_profile(request: Request):
    return GetProfile(request.app.state.database.unit_of_work)


@router.post(
    "/v1/auth/login",
    response_model=TokenResponse,
    operation_id="login",
    tags=["Auth"],
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def login(
    body: LoginRequest,
    service: Annotated[Login, Depends(get_login)],
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    try:
        token = service.execute(body.email, body.password.get_secret_value())
    except InvalidCredentialsError:
        raise AppError(401, "UNAUTHORIZED", "Invalid credentials") from None
    return TokenResponse(accessToken=token, expiresIn=service.expires_in)


@router.get(
    "/v1/users/me",
    response_model=UserResponse,
    operation_id="getMe",
    tags=["Users"],
    responses={401: {"model": ErrorResponse}},
)
def get_me(
    principal: Annotated[Principal, Depends(authenticated)],
    service: Annotated[GetProfile, Depends(get_profile)],
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    try:
        user = service.execute(principal.user_id)
    except InvalidCredentialsError:
        raise AppError(401, "UNAUTHORIZED", "Invalid token") from None
    return UserResponse.from_user(user)


@router.get(
    "/.well-known/jwks.json",
    response_model=Jwks,
    operation_id="getJwks",
    tags=["Auth"],
)
def get_jwks(tokens: Annotated[TokenService, Depends(get_tokens)]):
    return tokens.jwks()
