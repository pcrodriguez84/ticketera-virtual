"""Real PostgreSQL assertions, inert on import/collection; executed only via factory."""

import json
import sys

from alembic.operations import ops
from sqlalchemy import text

from app.infrastructure.db import migration_scope
from app.infrastructure.db.migration_online import MigrationOperation, run_migration
from integration.contracts import (
    CaseStatus,
    VerificationOperation,
    required_assertions,
)

REVISION = "0001_create_identity_tables"


class VerificationFailure(RuntimeError):
    def __init__(self):
        super().__init__("verification_failed")


def _require(condition):
    if not condition:
        raise VerificationFailure()


def _rows(connection, query, parameters=None):
    return tuple(
        tuple(row) for row in connection.execute(text(query), parameters or {}).all()
    )


def _scalar(connection, query, parameters=None):
    return connection.execute(text(query), parameters or {}).scalar_one()


def _catalog(connection, schemas):
    # Caller schemas are private fixed tuples, never public SQL/identifier input.
    parameters = {"schemas": list(schemas)}
    with connection.begin():
        relations = _rows(
            connection,
            """
SELECT n.nspname, c.relname, c.relkind, pg_catalog.pg_get_userbyid(c.relowner),
       COALESCE(c.relacl::text, '')
FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname = ANY(:schemas) ORDER BY n.nspname,c.relname
""",
            parameters,
        )
        columns = _rows(
            connection,
            """
SELECT n.nspname,c.relname,a.attname,pg_catalog.format_type(a.atttypid,a.atttypmod),
       a.attnotnull,COALESCE(co.collname,''),COALESCE(a.attacl::text,'')
FROM pg_catalog.pg_attribute a JOIN pg_catalog.pg_class c ON c.oid=a.attrelid
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
LEFT JOIN pg_catalog.pg_collation co ON co.oid=a.attcollation
WHERE n.nspname = ANY(:schemas) AND a.attnum>0 AND NOT a.attisdropped
ORDER BY n.nspname,c.relname,a.attnum
""",
            parameters,
        )
        constraints = _rows(
            connection,
            """
SELECT n.nspname,c.relname,k.conname,k.contype,pg_catalog.pg_get_constraintdef(k.oid)
FROM pg_catalog.pg_constraint k JOIN pg_catalog.pg_class c ON c.oid=k.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname = ANY(:schemas) ORDER BY n.nspname,c.relname,k.conname
""",
            parameters,
        )
        namespaces = _rows(
            connection,
            """
SELECT nspname,pg_catalog.pg_get_userbyid(nspowner),COALESCE(nspacl::text,'')
FROM pg_catalog.pg_namespace WHERE nspname=ANY(:schemas) ORDER BY nspname
""",
            parameters,
        )
    return relations, columns, constraints, namespaces


def _tables(connection):
    with connection.begin():
        return _rows(
            connection,
            """
SELECT c.relname FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='identity' AND c.relkind IN ('r','p') ORDER BY c.relname
""",
        )


def _version(connection):
    with connection.begin():
        exists = _scalar(
            connection,
            "SELECT pg_catalog.to_regclass('identity.alembic_version') IS NOT NULL",
        )
        if not exists:
            return None
        return _rows(
            connection,
            "SELECT version_num FROM identity.alembic_version ORDER BY version_num",
        )


def _data_fingerprints(connection):
    # Only fingerprints of synthetic Identity data leave PostgreSQL, never rows.
    with connection.begin():
        connection.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        users = _rows(
            connection,
            """
SELECT count(*),pg_catalog.md5(
 COALESCE(string_agg(row_to_json(t)::text,'' ORDER BY id),''))
FROM identity.users t
""",
        )
        roles = _rows(
            connection,
            """
SELECT count(*),pg_catalog.md5(
 COALESCE(string_agg(row_to_json(t)::text,'' ORDER BY user_id,role),''))
FROM identity.user_roles t
""",
        )
    return users, roles


def _state(connection):
    return (
        _catalog(connection, ("identity",)),
        _version(connection),
        _data_fingerprints(connection),
    )


def _migrate(connection, settings, target, operation):
    # The public coordinator is the sole Alembic executor, including fixed
    # prerequisites of a verification. Never command.upgrade/config bypasses.
    from integration.connections import _authorize_substep

    _authorize_substep(connection, settings, target, operation)
    run_migration(connection, settings, target, operation)


def _seed_synthetic(connection):
    from integration.test_postgres_constraints import (
        _INSERT_ROLE,
        _INSERT_USER,
        _user,
        _write,
    )

    user = _user()
    with connection.begin():
        _write(connection, _INSERT_USER, user)
        for role in ("ADMIN", "EVENT_OWNER", "CUSTOMER"):
            _write(connection, _INSERT_ROLE, {"user_id": user["id"], "role": role})


def _expected_nullable_difference(error):
    if (
        type(error) is not ValueError
        or str(error) != "Unsupported or destructive autogenerated operation"
    ):
        return False
    trace = error.__traceback__
    while trace is not None:
        if trace.tb_frame.f_code is migration_scope.validate_operations.__code__:
            operation = trace.tb_frame.f_locals.get("operation")
            children = (
                operation.ops if type(operation) is ops.ModifyTableOps else [operation]
            )
            if len(children) == 1:
                change = children[0]
                if (
                    type(change) is ops.AlterColumnOp
                    and change.schema == "identity"
                    and change.table_name == "users"
                    and change.column_name == "display_name"
                    and change.existing_nullable is True
                    and change.modify_nullable is False
                ):
                    return True
        trace = trace.tb_next
    return False


def _autogeneration_divergence(connection, settings, target):
    _rebuild(connection, settings, target)
    _seed_synthetic(connection)
    _migrate(connection, settings, target, MigrationOperation.CHECK)
    before = _state(connection)
    foreign = _catalog(connection, ("events", "sales"))
    detected = False

    def restore():
        with connection.begin():
            connection.execute(
                text(
                    "ALTER TABLE identity.users ALTER COLUMN display_name SET NOT NULL"
                )
            )

    def verify():
        _migrate(connection, settings, target, MigrationOperation.CHECK)
        _require(_state(connection) == before)
        _require(_catalog(connection, ("events", "sales")) == foreign)

    primary = None
    try:
        with connection.begin():
            connection.execute(
                text(
                    "ALTER TABLE identity.users ALTER COLUMN display_name DROP NOT NULL"
                )
            )
        try:
            _migrate(connection, settings, target, MigrationOperation.CHECK)
        except ValueError as error:
            detected = _expected_nullable_difference(error)
            if not detected:
                raise
    except BaseException as error:
        primary = error
        raise
    finally:
        # Kept local: this module belongs to the closed B3 image allowlist and
        # must not import the Compose/API harness or expand its dependencies.
        first = None
        for stage, cleanup in (("RESTORE", restore), ("STATE_VERIFY", verify)):
            try:
                cleanup()
            except BaseException as error:
                if first is None:
                    first = error
                try:
                    sys.stderr.write(
                        json.dumps(
                            {
                                "code": "R04_CLEANUP_FAILURE",
                                "stage": stage,
                                "primary_failed": primary is not None,
                            }
                        )
                        + "\n"
                    )
                    sys.stderr.flush()
                except BaseException:
                    pass
        if primary is None and first is not None:
            raise first
    _require(detected)


def _guard(connection, settings, target):
    _migrate(connection, settings, target, MigrationOperation.CURRENT)


def _rebuild(connection, settings, target):
    _guard(connection, settings, target)
    _migrate(connection, settings, target, MigrationOperation.DOWNGRADE)
    _migrate(connection, settings, target, MigrationOperation.UPGRADE)


def _no_cascade(connection):
    with connection.begin():
        _require(
            _rows(
                connection,
                """
SELECT confdeltype,confupdtype FROM pg_catalog.pg_constraint
WHERE conrelid='identity.user_roles'::regclass AND contype='f'
""",
            )
            == (("a", "a"),)
        )


def _run(connection, settings, target, operation):
    if operation is VerificationOperation.CYCLE:
        _guard(connection, settings, target)
        foreign = _catalog(connection, ("events", "sales"))
        _migrate(connection, settings, target, MigrationOperation.UPGRADE)
        _require(_version(connection) == ((REVISION,),))
        before = _state(connection)
        for action in (
            MigrationOperation.CURRENT,
            MigrationOperation.CHECK,
            MigrationOperation.UPGRADE,
        ):
            _migrate(connection, settings, target, action)
        _require(_state(connection) == before)
        _migrate(connection, settings, target, MigrationOperation.DOWNGRADE)
        _require(_tables(connection) == (("alembic_version",),))
        _require(_version(connection) == ())
        empty = _catalog(connection, ("identity",))
        _migrate(connection, settings, target, MigrationOperation.DOWNGRADE)
        _require(_catalog(connection, ("identity",)) == empty)
        with connection.begin():
            _require(
                _scalar(
                    connection,
                    "SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_namespace "
                    "WHERE nspname='identity')",
                )
            )
        _migrate(connection, settings, target, MigrationOperation.UPGRADE)
        _require(_version(connection) == ((REVISION,),))
        _require(_catalog(connection, ("events", "sales")) == foreign)
    elif operation is VerificationOperation.CATALOG:
        _rebuild(connection, settings, target)
        _require(
            _tables(connection) == (("alembic_version",), ("user_roles",), ("users",))
        )
        _require(_version(connection) == ((REVISION,),))
        catalog = _catalog(connection, ("identity",))
        columns = catalog[1]
        users = tuple((row[2], row[3], row[4]) for row in columns if row[1] == "users")
        _require(
            users
            == (
                ("id", "uuid", True),
                ("email", "text", True),
                ("display_name", "character varying(120)", True),
                ("password_hash", "text", True),
                ("created_at", "timestamp with time zone", True),
            )
        )
        roles = tuple(
            (row[2], row[3], row[4]) for row in columns if row[1] == "user_roles"
        )
        _require(roles == (("user_id", "uuid", True), ("role", "text", True)))
        _require(
            {row[2] for row in catalog[2] if row[1] == "users"}
            == {
                "pk_users",
                "uq_users_email",
                "ck_users_display_name_length",
            }
        )
        _require(
            {row[2] for row in catalog[2] if row[1] == "user_roles"}
            == {
                "pk_user_roles",
                "fk_user_roles_user_id_users",
                "ck_user_roles_role_allowed",
            }
        )
        _no_cascade(connection)
    elif operation is VerificationOperation.READ_ONLY_ISOLATION:
        _rebuild(connection, settings, target)
        _seed_synthetic(connection)
        before = _state(connection)
        foreign = _catalog(connection, ("events", "sales"))
        for action in (MigrationOperation.CURRENT, MigrationOperation.CHECK):
            _migrate(connection, settings, target, action)
            _require(_state(connection) == before)
            _require(_catalog(connection, ("events", "sales")) == foreign)
    elif operation is VerificationOperation.AUTOGENERATION_DIVERGENCE:
        _autogeneration_divergence(connection, settings, target)
    else:
        raise VerificationFailure()
    return required_assertions(operation)


def test_upgrade_current_check_and_downgrade_cycle(integration_runtime):
    result = integration_runtime.verify(VerificationOperation.CYCLE)
    assert result.status is CaseStatus.PASSED


def test_catalog_and_version_table(integration_runtime):
    result = integration_runtime.verify(VerificationOperation.CATALOG)
    assert result.status is CaseStatus.PASSED


def test_current_check_and_foreign_isolation(integration_runtime):
    result = integration_runtime.verify(VerificationOperation.READ_ONLY_ISOLATION)
    assert result.status is CaseStatus.PASSED


def test_controlled_autogeneration_difference_is_detected_and_restored(
    integration_runtime,
):
    result = integration_runtime.verify(VerificationOperation.AUTOGENERATION_DIVERGENCE)
    assert result.status is CaseStatus.PASSED
