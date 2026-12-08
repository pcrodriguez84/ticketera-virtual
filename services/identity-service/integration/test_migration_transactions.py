"""Known fault points scoped to tests, never caller-supplied callbacks."""

import hashlib
import json
from unittest.mock import patch

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

from app.infrastructure.db.migration_online import MigrationOperation
from integration.contracts import (
    CaseStatus,
    RollbackSnapshot,
    VerificationOperation,
    required_assertions,
)
from integration.test_migrations_postgres import (
    VerificationFailure,
    _catalog,
    _data_fingerprints,
    _guard,
    _migrate,
    _rebuild,
    _require,
    _seed_synthetic,
    _tables,
    _version,
)


class _InducedFailure(RuntimeError):
    pass


def _must_rollback(connection, settings, target, operation):
    failed = False
    try:
        _migrate(connection, settings, target, operation)
    except _InducedFailure:
        failed = True
    _require(failed and not connection.in_transaction())


def _after_table(method, table):
    def induced(self, name, *args, **kwargs):
        result = method(self, name, *args, **kwargs)
        if name == table:
            raise _InducedFailure()
        return result

    return induced


def _after_version(method):
    def induced(self, **kwargs):
        method(self, **kwargs)
        raise _InducedFailure()

    return induced


def _empty_upgrade_state(connection):
    _require(_tables(connection) == () and _version(connection) is None)


def _digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def _rollback_snapshot(connection):
    catalog = _catalog(connection, ("identity",))
    version = _version(connection)
    tables = _tables(connection)
    if tables == ():
        _require(version is None)
        users = roles = None
    else:
        _require(tables == (("alembic_version",), ("user_roles",), ("users",)))
        users, roles = _data_fingerprints(connection)
    return RollbackSnapshot(
        tables_sha256=_digest(tables),
        relations_sha256=_digest(catalog[0]),
        columns_sha256=_digest(catalog[1]),
        constraints_sha256=_digest(catalog[2]),
        namespaces_sha256=_digest(catalog[3]),
        version_sha256=_digest(version),
        users_sha256=_digest(users),
        roles_sha256=_digest(roles),
        foreign_sha256=_digest(_catalog(connection, ("events", "sales"))),
        users_count=None if users is None else users[0][0],
        roles_count=None if roles is None else roles[0][0],
    )


def _run(connection, settings, target, operation):
    from integration.connections import (
        _stage_rollback_snapshot,
        _verify_rollback_snapshot,
    )

    if operation is VerificationOperation.UPGRADE_ROLLBACK:
        _guard(connection, settings, target)
        # Requires a fresh baseline fixture; do not manually drop Alembic state.
        _empty_upgrade_state(connection)
        before = _rollback_snapshot(connection)
        with patch.object(
            Operations, "create_table", _after_table(Operations.create_table, "users")
        ):
            _must_rollback(connection, settings, target, MigrationOperation.UPGRADE)
        _empty_upgrade_state(connection)
        _require(_rollback_snapshot(connection) == before)
        with patch.object(
            MigrationContext,
            "run_migrations",
            _after_version(MigrationContext.run_migrations),
        ):
            _must_rollback(connection, settings, target, MigrationOperation.UPGRADE)
        _empty_upgrade_state(connection)
        _require(_rollback_snapshot(connection) == before)
        _stage_rollback_snapshot(before)
    elif operation is VerificationOperation.DOWNGRADE_ROLLBACK:
        _rebuild(connection, settings, target)
        _seed_synthetic(connection)
        before = _rollback_snapshot(connection)
        with patch.object(
            Operations, "drop_table", _after_table(Operations.drop_table, "user_roles")
        ):
            _must_rollback(connection, settings, target, MigrationOperation.DOWNGRADE)
        _require(_rollback_snapshot(connection) == before)
        with patch.object(
            MigrationContext,
            "run_migrations",
            _after_version(MigrationContext.run_migrations),
        ):
            _must_rollback(connection, settings, target, MigrationOperation.DOWNGRADE)
        _require(_rollback_snapshot(connection) == before)
        _stage_rollback_snapshot(before)
    elif operation is VerificationOperation.UPGRADE_ROLLBACK_AUDIT:
        _guard(connection, settings, target)
        _empty_upgrade_state(connection)
        _verify_rollback_snapshot(_rollback_snapshot(connection))
    elif operation is VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT:
        _guard(connection, settings, target)
        _verify_rollback_snapshot(_rollback_snapshot(connection))
    else:
        raise VerificationFailure()
    return required_assertions(operation)


def test_upgrade_atomicity_and_new_connection_audit(integration_runtime):
    for operation in (
        VerificationOperation.UPGRADE_ROLLBACK,
        VerificationOperation.UPGRADE_ROLLBACK_AUDIT,
    ):
        assert integration_runtime.verify(operation).status is CaseStatus.PASSED


def test_downgrade_atomicity_and_new_connection_audit(integration_runtime):
    for operation in (
        VerificationOperation.DOWNGRADE_ROLLBACK,
        VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,
    ):
        assert integration_runtime.verify(operation).status is CaseStatus.PASSED
