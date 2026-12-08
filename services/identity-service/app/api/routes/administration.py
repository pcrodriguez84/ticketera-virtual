"""Raw path strings preserve authentication/authorization before validation."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request

from app.api.auth import authenticated
from app.api.schemas import UserRoles
from app.application.administration import AuditContext, RoleAdministration
from app.application.errors import AdministrationError
from app.core.errors import AppError, ErrorResponse
from app.domain.user import Role
from app.infrastructure.diagnostics import emit_failure
from app.infrastructure.tokens import Principal

router = APIRouter(tags=["Administration"])
UserIdPath = Annotated[str, Path(json_schema_extra={"format": "uuid"})]
RolePath = Annotated[
    str, Path(json_schema_extra={"enum": [role.value for role in Role]})
]
HEADERS = {"X-Correlation-ID": {"schema": {"type": "string"}}}
ERRORS = {
    200: {"headers": HEADERS},
    **{
        code: {"model": ErrorResponse, "headers": HEADERS}
        for code in (401, 403, 404, 422, 500)
    },
}


def get_administration(request: Request):
    return request.app.state.administration_service


def execute(request, principal, service, user_id, role, action):
    context = AuditContext(principal.user_id, "USER", request.state.correlation_id)
    try:
        state = service.execute(principal, user_id, role, action, context)
    except AdministrationError as error:
        raise AppError(error.status, error.code, error.message) from None
    except Exception as error:
        emit_failure(error, "ADMIN_EXECUTION")
        raise
    return UserRoles(userId=state.user_id, roles=state.roles)


@router.get(
    "/v1/admin/users/{userId}/roles",
    operation_id="getUserRoles",
    response_model=UserRoles,
    responses=ERRORS,
)
def get_user_roles(
    userId: UserIdPath,
    request: Request,
    principal: Annotated[Principal, Depends(authenticated)],
    service: Annotated[RoleAdministration, Depends(get_administration)],
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    return execute(request, principal, service, userId, None, "ROLE_READ")


@router.put(
    "/v1/admin/users/{userId}/roles/{role}",
    operation_id="assignUserRole",
    response_model=UserRoles,
    responses=ERRORS,
)
def assign_user_role(
    userId: UserIdPath,
    role: RolePath,
    request: Request,
    principal: Annotated[Principal, Depends(authenticated)],
    service: Annotated[RoleAdministration, Depends(get_administration)],
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    return execute(request, principal, service, userId, role, "ROLE_ASSIGN")


@router.delete(
    "/v1/admin/users/{userId}/roles/{role}",
    operation_id="revokeUserRole",
    response_model=UserRoles,
    responses={**ERRORS, 409: {"model": ErrorResponse, "headers": HEADERS}},
)
def revoke_user_role(
    userId: UserIdPath,
    role: RolePath,
    request: Request,
    principal: Annotated[Principal, Depends(authenticated)],
    service: Annotated[RoleAdministration, Depends(get_administration)],
    _correlation_id: Annotated[str | None, Header(alias="X-Correlation-ID")] = None,
):
    return execute(request, principal, service, userId, role, "ROLE_REVOKE")
