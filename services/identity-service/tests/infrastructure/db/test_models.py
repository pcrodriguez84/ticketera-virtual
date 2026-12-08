import socket
from datetime import UTC, datetime
from uuid import UUID

import dns.resolver
import pytest
import sqlalchemy
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    String,
    Text,
    UniqueConstraint,
    inspect,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import MANYTOONE, ONETOMANY
from sqlalchemy.schema import CreateTable

from app.domain.email import InvalidEmailError, normalize_and_validate_email
from app.domain.user import Role
from app.infrastructure.db.base import Base
from app.infrastructure.db.models import UserModel, UserRoleModel


@pytest.fixture(autouse=True)
def forbid_database_and_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("B2 tests must not create engines, sessions or network connections")

    monkeypatch.setattr(sqlalchemy, "create_engine", forbidden)
    monkeypatch.setattr(sqlalchemy.engine.Engine, "__init__", forbidden)
    monkeypatch.setattr(sqlalchemy.orm.Session, "__init__", forbidden)
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def make_user(**overrides):
    values = {
        "id": UUID("11cc094c-d19a-49aa-8ea9-6f3e4333a62f"),
        "email": "cliente@example.com",
        "display_name": "Cliente",
        "password_hash": "synthetic-hash-placeholder",
        "created_at": datetime(2026, 11, 24, tzinfo=UTC),
    }
    values.update(overrides)
    return UserModel(**values)


def ddl(table):
    return str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_only_identity_tables_are_registered():
    assert Base.metadata.schema == "identity"
    assert set(Base.metadata.tables) == {"identity.users", "identity.user_roles"}
    assert all(table.schema == "identity" for table in Base.metadata.tables.values())
    assert UserModel.metadata is UserRoleModel.metadata is Base.metadata


def test_users_columns_and_postgresql_types():
    columns = UserModel.__table__.c
    assert set(columns.keys()) == {
        "id",
        "email",
        "display_name",
        "password_hash",
        "created_at",
    }
    assert isinstance(columns.id.type, PGUUID)
    assert columns.id.type.as_uuid is True
    assert columns.id.primary_key is True
    assert isinstance(columns.email.type, Text)
    assert columns.email.type.collation == "C"
    assert isinstance(columns.display_name.type, String)
    assert columns.display_name.type.length == 120
    assert isinstance(columns.password_hash.type, Text)
    assert isinstance(columns.created_at.type, DateTime)
    assert columns.created_at.type.timezone is True
    assert all(column.nullable is False for column in columns)


def test_users_constraints_are_named_and_not_duplicated_by_indexes():
    table = UserModel.__table__
    assert table.primary_key.name == "pk_users"
    assert list(table.primary_key.columns.keys()) == ["id"]
    unique = [c for c in table.constraints if isinstance(c, UniqueConstraint)]
    assert len(unique) == 1
    assert unique[0].name == "uq_users_email"
    assert list(unique[0].columns.keys()) == ["email"]
    checks = [c for c in table.constraints if isinstance(c, CheckConstraint)]
    assert len(checks) == 1
    assert checks[0].name == "ck_users_display_name_length"
    assert str(checks[0].sqltext) == "char_length(display_name) BETWEEN 1 AND 120"
    assert not table.indexes


def test_user_roles_columns_and_composite_key():
    table = UserRoleModel.__table__
    assert set(table.c.keys()) == {"user_id", "role"}
    assert isinstance(table.c.user_id.type, PGUUID)
    assert table.c.user_id.type.as_uuid is True
    assert isinstance(table.c.role.type, Text)
    assert table.c.role.type.collation == "C"
    assert all(column.nullable is False for column in table.c)
    assert table.primary_key.name == "pk_user_roles"
    assert list(table.primary_key.columns.keys()) == ["user_id", "role"]


def test_role_constraint_contains_exactly_the_contractual_values():
    checks = [
        c for c in UserRoleModel.__table__.constraints if isinstance(c, CheckConstraint)
    ]
    assert len(checks) == 1
    assert checks[0].name == "ck_user_roles_role_allowed"
    sql = str(
        checks[0].sqltext.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert sql == "role IN ('ADMIN', 'EVENT_OWNER', 'CUSTOMER')"
    assert {role.value for role in Role} == {"ADMIN", "EVENT_OWNER", "CUSTOMER"}


def test_foreign_keys_remain_in_identity_without_delete_cascade():
    foreign_keys = [
        fk for table in Base.metadata.tables.values() for fk in table.foreign_keys
    ]
    assert len(foreign_keys) == 1
    fk = foreign_keys[0]
    assert fk.target_fullname == "identity.users.id"
    assert fk.column is UserModel.__table__.c.id
    assert fk.constraint.name == "fk_user_roles_user_id_users"
    assert fk.ondelete is None
    assert fk.onupdate is None


def test_columns_have_no_automatic_values():
    for table in Base.metadata.tables.values():
        for column in table.c:
            assert column.default is None
            assert column.server_default is None
            assert column.onupdate is None
            assert column.server_onupdate is None
            assert column.identity is None
            assert column.computed is None


def test_relationship_cardinality_loading_and_cascades():
    roles = inspect(UserModel).relationships["roles"]
    user = inspect(UserRoleModel).relationships["user"]
    assert roles.direction is ONETOMANY
    assert user.direction is MANYTOONE
    assert roles.mapper.class_ is UserRoleModel
    assert user.mapper.class_ is UserModel
    assert roles.back_populates == "user"
    assert user.back_populates == "roles"
    assert roles.uselist is True
    assert user.uselist is False
    for relation in (roles, user):
        assert relation.lazy == "raise"
        assert set(relation.cascade) == {"save-update", "merge"}
        assert relation.secondary is None


def test_transient_relationship_keeps_explicit_roles_only():
    user = make_user()
    assert user.roles == []
    assignments = [UserRoleModel(role="ADMIN"), UserRoleModel(role="EVENT_OWNER")]
    user.roles = assignments
    assert [assignment.role for assignment in user.roles] == ["ADMIN", "EVENT_OWNER"]
    assert all(assignment.user is user for assignment in user.roles)
    assert user.password_hash == "synthetic-hash-placeholder"


def test_relationship_does_not_silently_deduplicate_assignments():
    user = make_user()
    user.roles = [UserRoleModel(role="ADMIN"), UserRoleModel(role="ADMIN")]
    assert len(user.roles) == 2
    # The composite PK is declared; its enforcement needs PostgreSQL, not this list.


@pytest.mark.parametrize(
    "value",
    [
        "  Cliente@Example.COM  ",
        "Nombre.Apellido+Ventas@example.com",
        "U\u0308SER@example.com",
        "ÜSER@example.com",
        "User@BÜCHER.DE",
        "User@xn--bcher-kva.de",
    ],
)
def test_ordinary_email_assignments_reuse_domain_normalization(value):
    expected = normalize_and_validate_email(value)
    assert expected == value.strip().lower()
    user = make_user(email=value)
    assert user.email == expected
    user.email = "\t" + value + "\n"
    assert user.email == expected


@pytest.mark.parametrize(
    "value", ["bad-email", "cliente@@example.com", "   ", None, 42]
)
def test_invalid_email_assignment_is_rejected_without_changing_previous_value(value):
    user = make_user()
    with pytest.raises(InvalidEmailError):
        user.email = value
    assert user.email == "cliente@example.com"
    with pytest.raises(InvalidEmailError):
        make_user(email=value)


def test_postgresql_users_ddl_declares_constraints_and_types():
    sql = ddl(UserModel.__table__)
    assert "CREATE TABLE identity.users" in sql
    for fragment in (
        "id UUID NOT NULL",
        'email TEXT COLLATE "C" NOT NULL',
        "display_name VARCHAR(120) NOT NULL",
        "password_hash TEXT NOT NULL",
        "created_at TIMESTAMP WITH TIME ZONE NOT NULL",
        "CONSTRAINT pk_users PRIMARY KEY (id)",
        "CONSTRAINT uq_users_email UNIQUE (email)",
        "CHECK (char_length(display_name) BETWEEN 1 AND 120)",
    ):
        assert fragment in sql
    assert "DEFAULT" not in sql


def test_postgresql_user_roles_ddl_declares_constraints_and_types():
    sql = ddl(UserRoleModel.__table__)
    assert "CREATE TABLE identity.user_roles" in sql
    for fragment in (
        "user_id UUID NOT NULL",
        'role TEXT COLLATE "C" NOT NULL',
        "CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role)",
        "CHECK (role IN ('ADMIN', 'EVENT_OWNER', 'CUSTOMER'))",
        "FOREIGN KEY(user_id) REFERENCES identity.users (id)",
    ):
        assert fragment in sql
    assert "ON DELETE" not in sql
    assert "DEFAULT" not in sql
