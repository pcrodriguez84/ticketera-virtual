"""Role administration. SQL, HTTP and audit transport remain external ports."""

from dataclasses import dataclass, field
from uuid import UUID, uuid4

from app.application.errors import AdministrationError
from app.domain.user import Role


@dataclass(frozen=True)
class AuditContext:
    actor_id: UUID
    actor_type: str
    correlation_id: str
    operation_id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class AuditEvent:
    context: AuditContext
    action: str
    target_id: UUID | None
    role: Role | None
    result: str


@dataclass(frozen=True)
class RoleState:
    user_id: UUID
    roles: tuple[Role, ...]
    result: str


def target_uuid(value):
    if isinstance(value, UUID):
        return value
    try:
        if type(value) is not str:
            raise ValueError()
        return UUID(value)
    except ValueError:
        raise AdministrationError("VALIDATION_ERROR") from None


def emit_safely(sink, event):
    # Audit delivery cannot retry SQL or reverse a committed transaction.
    try:
        sink.emit(event)
    except Exception:
        pass


class RoleAdministration:
    def __init__(self, unit_of_work, audit):
        self._work = unit_of_work
        self._audit = audit

    def execute(self, actor, raw_target, raw_role, action, context):
        if action not in ("ROLE_READ", "ROLE_ASSIGN", "ROLE_REVOKE"):
            raise ValueError("Invalid administrative action")
        target_id, role, work, commit_attempted = None, None, None, False
        try:
            with self._work() as work:
                work.prepare_administration(mutate=action != "ROLE_READ")
                current_actor = work.users.get_by_id(actor.user_id)
                if current_actor is None:
                    raise AdministrationError("UNAUTHORIZED")
                if (
                    Role.ADMIN not in actor.roles
                    or Role.ADMIN not in current_actor.roles
                ):
                    raise AdministrationError("FORBIDDEN")
                # Deliberately after authentication AND current authorization.
                target_id = target_uuid(raw_target)
                if action != "ROLE_READ":
                    try:
                        role = Role(raw_role)
                    except (ValueError, TypeError):
                        raise AdministrationError("VALIDATION_ERROR") from None
                target = work.users.get_by_id(target_id)
                if target is None:
                    raise AdministrationError("USER_NOT_FOUND")
                roles = set(target.roles)
                result = "READ" if action == "ROLE_READ" else "NO_CHANGE"
                if action == "ROLE_ASSIGN" and role not in roles:
                    work.users.assign_role(target_id, role)
                    roles.add(role)
                    result = "APPLIED"
                elif action == "ROLE_REVOKE" and role in roles:
                    if role == Role.ADMIN and work.users.count_admins() <= 1:
                        raise AdministrationError("LAST_ADMIN_REQUIRED")
                    if len(roles) == 1:
                        raise AdministrationError("USER_REQUIRES_ROLE")
                    work.users.revoke_role(target_id, role)
                    roles.remove(role)
                    result = "APPLIED"
                state = RoleState(target_id, tuple(sorted(roles)), result)
                commit_attempted = True
                work.commit()
        except AdministrationError as error:
            result = (
                "DENIED"
                if error.status in (401, 403)
                else "CONFLICT"
                if error.status == 409
                else "VALIDATION_ERROR"
                if error.status == 422
                else "ERROR"
            )
            emit_safely(
                self._audit, AuditEvent(context, action, target_id, role, result)
            )
            raise
        except Exception:
            result = (
                "UNKNOWN"
                if commit_attempted or getattr(work, "outcome_unknown", False)
                else "ERROR"
            )
            emit_safely(
                self._audit, AuditEvent(context, action, target_id, role, result)
            )
            raise
        emit_safely(
            self._audit, AuditEvent(context, action, target_id, role, state.result)
        )
        return state


class BootstrapAdmin:
    def __init__(self, unit_of_work, audit):
        self._work, self._audit = unit_of_work, audit

    def execute(self, raw_target, context):
        target_id, work, commit_attempted = None, None, False
        try:
            with self._work() as work:
                work.prepare_bootstrap()
                target_id = target_uuid(raw_target)
                target = work.users.get_by_id(target_id)
                if target is None:
                    raise AdministrationError("USER_NOT_FOUND")
                roles = set(target.roles)
                result = "NO_CHANGE"
                if Role.ADMIN not in roles:
                    if work.users.count_admins() != 0:
                        raise AdministrationError("BOOTSTRAP_ALREADY_INITIALIZED")
                    work.users.assign_role(target_id, Role.ADMIN)
                    roles.add(Role.ADMIN)
                    result = "APPLIED"
                state = RoleState(target_id, tuple(sorted(roles)), result)
                commit_attempted = True
                work.commit()
        except AdministrationError as error:
            result = (
                "VALIDATION_ERROR"
                if error.status == 422
                else "CONFLICT"
                if error.status == 409
                else "ERROR"
            )
            emit_safely(
                self._audit,
                AuditEvent(context, "ADMIN_BOOTSTRAP", target_id, Role.ADMIN, result),
            )
            raise
        except Exception:
            result = (
                "UNKNOWN"
                if commit_attempted or getattr(work, "outcome_unknown", False)
                else "ERROR"
            )
            emit_safely(
                self._audit,
                AuditEvent(context, "ADMIN_BOOTSTRAP", target_id, Role.ADMIN, result),
            )
            raise
        emit_safely(
            self._audit,
            AuditEvent(context, "ADMIN_BOOTSTRAP", target_id, Role.ADMIN, state.result),
        )
        return state
