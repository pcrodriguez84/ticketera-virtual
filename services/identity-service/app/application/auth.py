"""Authentication use cases; credentials remain private to application ports."""

from dataclasses import dataclass, field

from app.domain.email import normalize_and_validate_email
from app.domain.user import User


class InvalidCredentialsError(Exception):
    pass


@dataclass(frozen=True, repr=False)
class Credentials:
    user: User
    password_hash: str = field(repr=False)


class Login:
    def __init__(self, unit_of_work, hasher, tokens):
        self._unit_of_work = unit_of_work
        self._hasher = hasher
        self._tokens = tokens
        # One real, equal-cost verification even for an unknown account.
        self._dummy_hash = hasher.hash("dummy-password-not-an-account")

    @property
    def expires_in(self):
        return self._tokens.ttl_seconds

    def execute(self, email, password):
        email = normalize_and_validate_email(email)
        with self._unit_of_work() as work:
            credentials = work.users.get_credentials(email)
        # Release the DB connection before expensive PBKDF2 work. Issue only
        # after successful context exit (including rollback/close).
        digest = credentials.password_hash if credentials else self._dummy_hash
        valid = self._hasher.verify(password, digest)
        if not valid or credentials is None:
            raise InvalidCredentialsError()
        return self._tokens.issue(credentials.user)


class GetProfile:
    def __init__(self, unit_of_work):
        self._unit_of_work = unit_of_work

    def execute(self, user_id):
        with self._unit_of_work() as work:
            user = work.users.get_by_id(user_id)
        if user is None:
            raise InvalidCredentialsError()
        return user
