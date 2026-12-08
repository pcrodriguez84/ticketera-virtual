"""User/role adapter. Queries are schema-qualified by the unchanged B2 models."""

from uuid import UUID

from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.application.auth import Credentials
from app.application.errors import DuplicateEmailError, PersistenceError
from app.domain.email import normalize_and_validate_email
from app.domain.user import Role, User
from app.infrastructure.db.models import UserModel, UserRoleModel


def database_failure(error):
    # Only this precise PostgreSQL constraint is an email conflict. Never parse
    # error text or map all IntegrityError/23505 failures to HTTP 409.
    origin = getattr(error, "orig", None)
    diagnostic = getattr(origin, "diag", None)
    if (
        isinstance(error, IntegrityError)
        and getattr(origin, "sqlstate", None) == "23505"
        and getattr(diagnostic, "constraint_name", None) == "uq_users_email"
        and getattr(diagnostic, "schema_name", None) == "identity"
        and getattr(diagnostic, "table_name", None) == "users"
    ):
        return DuplicateEmailError
    return PersistenceError


class SQLAlchemyUserRepository:
    def __init__(self, session: Session):
        self._session = session
        self._active = True

    def deactivate(self):
        self._active = False
        self._session = None

    def _require_active(self):
        if not self._active:
            raise PersistenceError()

    def add(self, user: User, password_hash: str) -> None:
        self._require_active()
        # Recheck invariants at the persistence boundary, including non-empty roles.
        validated = User(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            roles=user.roles,
            created_at=user.created_at,
        )
        if type(password_hash) is not str or not password_hash:
            raise PersistenceError()
        entity = UserModel(
            id=validated.id,
            email=validated.email,
            display_name=validated.display_name,
            password_hash=password_hash,
            created_at=validated.created_at,
        )
        entity.roles = [
            UserRoleModel(user_id=validated.id, role=role.value)
            for role in validated.roles
        ]
        failure = None
        try:
            self._session.add(entity)
            self._session.flush()
        except SQLAlchemyError as error:
            failure = database_failure(error)
        if failure is not None:
            raise failure() from None

    def get_by_id(self, user_id: UUID) -> User | None:
        if not isinstance(user_id, UUID):
            raise ValueError("User id must be a UUID")
        return self._get(UserModel.id == user_id)

    def assign_role(self, user_id: UUID, role: Role) -> None:
        self._change_role(
            insert(UserRoleModel).values(user_id=user_id, role=role.value)
        )

    def revoke_role(self, user_id: UUID, role: Role) -> None:
        self._change_role(
            delete(UserRoleModel)
            .where(UserRoleModel.user_id == user_id, UserRoleModel.role == role.value)
            .execution_options(synchronize_session=False)
        )

    def _change_role(self, statement):
        self._require_active()
        try:
            result = self._session.execute(
                statement.execution_options(preserve_rowcount=True)
            )
            if result.rowcount != 1:
                raise PersistenceError()
        except SQLAlchemyError:
            raise PersistenceError() from None

    def count_admins(self) -> int:
        self._require_active()
        try:
            count = self._session.execute(
                select(func.count())
                .select_from(UserRoleModel)
                .where(UserRoleModel.role == Role.ADMIN.value)
            ).scalar_one()
            if type(count) is not int or count < 0:
                raise PersistenceError()
            return count
        except SQLAlchemyError:
            raise PersistenceError() from None

    def get_by_email(self, email: str) -> User | None:
        return self._get(UserModel.email == normalize_and_validate_email(email))

    def get_credentials(self, email: str) -> Credentials | None:
        self._require_active()
        email = normalize_and_validate_email(email)
        try:
            entity = self._session.execute(
                select(UserModel)
                .options(selectinload(UserModel.roles))
                .where(UserModel.email == email)
            ).scalar_one_or_none()
            if entity is None:
                return None
            user = User(
                id=entity.id,
                email=entity.email,
                display_name=entity.display_name,
                roles=tuple(
                    Role(r.role) for r in sorted(entity.roles, key=lambda r: r.role)
                ),
                created_at=entity.created_at,
            )
            if type(entity.password_hash) is not str or not entity.password_hash:
                raise PersistenceError()
            return Credentials(user, entity.password_hash)
        except (SQLAlchemyError, ValueError):
            raise PersistenceError() from None

    def _get(self, predicate) -> User | None:
        self._require_active()
        failure = None
        try:
            entity = self._session.execute(
                select(UserModel)
                .options(selectinload(UserModel.roles))
                .where(predicate)
            ).scalar_one_or_none()
            if entity is None:
                return None
            return User(
                id=entity.id,
                email=entity.email,
                display_name=entity.display_name,
                roles=tuple(
                    Role(role.role)
                    for role in sorted(entity.roles, key=lambda role: role.role)
                ),
                created_at=entity.created_at,
            )
        except SQLAlchemyError as error:
            failure = database_failure(error)
        raise failure() from None
