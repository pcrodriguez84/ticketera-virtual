"""Marker and excess-ACL scenarios prepared administratively, no admin credentials."""

from dataclasses import replace
from secrets import token_urlsafe

import pytest
from pydantic import SecretStr

from app.infrastructure.db.migration_online import (
    _IDENTITY_SQL,
    _PRIVILEGES_SQL,
    MigrationOperation,
    OnlineMigrationError,
)
from integration.contracts import CaseStatus, VerificationOperation, required_assertions
from integration.test_migrations_postgres import (
    VerificationFailure,
    _guard,
    _migrate,
    _require,
    _rows,
    _scalar,
)
from integration.test_postgres_constraints import _expect_sqlstate, _rollback_probe

_COLUMN_PRIVILEGES = {
    VerificationOperation.COLUMN_INSERT: "INSERT",
    VerificationOperation.COLUMN_UPDATE: "UPDATE",
    VerificationOperation.COLUMN_REFERENCES: "REFERENCES",
    VerificationOperation.PUBLIC_COLUMN_UPDATE: "UPDATE",
    VerificationOperation.INHERITED_COLUMN_UPDATE: "UPDATE",
}
_ACL_CASES = tuple(_COLUMN_PRIVILEGES) + (
    VerificationOperation.MAINTAIN,
    VerificationOperation.MEMBERSHIP,
)


def _negative_identity(connection, target):
    identity = connection.execute(_IDENTITY_SQL).mappings().one()
    _require(
        type(identity["server_version"]) is int
        and identity["server_version"] // 10000 == 17
        and identity["database"] == target.database
        and identity["username"] == identity["session_user"] == target.username
        and identity["schema_owner"] == target.username
    )


def _expect_coordinator_rejected(connection, settings, target, allowed_messages):
    rejected = False
    try:
        _migrate(connection, settings, target, MigrationOperation.CURRENT)
    except OnlineMigrationError as error:
        # Compare only known constant messages; never serialize the exception.
        rejected = str(error) in allowed_messages
    _require(rejected and not connection.in_transaction())


def _acl_signal(connection, target, operation):
    with connection.begin():
        _negative_identity(connection, target)
        privileges = connection.execute(_PRIVILEGES_SQL).mappings().one()
        _require(
            privileges["superuser"] is False and privileges["owns_database"] is False
        )
        if operation in _COLUMN_PRIVILEGES:
            grant = _COLUMN_PRIVILEGES[operation]
            _require(
                _scalar(
                    connection,
                    "SELECT pg_catalog.has_any_column_privilege("
                    "'events.probe', :privilege)",
                    {"privilege": grant},
                )
                is True
            )
            _require(
                _scalar(
                    connection,
                    "SELECT pg_catalog.has_table_privilege("
                    "'events.probe','INSERT,UPDATE,REFERENCES')",
                )
                is False
            )
            _require(privileges["foreign_column_write"] is True)
        elif operation is VerificationOperation.MAINTAIN:
            _require(
                _scalar(
                    connection,
                    "SELECT pg_catalog.has_table_privilege('events.probe','MAINTAIN')",
                )
                is True
            )
            _require(privileges["foreign_table_write"] is True)
        elif operation is VerificationOperation.MEMBERSHIP:
            _require(privileges["memberships"] is True)
        else:
            raise VerificationFailure()
        if operation is VerificationOperation.PUBLIC_COLUMN_UPDATE:
            _require(
                _scalar(
                    connection,
                    """
SELECT EXISTS (
 SELECT 1 FROM pg_catalog.pg_attribute a
 CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) acl
 WHERE a.attrelid='events.probe'::regclass AND a.attname='payload'
 AND acl.grantee=0 AND acl.privilege_type='UPDATE'
)
""",
                )
                is True
            )
        if operation in (
            VerificationOperation.MEMBERSHIP,
            VerificationOperation.INHERITED_COLUMN_UPDATE,
        ):
            member = _rows(
                connection,
                """
SELECT m.inherit_option,m.set_option FROM pg_catalog.pg_auth_members m
JOIN pg_catalog.pg_roles parent ON parent.oid=m.roleid
JOIN pg_catalog.pg_roles child ON child.oid=m.member
WHERE child.rolname=current_user AND parent.rolname=:role
""",
                {"role": f"identity_group_{target.run_id}"},
            )
            _require(
                member
                == (
                    (operation is VerificationOperation.INHERITED_COLUMN_UPDATE, False),
                )
            )
            _require(privileges["memberships"] is True)


def _run(connection, settings, target, operation):
    if operation in _ACL_CASES:
        _acl_signal(connection, target, operation)
        _expect_coordinator_rejected(
            connection, settings, target, ("Migration role privileges rejected",)
        )
    elif operation is VerificationOperation.MARKER_VALID:
        _guard(connection, settings, target)
        with _rollback_probe(connection):
            _require(
                _scalar(connection, "SELECT count(*) FROM identity_fixture.marker") == 1
            )
            for statement in (
                "UPDATE identity_fixture.marker SET run_id='synthetic' WHERE false",
                "DELETE FROM identity_fixture.marker WHERE false",
            ):
                _expect_sqlstate(connection, statement, {}, "42501")
    elif operation is VerificationOperation.MARKER_INVALID:
        _guard(connection, settings, target)
        nonce = token_urlsafe(48)
        while nonce == target.marker.get_secret_value():
            nonce = token_urlsafe(48)
        wrong = replace(target, marker=SecretStr(nonce))
        _expect_coordinator_rejected(
            connection, settings, wrong, ("Migration fixture marker rejected",)
        )
    elif operation in (
        VerificationOperation.MARKER_ABSENT,
        VerificationOperation.MARKER_OWNER,
    ):
        with connection.begin():
            _negative_identity(connection, target)
            if operation is VerificationOperation.MARKER_ABSENT:
                _require(
                    _scalar(connection, "SELECT count(*) FROM identity_fixture.marker")
                    == 0
                )
            else:
                _require(
                    _rows(
                        connection,
                        """
SELECT pg_catalog.pg_get_userbyid(c.relowner) FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='identity_fixture' AND c.relname='marker'
""",
                    )
                    == ((f"identity_decoy_{target.run_id}",),)
                )
        message = (
            "Migration fixture verification failed"
            if operation is VerificationOperation.MARKER_ABSENT
            else "Migration fixture marker rejected"
        )
        _expect_coordinator_rejected(connection, settings, target, (message,))
    else:
        raise VerificationFailure()
    return required_assertions(operation)


@pytest.mark.parametrize(
    "operation",
    [
        VerificationOperation.MARKER_VALID,
        VerificationOperation.MARKER_INVALID,
        VerificationOperation.MARKER_ABSENT,
        VerificationOperation.MARKER_OWNER,
    ],
)
def test_marker_accreditation(integration_runtime, operation):
    assert integration_runtime.verify(operation).status is CaseStatus.PASSED


@pytest.mark.parametrize("operation", _ACL_CASES)
def test_excessive_privileges_are_rejected(integration_runtime, operation):
    assert integration_runtime.verify(operation).status is CaseStatus.PASSED
