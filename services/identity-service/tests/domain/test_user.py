from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from uuid import UUID

import pytest

from app.domain.email import InvalidEmailError
from app.domain.user import InvalidUserError, Role, User

USER_ID = UUID("11cc094c-d19a-49aa-8ea9-6f3e4333a62f")
CREATED_AT = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


def make_user(**overrides):
    values = {
        "id": USER_ID,
        "email": "cliente@example.com",
        "display_name": "Cliente",
        "roles": (Role.CUSTOMER,),
        "created_at": CREATED_AT,
    }
    values.update(overrides)
    return User(**values)


def test_s01_user_keeps_normalized_email():
    user = make_user(email="  Cliente@Example.COM  ")
    assert user.email == "cliente@example.com"
    assert user.id == USER_ID
    assert user.created_at == CREATED_AT


def test_s03_user_cannot_be_created_with_invalid_email():
    with pytest.raises(InvalidEmailError):
        make_user(email=" invalid-email ")


@pytest.mark.parametrize(
    "roles",
    [
        (Role.ADMIN, Role.EVENT_OWNER),
        (Role.CUSTOMER, Role.EVENT_OWNER),
        tuple(Role),
    ],
)
def test_s08_multiple_explicit_roles_are_preserved(roles):
    assert make_user(roles=roles).roles == roles


@pytest.mark.parametrize("role", list(Role))
def test_s09_roles_have_no_implicit_assignments(role):
    assert make_user(roles=(role,)).roles == (role,)


def test_role_values_match_the_domain_contract():
    assert {role.value for role in Role} == {"ADMIN", "EVENT_OWNER", "CUSTOMER"}


def test_explicit_role_strings_become_enum_members():
    roles = make_user(roles=["ADMIN", "CUSTOMER"]).roles
    assert roles == (Role.ADMIN, Role.CUSTOMER)
    assert all(isinstance(role, Role) for role in roles)


@pytest.mark.parametrize(
    "roles",
    [
        (Role.ADMIN, Role.ADMIN),
        (Role.CUSTOMER, "CUSTOMER"),
        ["EVENT_OWNER", "EVENT_OWNER"],
    ],
)
def test_s10_duplicate_roles_are_rejected(roles):
    with pytest.raises(InvalidUserError, match="Duplicate user role"):
        make_user(roles=roles)


@pytest.mark.parametrize("role", ["SERVICE", "admin", "", "PRIVATE_INPUT", 1, None, []])
def test_s10_unknown_roles_are_rejected_without_echoing_input(role):
    with pytest.raises(InvalidUserError) as caught:
        make_user(roles=(role,))
    assert str(caught.value) == "Unknown user role"


@pytest.mark.parametrize("roles", [(), []])
def test_s11_empty_roles_are_rejected(roles):
    with pytest.raises(InvalidUserError):
        make_user(roles=roles)


@pytest.mark.parametrize("roles", [None, "ADMIN", {"ADMIN"}, {"role": "ADMIN"}, 1])
def test_roles_require_an_explicit_sequence(roles):
    with pytest.raises(InvalidUserError):
        make_user(roles=roles)


def test_user_cannot_be_created_without_explicit_roles():
    with pytest.raises(TypeError):
        User(
            id=USER_ID,
            email="cliente@example.com",
            display_name="Cliente",
            created_at=CREATED_AT,
        )


def test_mutable_input_cannot_change_user_roles():
    roles = [Role.ADMIN]
    user = make_user(roles=roles)
    roles.clear()
    assert user.roles == (Role.ADMIN,)
    with pytest.raises(TypeError):
        user.roles[0] = Role.CUSTOMER


@pytest.mark.parametrize(
    "field_name", ["id", "email", "display_name", "roles", "created_at"]
)
def test_user_is_immutable(field_name):
    user = make_user()
    with pytest.raises(FrozenInstanceError):
        setattr(user, field_name, None)


@pytest.mark.parametrize("value", [None, "not-a-uuid", str(USER_ID), 42])
def test_user_requires_a_uuid_object(value):
    with pytest.raises(InvalidUserError, match="User id must be a UUID"):
        make_user(id=value)


def test_uuid_is_not_restricted_to_a_specific_version():
    assert make_user(id=UUID(int=0)).id == UUID(int=0)


@pytest.mark.parametrize("name", ["A", "A" * 120, "   ", "  Cliente  ", "Ángela"])
def test_display_name_boundaries_and_content_are_preserved(name):
    assert make_user(display_name=name).display_name == name


@pytest.mark.parametrize("name", ["", "A" * 121, None, 123, b"Cliente"])
def test_display_name_requires_a_string_with_contractual_length(name):
    with pytest.raises(InvalidUserError):
        make_user(display_name=name)


@pytest.mark.parametrize("offset", [-3, 0, 5.5])
def test_creation_date_is_converted_to_utc_without_changing_the_instant(offset):
    supplied = datetime(2026, 11, 24, 12, tzinfo=timezone(timedelta(hours=offset)))
    user = make_user(created_at=supplied)
    assert user.created_at.tzinfo is UTC
    assert user.created_at == supplied
    assert user.created_at == supplied.astimezone(UTC)


class UndefinedOffset(tzinfo):
    def utcoffset(self, dt):
        return None


@pytest.mark.parametrize(
    "value",
    [
        None,
        "2026-11-24T12:00:00Z",
        datetime(2026, 11, 24),
        datetime(2026, 11, 24, tzinfo=UndefinedOffset()),
    ],
)
def test_creation_date_must_have_an_effective_timezone(value):
    with pytest.raises(InvalidUserError, match="timezone-aware"):
        make_user(created_at=value)


def test_creation_date_that_overflows_utc_is_rejected():
    supplied = datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=1)))
    with pytest.raises(InvalidUserError, match="cannot be represented in UTC"):
        make_user(created_at=supplied)


def test_user_contains_identity_fields_only():
    assert {field.name for field in fields(User)} == {
        "id",
        "email",
        "display_name",
        "roles",
        "created_at",
    }
