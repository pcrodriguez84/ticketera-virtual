from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.application.errors import InvalidRegistrationError
from app.application.ports import PasswordHasher, UnitOfWork
from app.domain.email import InvalidEmailError, normalize_and_validate_email
from app.domain.user import InvalidUserError, Role, User


@dataclass(frozen=True)
class RegisterCommand:
    email: str
    password: str = field(repr=False)
    display_name: str


class RegisterCustomer:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        hasher: PasswordHasher,
        *,
        new_id: Callable[[], UUID] = uuid4,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._uow_factory = uow_factory
        self._hasher = hasher
        self._new_id = new_id
        self._clock = clock

    def execute(self, command: RegisterCommand) -> User:
        if type(command) is not RegisterCommand or type(command.password) is not str:
            raise InvalidRegistrationError()
        if not 8 <= len(command.password) <= 128:
            raise InvalidRegistrationError()
        try:
            command.password.encode("utf-8")
            email = normalize_and_validate_email(command.email)
            user = User(
                id=self._new_id(),
                email=email,
                display_name=command.display_name,
                roles=(Role.CUSTOMER,),
                created_at=self._clock(),
            )
        except (InvalidEmailError, InvalidUserError, UnicodeError):
            raise InvalidRegistrationError() from None
        # Hash before acquiring a DB connection; never send plaintext to repository.
        password_hash = self._hasher.hash(command.password)
        with self._uow_factory() as work:
            work.users.add(user, password_hash)
            work.commit()
        # Only return after commit AND cleanup succeeded. No ORM objects escape.
        return user
