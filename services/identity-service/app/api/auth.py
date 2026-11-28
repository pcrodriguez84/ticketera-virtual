from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.errors import AppError
from app.domain.user import Role
from app.infrastructure.tokens import InvalidTokenError, Principal, TokenService

bearer = HTTPBearer(auto_error=False, scheme_name="bearerAuth")


def get_tokens(request: Request):
    return request.app.state.auth_runtime.tokens()


def require_bearer(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> HTTPAuthorizationCredentials:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, "UNAUTHORIZED", "Invalid token")
    return credentials


def authenticated(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(require_bearer)],
    tokens: Annotated[TokenService, Depends(get_tokens)],
) -> Principal:
    try:
        return tokens.verify(credentials.credentials)
    except InvalidTokenError:
        raise AppError(401, "UNAUTHORIZED", "Invalid token") from None


def require_roles(*roles: Role):
    allowed = frozenset(Role(role) for role in roles)
    if not allowed:
        raise ValueError("At least one role is required")

    def authorize(principal: Annotated[Principal, Depends(authenticated)]):
        if principal.roles.isdisjoint(allowed):
            raise AppError(403, "FORBIDDEN", "Insufficient permissions")
        return principal

    return authorize
