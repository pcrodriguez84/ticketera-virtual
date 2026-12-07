import logging
import re
import runpy
import socket
import traceback
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
import sqlalchemy as sa
from alembic import context
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from psycopg._conninfo_utils import get_param
from psycopg.pq import TransactionStatus
from pydantic import SecretStr
from sqlalchemy.dialects.postgresql import psycopg as pg_driver
from sqlalchemy.exc import NoResultFound

from app.infrastructure.db import migration_online as online
from app.infrastructure.db.migration_config import (
    MigrationConfigurationError,
    MigrationSettings,
    MigrationTarget,
    reject_libpq_environment,
)

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / "migrations/env.py"


@pytest.fixture(autouse=True)
def forbid_connections(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Coordinator offline test attempted engine construction or network")

    monkeypatch.setattr(sa, "create_engine", forbidden)
    monkeypatch.setattr(sa, "engine_from_config", forbidden)
    monkeypatch.setattr(sa.engine.Engine, "connect", forbidden)
    monkeypatch.setattr(sa.engine.Engine, "raw_connection", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(psycopg.Connection, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)


@pytest.fixture
def target():
    return MigrationTarget(
        host="discardable",
        port=5432,
        database="identity_b3_test_synthetic",
        username="identity_migrator",
        fixture_owner="fixture_owner",
        run_id="synthetic-run",
        marker=SecretStr("synthetic-marker-only"),
    )


@pytest.fixture
def settings():
    return MigrationSettings(
        SecretStr(
            "postgresql+psycopg://identity_migrator:synthetic-password-only"
            "@discardable:5432/identity_b3_test_synthetic"
        )
    )


class FakeResult:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return self

    def one(self):
        if self.row is None:
            raise NoResultFound()
        return self.row


class FakeTransaction:
    def __init__(self, connection):
        self.connection = connection
        self.is_active = True

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        self.connection.events.append("rollback" if kind else "commit")
        self.is_active = False
        self.connection.transaction = None


class FakeConnection:
    def __init__(self, settings, target):
        logger = logging.getLogger("sqlalchemy.engine.Engine")
        self.engine = SimpleNamespace(
            url=settings.validated_url(),
            echo=False,
            hide_parameters=True,
            _should_log_info=lambda: logger.isEnabledFor(logging.INFO),
            _should_log_debug=lambda: logger.isEnabledFor(logging.DEBUG),
        )
        self._echo = False
        self.dialect = pg_driver.dialect()
        self.closed = False
        self.invalidated = False
        self.nested = False
        self.transaction = None
        self.events = []
        self.statements = []
        self.options = {}
        self.connection = SimpleNamespace(
            dbapi_connection=SimpleNamespace(
                autocommit=False,
                info=SimpleNamespace(transaction_status=TransactionStatus.IDLE),
            )
        )
        self.identity = {
            "server_version": 170007,
            "database": target.database,
            "session_user": target.username,
            "username": target.username,
            "schema_owner": target.username,
        }
        self.privileges = {
            **dict.fromkeys(online._REQUIRED_PRIVILEGES, True),
            **dict.fromkeys(online._FORBIDDEN_PRIVILEGES, False),
        }
        self.marker = {
            "run_id": target.run_id,
            "marker_matches": True,
            "schema_owner": target.fixture_owner,
            "table_owner": target.fixture_owner,
        }
        self.fail_query = None

    def in_transaction(self):
        return self.transaction is not None

    def in_nested_transaction(self):
        return self.nested

    def get_transaction(self):
        return self.transaction

    def get_execution_options(self):
        return self.options

    def begin(self):
        assert self.transaction is None
        self.events.append("begin")
        self.transaction = FakeTransaction(self)
        return self.transaction

    def execute(self, statement, parameters=None):
        assert self.in_transaction(), "SQL before external begin"
        self.statements.append(statement)
        self.events.append("query")
        if statement is self.fail_query:
            raise RuntimeError("induced query failure")
        if statement is online._IDENTITY_SQL:
            return FakeResult(self.identity)
        if statement is online._PRIVILEGES_SQL:
            return FakeResult(self.privileges)
        if statement is online._MARKER_SQL:
            assert set(parameters) == {"expected_nonce"}
            return FakeResult(self.marker)
        assert parameters is None
        assert str(statement) == "SET LOCAL search_path TO pg_catalog, identity"
        return FakeResult(None)

    def commit(self):
        pytest.fail("Internal Connection.commit()")

    def rollback(self):
        pytest.fail("Internal Connection.rollback()")

    def connect(self):
        pytest.fail("Implicit connection")

    def get_isolation_level(self):
        pytest.fail("Driver SQL before explicit begin")


@pytest.fixture
def connection(settings, target):
    return FakeConnection(settings, target)


@pytest.fixture
def environment(monkeypatch, connection):
    """Execute the real env.py with Alembic I/O replaced, never with a database."""
    captured = {"configs": [], "options": [], "commands": []}

    def configure(**options):
        assert options["connection"] is connection
        assert connection.transaction.is_active
        captured["options"].append(options)

    def begin_transaction():
        assert connection.transaction.is_active
        return nullcontext()

    def run_migrations():
        assert connection.transaction.is_active
        connection.events.append("alembic")

    def invoke(config, *args):
        captured["configs"].append(config)
        captured["commands"].append(args)
        monkeypatch.setattr(context, "config", config, raising=False)
        runpy.run_path(str(ENV))

    monkeypatch.setattr(context, "is_offline_mode", lambda: False)
    monkeypatch.setattr(context, "configure", configure)
    monkeypatch.setattr(context, "begin_transaction", begin_transaction)
    monkeypatch.setattr(context, "run_migrations", run_migrations)
    for name in ("upgrade", "downgrade", "current", "check"):
        monkeypatch.setattr(online.command, name, invoke)
    return captured


@pytest.mark.parametrize(
    "operation,args,inspection",
    [
        (online.MigrationOperation.UPGRADE, ("head",), False),
        (online.MigrationOperation.DOWNGRADE, ("base",), False),
        (online.MigrationOperation.CURRENT, (), True),
        (online.MigrationOperation.CHECK, (), True),
    ],
)
def test_coordinator_runs_real_environment_with_same_connection(
    connection,
    settings,
    target,
    environment,
    operation,
    args,
    inspection,
):
    online.run_migration(connection, settings, target, operation)
    assert connection.events == ["begin"] + ["query"] * 7 + ["alembic", "commit"]
    assert connection.transaction is None
    assert online._active.get() is None
    assert environment["commands"] == [args]
    config = environment["configs"][0]
    assert Path(config.config_file_name) == ROOT / "alembic.ini"
    assert config.attributes == {}
    assert config.get_main_option("sqlalchemy.url") is None
    options = environment["options"][0]
    assert options["dont_mutate"] is inspection
    assert options["transactional_ddl"] is True
    assert options["transaction_per_migration"] is False
    assert options["version_table_schema"] == "identity"
    assert options["version_table"] == "alembic_version"
    assert options["include_schemas"] is True
    assert options["include_name"] is not None
    assert options["include_object"] is not None
    assert options["process_revision_directives"] is not None
    assert connection.statements == [
        online._IDENTITY_SQL,
        online._PRIVILEGES_SQL,
        online._MARKER_SQL,
        connection.statements[3],
        online._IDENTITY_SQL,
        online._PRIVILEGES_SQL,
        online._MARKER_SQL,
    ]
    assert "CREATE SCHEMA" not in "\n".join(map(str, connection.statements))
    with pytest.raises(online.OnlineMigrationError, match="disabled"):
        online.authorize_environment(config)


def test_real_alembic_recognizes_external_transaction(connection):
    with connection.begin() as transaction:
        migration = MigrationContext.configure(
            connection=connection,
            opts={
                "transactional_ddl": True,
                "transaction_per_migration": False,
            },
        )
        with migration.begin_transaction():
            assert connection.get_transaction() is transaction
            assert transaction.is_active
        assert transaction.is_active
        assert connection.events == ["begin"]
    assert connection.events == ["begin", "commit"]


@pytest.mark.parametrize(
    "attributes",
    [
        {},
        {"connection": object()},
        {"authorized": True},
        {"authorization": "fixed-token"},
        {"identity_migration_authorization": {}},
    ],
)
def test_external_config_does_not_authorize(attributes):
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes.update(attributes)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://shared/forbidden")
    with pytest.raises(online.OnlineMigrationError, match="disabled"):
        online.authorize_environment(config)


@pytest.mark.parametrize(
    "operation", [None, True, "upgrade", "stamp", "revision", object()]
)
def test_rejects_operations_before_any_sql(connection, settings, target, operation):
    with pytest.raises(online.OnlineMigrationError, match="operation"):
        online.run_migration(connection, settings, target, operation)
    assert connection.events == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("server_version", 160009),
        ("server_version", 180000),
        ("server_version", "170007"),
        ("server_version", None),
        ("database", "shared"),
        ("session_user", "admin"),
        ("username", "admin"),
        ("schema_owner", None),
        ("schema_owner", "other_owner"),
    ],
)
def test_identity_rejected_before_alembic(
    connection,
    settings,
    target,
    environment,
    key,
    value,
):
    connection.identity[key] = value
    with pytest.raises(online.OnlineMigrationError, match="identity or schema"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events == ["begin", "query", "rollback"]
    assert environment["commands"] == []
    assert online._active.get() is None


@pytest.mark.parametrize(
    "key", online._REQUIRED_PRIVILEGES + online._FORBIDDEN_PRIVILEGES
)
@pytest.mark.parametrize("missing", [False, True])
def test_incomplete_or_excessive_privileges_rejected(
    connection,
    settings,
    target,
    environment,
    key,
    missing,
):
    if missing:
        del connection.privileges[key]
    else:
        connection.privileges[key] = not connection.privileges[key]
    with pytest.raises(online.OnlineMigrationError, match="privileges"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert environment["commands"] == []
    assert connection.events[-1] == "rollback"


@pytest.mark.parametrize(
    "key,value",
    [
        ("run_id", "other-run"),
        ("marker_matches", False),
        ("marker_matches", None),
        ("marker_matches", 1),
        ("schema_owner", "identity_migrator"),
        ("table_owner", "identity_migrator"),
    ],
)
def test_marker_rejected(connection, settings, target, environment, key, value):
    connection.marker[key] = value
    with pytest.raises(online.OnlineMigrationError, match="marker") as error:
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert target.marker.get_secret_value() not in str(error.value)
    assert environment["commands"] == []
    assert connection.events[-1] == "rollback"


@pytest.mark.parametrize(
    "key,value",
    [
        ("host", "shared"),
        ("port", 5433),
        ("database", "shared"),
        ("username", "administrator"),
    ],
)
def test_expected_endpoint_mismatch_before_sql(
    connection, settings, target, key, value
):
    with pytest.raises(MigrationConfigurationError, match="destination"):
        online.run_migration(
            connection,
            settings,
            replace(target, **{key: value}),
            online.MigrationOperation.UPGRADE,
        )
    assert connection.events == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("host", "shared"),
        ("port", 5433),
        ("database", "shared"),
        ("username", "admin"),
        ("port", 0),
        ("port", None),
        ("drivername", "postgresql+psycopg2"),
    ],
)
def test_actual_engine_endpoint_mismatch_before_sql(
    connection, settings, target, key, value
):
    connection.engine.url = connection.engine.url._replace(**{key: value})
    with pytest.raises(MigrationConfigurationError, match="destination"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("host", ""),
        ("port", True),
        ("port", 0),
        ("port", 65536),
        ("database", ""),
        ("username", ""),
        ("run_id", ""),
        ("fixture_owner", "identity_migrator"),
        ("marker", SecretStr("")),
    ],
)
def test_incomplete_target_rejected(target, key, value):
    with pytest.raises(MigrationConfigurationError):
        replace(target, **{key: value})


@pytest.mark.parametrize(
    "state",
    [
        "closed",
        "invalidated",
        "transaction",
        "nested",
        "autocommit_option",
        "autocommit_driver",
        "driver_transaction",
        "dialect",
        "driver",
    ],
)
def test_nonidle_or_nontransactional_connection_rejected(
    connection,
    settings,
    target,
    state,
):
    if state in ("closed", "invalidated", "nested"):
        setattr(connection, state, True)
    elif state == "transaction":
        connection.transaction = FakeTransaction(connection)
    elif state == "autocommit_option":
        connection.options["isolation_level"] = "AUTOCOMMIT"
    elif state == "autocommit_driver":
        connection.connection.dbapi_connection.autocommit = True
    elif state == "driver_transaction":
        connection.connection.dbapi_connection.info.transaction_status = (
            TransactionStatus.INTRANS
        )
    elif state == "dialect":
        connection.dialect = SimpleNamespace(name="sqlite", driver="pysqlite")
    else:
        connection.dialect = SimpleNamespace(name="postgresql", driver="psycopg2")
    with pytest.raises(online.OnlineMigrationError, match="connection required"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events == []


@pytest.mark.parametrize("query", [online._IDENTITY_SQL, online._PRIVILEGES_SQL])
def test_query_errors_propagate_and_rollback(
    connection, settings, target, environment, query
):
    connection.fail_query = query
    with pytest.raises(RuntimeError, match="induced query failure"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events[-1] == "rollback"
    assert environment["commands"] == []
    assert online._active.get() is None


def test_missing_marker_propagates_and_rolls_back(
    connection, settings, target, environment
):
    connection.marker = None
    with pytest.raises(online.OnlineMigrationError, match="fixture verification"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events[-1] == "rollback"
    assert environment["commands"] == []


def test_migration_error_propagates_and_capability_expires(
    monkeypatch,
    connection,
    settings,
    target,
    environment,
):
    error = RuntimeError("induced migration failure")

    def fail():
        raise error

    monkeypatch.setattr(context, "run_migrations", fail)
    with pytest.raises(RuntimeError) as caught:
        online.run_migration(
            connection, settings, target, online.MigrationOperation.DOWNGRADE
        )
    assert caught.value is error
    assert connection.events[-1] == "rollback"
    assert "commit" not in connection.events
    assert online._active.get() is None


@pytest.mark.parametrize(
    "tampering",
    [
        "attributes",
        "config",
        "transaction",
        "inactive",
        "operation",
        "reentry",
        "nested",
    ],
)
def test_inconsistent_context_rejected(
    monkeypatch,
    connection,
    settings,
    target,
    tampering,
):
    def invoke(config, revision):
        authorization = online._active.get()
        if tampering == "attributes":
            config.attributes["connection"] = connection
        elif tampering == "config":
            config = Config(str(ROOT / "alembic.ini"))
        elif tampering == "transaction":
            connection.transaction = FakeTransaction(connection)
        elif tampering == "inactive":
            connection.transaction.is_active = False
        elif tampering == "operation":
            online._active.set(replace(authorization, operation="stamp"))
        elif tampering == "nested":
            online.run_migration(
                connection, settings, target, online.MigrationOperation.CURRENT
            )
        else:
            online.authorize_environment(config)
        online.authorize_environment(config)

    monkeypatch.setattr(online.command, "upgrade", invoke)
    with pytest.raises(online.OnlineMigrationError):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events[-1] == "rollback"
    assert online._active.get() is None


def test_identity_rechecked_in_environment(monkeypatch, connection, settings, target):
    def invoke(config, revision):
        connection.identity["schema_owner"] = "changed-owner"
        online.authorize_environment(config)

    monkeypatch.setattr(online.command, "upgrade", invoke)
    with pytest.raises(online.OnlineMigrationError, match="identity or schema"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events[-1] == "rollback"


@pytest.mark.parametrize("fault", ["environment_skipped", "transaction_ended"])
def test_incomplete_dispatch_does_not_commit(
    monkeypatch, connection, settings, target, fault
):
    def invoke(config, revision):
        if fault == "transaction_ended":
            online.authorize_environment(config)
            connection.transaction.is_active = False

    monkeypatch.setattr(online.command, "upgrade", invoke)
    with pytest.raises(online.OnlineMigrationError):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events[-1] == "rollback"


def test_marker_and_dsn_not_in_representations(settings, target):
    assert "synthetic-password-only" not in repr(settings)
    assert target.marker.get_secret_value() not in repr(target)


@pytest.mark.parametrize("incomplete", [None, {}, True, SimpleNamespace()])
def test_incomplete_capability_rejected(incomplete):
    token = online._active.set(incomplete)
    try:
        with pytest.raises(online.OnlineMigrationError, match="disabled"):
            online.authorize_environment(Config())
    finally:
        online._active.reset(token)


@pytest.mark.parametrize("value", [None, {}, True])
def test_incomplete_expected_target_rejected_before_sql(connection, settings, value):
    with pytest.raises(MigrationConfigurationError):
        online.run_migration(
            connection, settings, value, online.MigrationOperation.UPGRADE
        )
    assert connection.events == []


@pytest.mark.parametrize("key,value", [("superuser", 0), ("canlogin", 1)])
def test_privilege_results_must_be_boolean(
    connection, settings, target, environment, key, value
):
    connection.privileges[key] = value
    with pytest.raises(online.OnlineMigrationError, match="privileges"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert environment["commands"] == []
    assert connection.events[-1] == "rollback"


@pytest.mark.parametrize(
    "alias,function,privileges,native_privileges",
    [
        (
            "foreign_table_write",
            "has_table_privilege",
            "INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN",
            "INSERT,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN",
        ),
        (
            "foreign_column_write",
            "has_any_column_privilege",
            "INSERT,UPDATE,REFERENCES",
            "INSERT,REFERENCES",
        ),
    ],
)
def test_declared_postgres17_acl_queries_cover_foreign_relations(
    alias, function, privileges, native_privileges
):
    # Static contract, not an emulation of PostgreSQL ACL semantics. PG17 accepts
    # these lists with ANY semantics and implicit current_user, including PUBLIC.
    sql = str(online._PRIVILEGES_SQL)
    block = re.search(r"EXISTS \((.*?)\)\s+AS " + alias, sql, re.S).group(1)
    block = block[block.rfind("EXISTS (") :]
    normalized = " ".join(block.split())
    assert "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace" in normalized
    assert "n.nspname <> 'identity'" in normalized
    assert "c.relkind IN ('r','p','v','m','f')" in normalized
    assert f"pg_catalog.{function}( c.oid, '{privileges}')" in normalized
    assert (
        "AND CASE WHEN n.nspname = 'pg_catalog' "
        "AND c.relname = 'pg_settings' AND c.relkind = 'v' "
        "AND c.oid = 'pg_catalog.pg_settings'::pg_catalog.regclass "
        f"THEN pg_catalog.{function}( c.oid, '{native_privileges}') "
        f"ELSE pg_catalog.{function}( c.oid, '{privileges}') END"
    ) in normalized
    # Other catalogs, views and user schemas still take the full privilege list.
    assert "n.nspname NOT IN" not in normalized
    assert normalized.count("CASE") == 1
    assert alias in online._FORBIDDEN_PRIVILEGES


@pytest.mark.parametrize("flag", ["foreign_table_write", "foreign_column_write"])
@pytest.mark.parametrize("value", [True, None, 0, "false", "missing"])
def test_foreign_write_diagnostic_preserves_fail_closed(
    connection, settings, target, environment, flag, value
):
    if value == "missing":
        del connection.privileges[flag]
    else:
        connection.privileges[flag] = value
    with pytest.raises(online.OnlineMigrationError) as error:
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert error.value.safe_diagnostic() == {
        "code": "PRIVILEGE_POLICY_REJECTED",
        "failed_checks": [flag],
    }
    assert environment["commands"] == []
    assert connection.events[-1] == "rollback"
    assert online._active.get() is None


def test_migration_diagnostic_never_reflects_unknown_message_or_check():
    secret = "synthetic-dsn-password-token"
    error = online.OnlineMigrationError(
        secret, failed_checks=(secret, None, "foreign_table_write")
    )
    diagnostic = error.safe_diagnostic()
    assert diagnostic == {
        "code": "MIGRATION_REJECTED",
        "failed_checks": ["foreign_table_write"],
    }
    assert secret not in repr(diagnostic)


@pytest.mark.parametrize(
    "message,code",
    [
        ("Active coordinator transaction required", "TRANSACTION_REQUIRED"),
        ("Private migration logging required", "PRIVATE_LOGGING_REQUIRED"),
        ("Migration fixture verification failed", "MARKER_READ_FAILED"),
        ("Migration identity or schema mismatch", "IDENTITY_MISMATCH"),
        ("Migration role privileges rejected", "PRIVILEGE_POLICY_REJECTED"),
        ("Migration fixture marker rejected", "MARKER_MISMATCH"),
        ("Online migrations disabled without coordinator", "AUTHORIZATION_REQUIRED"),
        ("Migration operation rejected", "OPERATION_REJECTED"),
        ("Idle transactional PostgreSQL connection required", "CONNECTION_NOT_IDLE"),
        ("Idle transactional driver connection required", "DRIVER_NOT_IDLE"),
        ("Authorized Alembic environment not entered", "ENVIRONMENT_NOT_ENTERED"),
    ],
)
def test_known_migration_rejections_have_fixed_safe_codes(message, code):
    # Independent literal matrix plus exact cardinality detects changed, removed
    # or added entries, including replacement of a message at unchanged length.
    assert len(online._REJECTION_CODES) == 11
    assert online.OnlineMigrationError(message).safe_diagnostic() == {
        "code": code,
        "failed_checks": [],
    }


def test_toast_table_exception_requires_catalog_link_owner_and_internal_dependency():
    sql = " ".join(online._IDENTITY_TOAST_AUXILIARIES_SQL.split())
    for clause in (
        "t.oid = p.reltoastrelid",
        "pn.nspname = 'identity' AND p.relkind = 'r'",
        "owner_role.oid = p.relowner",
        "owner_role.rolname = current_user",
        "tn.nspname = 'pg_toast' AND t.relkind = 't'",
        "t.relowner = p.relowner",
        "d.classid = 'pg_catalog.pg_class'::pg_catalog.regclass",
        "d.refclassid = 'pg_catalog.pg_class'::pg_catalog.regclass",
        "d.objid = t.oid AND d.objsubid = 0",
        "d.refobjid = p.oid AND d.refobjsubid = 0 AND d.deptype = 'i'",
    ):
        assert clause in sql


def test_toast_index_exception_requires_real_index_and_both_auto_dependencies():
    sql = " ".join(online._IDENTITY_TOAST_AUXILIARIES_SQL.split())
    for clause in (
        "x.indrelid = own_toast.toast_oid",
        "i.oid = x.indexrelid",
        "ixn.nspname = 'pg_toast' AND i.relkind = 'i'",
        "i.relowner = own_toast.owner_oid",
        "x.indisunique AND x.indisprimary AND x.indisvalid",
        "x.indisready AND x.indislive",
        "x.indnatts = 2 AND x.indnkeyatts = 2 AND x.indkey::text = '1 2'",
        "x.indexprs IS NULL AND x.indpred IS NULL",
        "FROM (VALUES (1), (2)) AS expected(attnum) WHERE NOT EXISTS",
        "d.objid = i.oid AND d.objsubid = 0",
        "d.refobjid = own_toast.toast_oid",
        "d.refobjsubid = expected.attnum AND d.deptype = 'a'",
    ):
        assert clause in sql


def test_foreign_ownership_rejects_every_object_not_in_verified_toast_set():
    sql = str(online._PRIVILEGES_SQL)
    block = sql.split("AS foreign_schema_control,", 1)[1].split(
        "AS foreign_relation_owner,", 1
    )[0]
    assert "n.nspname <> 'identity' AND c.relowner = r.oid" in block
    assert online._IDENTITY_TOAST_AUXILIARIES_SQL in block
    assert "AND NOT EXISTS (" in block
    assert "WHERE legitimate.oid = c.oid" in block
    assert "LIKE" not in block
    assert "NOT IN" not in block
    assert "foreign_relation_owner" in online._FORBIDDEN_PRIVILEGES


@pytest.mark.parametrize("operation", list(online.MigrationOperation))
@pytest.mark.parametrize("signal", [True, None, 0, "missing"])
def test_foreign_ownership_signal_blocks_every_alembic_operation(
    connection, settings, target, environment, operation, signal
):
    if signal == "missing":
        del connection.privileges["foreign_relation_owner"]
    else:
        connection.privileges["foreign_relation_owner"] = signal
    with pytest.raises(online.OnlineMigrationError) as error:
        online.run_migration(connection, settings, target, operation)
    assert error.value.safe_diagnostic() == {
        "code": "PRIVILEGE_POLICY_REJECTED",
        "failed_checks": ["foreign_relation_owner"],
    }
    assert environment["commands"] == []
    assert connection.events[-1] == "rollback"
    assert online._active.get() is None


def test_sequence_acl_query_guards_function_against_non_sequence_oids():
    # Structural regression only: doubles do not evaluate PostgreSQL catalogs or
    # reproduce its optimizer. AND does not guarantee left-to-right evaluation.
    sql = " ".join(str(online._PRIVILEGES_SQL).split())
    block = re.search(r"EXISTS \(([^;]*?)\) AS foreign_sequence_write", sql).group(1)
    block = block[block.rfind("EXISTS (") :]
    assert "FROM pg_catalog.pg_class c" in block
    assert "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace" in block
    assert "WHERE n.nspname <> 'identity'" in block
    assert (
        "AND CASE WHEN c.relkind = 'S' "
        "THEN pg_catalog.has_sequence_privilege(c.oid, 'USAGE,UPDATE') "
        "ELSE false END"
    ) in block
    assert sql.count("has_sequence_privilege(") == 1
    assert "foreign_sequence_write" in online._FORBIDDEN_PRIVILEGES


@pytest.mark.parametrize("operation", list(online.MigrationOperation))
@pytest.mark.parametrize("signal", [True, None])
def test_foreign_sequence_acl_signal_fails_closed_before_alembic(
    connection, settings, target, environment, operation, signal
):
    # A supplied ACL result exercises coordinator control flow, not real grants.
    connection.privileges["foreign_sequence_write"] = signal
    with pytest.raises(online.OnlineMigrationError, match="privileges"):
        online.run_migration(connection, settings, target, operation)
    assert environment["commands"] == []
    assert connection.statements == [online._IDENTITY_SQL, online._PRIVILEGES_SQL]
    assert connection.events[-1] == "rollback"
    assert online._active.get() is None


@pytest.mark.parametrize(
    "declared_grant,flag",
    [
        ("INSERT(column)", "foreign_column_write"),
        ("UPDATE(column)", "foreign_column_write"),
        ("REFERENCES(column)", "foreign_column_write"),
        ("MAINTAIN", "foreign_table_write"),
    ],
)
def test_excessive_acl_signals_abort_before_alembic(
    connection, settings, target, environment, declared_grant, flag
):
    connection.privileges[flag] = True
    with pytest.raises(online.OnlineMigrationError, match="privileges"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert environment["commands"] == [], declared_grant
    assert connection.events[-1] == "rollback"


@pytest.mark.parametrize("port", [None, 0, 65536])
def test_migration_url_requires_explicit_valid_port(settings, port):
    url = settings.validated_url()
    url = url._replace(port=None) if port is None else url.set(port=port)
    invalid = MigrationSettings(SecretStr(url.render_as_string(hide_password=False)))
    with pytest.raises(MigrationConfigurationError, match="Invalid migration"):
        invalid.validated_url()


@pytest.mark.parametrize("host", ["one,two", "/tmp", "host name"])
def test_migration_target_rejects_multiple_or_socket_hosts(target, settings, host):
    with pytest.raises(MigrationConfigurationError):
        replace(target, host=host)
    url = settings.validated_url().set(host=host)
    with pytest.raises(MigrationConfigurationError):
        MigrationSettings(
            SecretStr(url.render_as_string(hide_password=False))
        ).validated_url()


@pytest.mark.parametrize(
    "key",
    [
        "PGHOSTADDR",
        "PGHOST",
        "PGPORT",
        "PGSERVICE",
        "PGSERVICEFILE",
        "PGSYSCONFDIR",
        "PGPASSFILE",
        "PGPASSWORD",
        "PGDATABASE",
        "PGUSER",
        "PGOPTIONS",
        "PGSSLMODE",
        "PGSSLKEY",
        "PGLOADBALANCEHOSTS",
        "PGTARGETSESSIONATTRS",
        "pgport",
    ],
)
@pytest.mark.parametrize("value", ["", "synthetic-sensitive-value"])
def test_libpq_environment_rejected_without_connecting(
    monkeypatch, connection, settings, target, key, value
):
    monkeypatch.setenv(key, value)
    with pytest.raises(MigrationConfigurationError, match="libpq") as caught:
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert "synthetic-sensitive-value" not in str(caught.value)
    assert connection.events == []


def test_explicit_driver_parameters_and_libpq_override_boundary(
    monkeypatch, settings, target
):
    settings.validate_target(target)
    args, params = pg_driver.dialect().create_connect_args(settings.validated_url())
    assert args == []
    assert params["host"] == target.host
    assert params["port"] == target.port
    assert params["dbname"] == target.database
    assert params["user"] == target.username
    assert set(params) == {"host", "port", "dbname", "user", "password"}
    monkeypatch.setenv("PGPORT", "6543")
    assert get_param(params, "port") == "5432"
    monkeypatch.setenv("PGHOSTADDR", "127.0.0.123")
    # Host alone cannot suppress hostaddr. B1b MUST guard before driver calls.
    assert get_param(params, "hostaddr") == "127.0.0.123"
    with pytest.raises(MigrationConfigurationError, match="libpq"):
        reject_libpq_environment()


def test_parameter_overrides_and_auth_fallback_are_not_allowed(settings, target):
    url = settings.validated_url()
    for query in ({"hostaddr": "127.0.0.123"}, {"service": "shared"}):
        invalid = MigrationSettings(
            SecretStr(url.set(query=query).render_as_string(hide_password=False))
        )
        with pytest.raises(MigrationConfigurationError):
            invalid.validate_target(target)
    invalid = MigrationSettings(
        SecretStr(url._replace(password=None).render_as_string(hide_password=False))
    )
    with pytest.raises(MigrationConfigurationError):
        invalid.validated_url()


@pytest.mark.parametrize(
    "fault",
    [
        "echo",
        "debug_echo",
        "cached_echo",
        "parameters",
        "info_logger",
        "debug_logger",
    ],
)
def test_unsafe_logging_rejected_before_sql(
    monkeypatch, caplog, connection, settings, target, fault
):
    if fault == "echo":
        connection.engine.echo = True
    elif fault == "debug_echo":
        connection.engine.echo = "debug"
    elif fault == "cached_echo":
        connection._echo = True
    elif fault == "parameters":
        connection.engine.hide_parameters = False
    else:
        caplog.set_level(
            logging.INFO if fault == "info_logger" else logging.DEBUG,
            logger="sqlalchemy.engine.Engine",
        )
    with pytest.raises(online.OnlineMigrationError, match="logging"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events == []
    assert target.marker.get_secret_value() not in caplog.text


def test_logging_rechecked_in_environment(monkeypatch, connection, settings, target):
    def invoke(config, revision):
        connection.engine.echo = "debug"
        online.authorize_environment(config)

    monkeypatch.setattr(online.command, "upgrade", invoke)
    with pytest.raises(online.OnlineMigrationError, match="logging"):
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    assert connection.events[-1] == "rollback"


def test_marker_comparison_is_bound_and_returns_no_nonce(target):
    sql = str(online._MARKER_SQL)
    assert '(m.nonce COLLATE pg_catalog."C" = :expected_nonce) AS marker_matches' in sql
    assert "SELECT m.run_id, m.nonce" not in sql
    assert target.marker.get_secret_value() not in sql
    compiled = online._MARKER_SQL.compile(dialect=pg_driver.dialect())
    assert compiled.params == {"expected_nonce": None}


def test_marker_driver_error_discards_secret_and_exception_chain(
    monkeypatch, caplog, connection, settings, target
):
    original_execute = connection.execute
    secret = target.marker.get_secret_value()

    def execute(statement, parameters=None):
        if statement is online._MARKER_SQL:
            assert parameters == {"expected_nonce": secret}
            raise sa.exc.StatementError(
                "driver detail " + secret,
                str(statement),
                parameters,
                RuntimeError(secret),
            )
        return original_execute(statement, parameters)

    monkeypatch.setattr(connection, "execute", execute)
    with pytest.raises(
        online.OnlineMigrationError, match="fixture verification"
    ) as caught:
        online.run_migration(
            connection, settings, target, online.MigrationOperation.UPGRADE
        )
    error = caught.value
    assert error.__context__ is error.__cause__ is None
    assert not hasattr(error, "params") and not hasattr(error, "orig")
    assert secret not in "".join(traceback.format_exception(error))
    assert secret not in caplog.text
    assert connection.events[-1] == "rollback"
    assert online._active.get() is None


def test_coordinator_import_does_not_load_settings(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Coordinator import read environment")

    monkeypatch.setattr(online.MigrationSettings, "from_environment", forbidden)
    namespace = runpy.run_path(str(ROOT / "app/infrastructure/db/migration_online.py"))
    assert namespace["_active"].get() is None
