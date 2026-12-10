"""Fixed synthetic DML probes. No SQL runs on import or pytest collection."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy.exc import DBAPIError

from integration.contracts import CaseStatus, VerificationOperation, required_assertions
from integration.test_migrations_postgres import (
    VerificationFailure,
    _no_cascade,
    _rebuild,
    _require,
    _rows,
)

_INSERT_USER = """
INSERT INTO identity.users(id,email,display_name,password_hash,created_at)
VALUES (:id,:email,:display_name,:password_hash,:created_at)
"""
_INSERT_ROLE = "INSERT INTO identity.user_roles(user_id,role) VALUES (:user_id,:role)"


@contextmanager
def _rollback_probe(connection):
    transaction = connection.begin()
    try:
        yield
    finally:
        transaction.rollback()


def _user(**changes):
    identity = uuid4()
    values = {
        "id": identity,
        "email": f"{identity}@fixture.invalid",
        "display_name": "Synthetic",
        "password_hash": "synthetic-not-an-authentication-credential",
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
    }
    values.update(changes)
    return values


def _write(connection, query, parameters):
    from sqlalchemy import text

    connection.execute(text(query), parameters)


def _expect_sqlstate(connection, query, parameters, expected):
    observed = None
    try:
        with connection.begin_nested():
            _write(connection, query, parameters)
    except DBAPIError as error:
        observed = getattr(error.orig, "sqlstate", None)
    # Never propagate driver exception text/parameters as assertion messages.
    _require(observed == expected)


def _constraint_cases(connection):
    first = _user()
    _write(connection, _INSERT_USER, first)
    _write(connection, _INSERT_ROLE, {"user_id": first["id"], "role": "ADMIN"})
    _expect_sqlstate(connection, _INSERT_USER, _user(id=first["id"]), "23505")
    _expect_sqlstate(connection, _INSERT_USER, _user(email=first["email"]), "23505")
    _expect_sqlstate(
        connection, _INSERT_ROLE, {"user_id": first["id"], "role": "ADMIN"}, "23505"
    )
    _expect_sqlstate(
        connection, _INSERT_ROLE, {"user_id": uuid4(), "role": "ADMIN"}, "23503"
    )
    _expect_sqlstate(
        connection,
        "DELETE FROM identity.users WHERE id=:id",
        {"id": first["id"]},
        "23503",
    )
    _expect_sqlstate(connection, _INSERT_USER, _user(display_name=""), "23514")
    _expect_sqlstate(connection, _INSERT_USER, _user(display_name="x" * 121), "22001")
    for name in ("x", "é" * 120):
        _write(connection, _INSERT_USER, _user(display_name=name))
    for role in ("admin", "OWNER", "ＡＤＭＩＮ", "ADMIN "):
        _expect_sqlstate(
            connection, _INSERT_ROLE, {"user_id": first["id"], "role": role}, "23514"
        )
    for role in ("CUSTOMER", "EVENT_OWNER"):
        _write(connection, _INSERT_ROLE, {"user_id": first["id"], "role": role})
    for column in ("id", "email", "display_name", "password_hash", "created_at"):
        _expect_sqlstate(connection, _INSERT_USER, _user(**{column: None}), "23502")
    for values in (
        {"user_id": None, "role": "CUSTOMER"},
        {"user_id": first["id"], "role": None},
    ):
        _expect_sqlstate(connection, _INSERT_ROLE, values, "23502")


def _type_cases(connection):
    stamp = datetime(
        2026, 1, 2, 13, 45, 12, 123456, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )
    row = _user(created_at=stamp, display_name="é" * 120)
    _write(connection, _INSERT_USER, row)
    returned = _rows(
        connection,
        "SELECT id,created_at,char_length(display_name) "
        "FROM identity.users WHERE id=:id",
        {"id": row["id"]},
    )
    _require(len(returned) == 1)
    _require(isinstance(returned[0][0], UUID) and returned[0][0] == row["id"])
    _require(
        returned[0][1].tzinfo is not None and returned[0][1] == stamp.astimezone(UTC)
    )
    _require(returned[0][1].microsecond == 123456 and returned[0][2] == 120)
    for email in (
        "Case@fixture.invalid",
        "case@fixture.invalid",
        "unicode-é@fixture.invalid",
        "unicode-e\u0301@fixture.invalid",
    ):
        _write(connection, _INSERT_USER, _user(email=email))
    for email in ("Case@fixture.invalid", "unicode-é@fixture.invalid"):
        _expect_sqlstate(connection, _INSERT_USER, _user(email=email), "23505")
    collations = _rows(
        connection,
        """
SELECT cn.nspname,co.collname FROM pg_catalog.pg_attribute a
JOIN pg_catalog.pg_class c ON c.oid=a.attrelid
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
JOIN pg_catalog.pg_collation co ON co.oid=a.attcollation
JOIN pg_catalog.pg_namespace cn ON cn.oid=co.collnamespace
WHERE n.nspname='identity' AND ((c.relname='users' AND a.attname='email')
 OR (c.relname='user_roles' AND a.attname='role')) ORDER BY c.relname
""",
    )
    _require(collations == (("pg_catalog", "C"), ("pg_catalog", "C")))


def _run(connection, settings, target, operation):
    if operation not in (
        VerificationOperation.CONSTRAINTS,
        VerificationOperation.TYPES_COLLATION,
    ):
        raise VerificationFailure()
    _rebuild(connection, settings, target)
    _no_cascade(connection)
    with _rollback_probe(connection):
        if operation is VerificationOperation.CONSTRAINTS:
            _constraint_cases(connection)
        else:
            _type_cases(connection)
    return required_assertions(operation)


def test_pk_fk_unique_check_not_null(integration_runtime):
    result = integration_runtime.verify(VerificationOperation.CONSTRAINTS)
    assert result.status is CaseStatus.PASSED


def test_uuid_timestamptz_collation_and_unicode(integration_runtime):
    result = integration_runtime.verify(VerificationOperation.TYPES_COLLATION)
    assert result.status is CaseStatus.PASSED
