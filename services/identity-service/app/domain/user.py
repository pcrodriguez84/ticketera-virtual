from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from app.domain.email import normalize_and_validate_email


class Role(StrEnum):
    ADMIN = "ADMIN"
    EVENT_OWNER = "EVENT_OWNER"
    CUSTOMER = "CUSTOMER"


class InvalidUserError(ValueError):
    """A user invariant is not satisfied; messages never include input values."""


@dataclass(frozen=True, slots=True, kw_only=True)
class User:
    id: UUID
    email: str
    display_name: str
    roles: tuple[Role, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID):
            raise InvalidUserError("User id must be a UUID")
        email = normalize_and_validate_email(self.email)
        if not isinstance(self.display_name, str) or not (
            1 <= len(self.display_name) <= 120
        ):
            raise InvalidUserError("User display name must have 1 to 120 characters")

        # A sequence retains duplicate assignments until they can be rejected.
        if not isinstance(self.roles, (list, tuple)) or not self.roles:
            raise InvalidUserError("User roles must be a non-empty list or tuple")
        roles = []
        for value in self.roles:
            if not isinstance(value, (str, Role)):
                raise InvalidUserError("Unknown user role")
            try:
                role = Role(value)
            except ValueError:
                raise InvalidUserError("Unknown user role") from None
            if role in roles:
                raise InvalidUserError("Duplicate user role")
            roles.append(role)

        if (
            not isinstance(self.created_at, datetime)
            or self.created_at.utcoffset() is None
        ):
            raise InvalidUserError("User creation date must be timezone-aware")
        try:
            created_at = self.created_at.astimezone(UTC)
        except (OverflowError, ValueError):
            raise InvalidUserError(
                "User creation date cannot be represented in UTC"
            ) from None

        object.__setattr__(self, "email", email)
        object.__setattr__(self, "roles", tuple(roles))
        object.__setattr__(self, "created_at", created_at)
