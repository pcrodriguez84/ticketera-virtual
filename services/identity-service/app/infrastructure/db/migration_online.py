"""Restricted Alembic coordination; no Engine creation or connection factory.

B3-B1a only tests this module with doubles. A future approved provisioner must
verify Docker provenance BEFORE opening the connection supplied here. In-process
capabilities prevent accidental CLI activation, not hostile Python execution.
"""

from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from alembic import command
from alembic.config import Config
from psycopg.pq import TransactionStatus
from sqlalchemy import text
from sqlalchemy.engine import Connection, RootTransaction

from app.infrastructure.db.migration_config import (
    MigrationSettings,
    MigrationTarget,
    validate_target_url,
)


class OnlineMigrationError(RuntimeError):
    # Public diagnostics use only fixed labels, never DB results or exception text.
    _labels = {
        "Active coordinator transaction required": "transaction",
        "Private migration logging required": "private_logging",
        "Migration fixture verification failed": "marker_read",
        "Migration identity or schema mismatch": "destination_identity",
        "Migration fixture marker rejected": "fixture_marker",
        "Online migrations disabled without coordinator": "authorization",
        "Migration operation rejected": "operation",
        "Idle transactional PostgreSQL connection required": "connection_state",
        "Idle transactional driver connection required": "driver_state",
        "Authorized Alembic environment not entered": "alembic_entry",
    }

    def __init__(self, message, *, privilege=None):
        super().__init__(message)
        if privilege in _REQUIRED_PRIVILEGES + _FORBIDDEN_PRIVILEGES:
            self.guard = "acl_" + privilege
        else:
            self.guard = self._labels.get(message, "unknown")


class MigrationOperation(Enum):
    UPGRADE = "upgrade"
    DOWNGRADE = "downgrade"
    CURRENT = "current"
    CHECK = "check"


_IDENTITY_SQL = text("""
SELECT pg_catalog.current_setting('server_version_num')::integer AS server_version,
       pg_catalog.current_database() AS database, session_user AS session_user,
       current_user AS username,
       (SELECT pg_catalog.pg_get_userbyid(n.nspowner)
        FROM pg_catalog.pg_namespace n WHERE n.nspname = 'identity') AS schema_owner
""")

_PRIVILEGES_SQL = text("""
SELECT r.rolsuper AS superuser, r.rolcreatedb AS createdb,
       r.rolcreaterole AS createrole, r.rolreplication AS replication,
       r.rolbypassrls AS bypassrls, r.rolcanlogin AS canlogin,
       pg_catalog.has_database_privilege(
           pg_catalog.current_database(), 'CONNECT') AS connect,
       pg_catalog.has_database_privilege(
           pg_catalog.current_database(), 'CREATE') AS db_create,
       pg_catalog.has_database_privilege(
           pg_catalog.current_database(), 'TEMP') AS db_temp,
       pg_catalog.has_schema_privilege('identity', 'USAGE') AS identity_usage,
       pg_catalog.has_schema_privilege('identity', 'CREATE') AS identity_create,
       EXISTS (SELECT 1 FROM pg_catalog.pg_roles other
               WHERE other.oid <> r.oid
               AND pg_catalog.pg_has_role(r.oid, other.oid, 'MEMBER')) AS memberships,
       EXISTS (SELECT 1 FROM pg_catalog.pg_database d
               WHERE d.datdba = r.oid) AS owns_database,
       EXISTS (SELECT 1 FROM pg_catalog.pg_namespace n
               WHERE n.nspname <> 'identity'
               AND (n.nspowner = r.oid OR
                    pg_catalog.has_schema_privilege(n.oid, 'CREATE')))
           AS foreign_schema_control,
       EXISTS (SELECT 1 FROM pg_catalog.pg_class c
               JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname <> 'identity' AND c.relowner = r.oid
               -- A table's TOAST storage lives in pg_toast, even when the
               -- parent belongs to identity. Attribute it by OID, never name.
               AND NOT (n.nspname = 'pg_toast' AND EXISTS (
                   SELECT 1 FROM pg_catalog.pg_class parent
                   JOIN pg_catalog.pg_namespace ns ON ns.oid = parent.relnamespace
                   WHERE ns.nspname = 'identity' AND parent.relowner = r.oid
                   AND parent.relkind = 'r' AND parent.reltoastrelid <> 0
                   AND ((c.relkind = 't' AND c.oid = parent.reltoastrelid)
                        OR (c.relkind = 'i' AND EXISTS (
                            SELECT 1 FROM pg_catalog.pg_index idx
                            WHERE idx.indexrelid = c.oid
                            AND idx.indrelid = parent.reltoastrelid))))))
           AS foreign_relation_owner,
       EXISTS (SELECT 1 FROM pg_catalog.pg_class c
               JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname <> 'identity' AND c.relkind IN ('r','p','v','m','f')
               AND pg_catalog.has_table_privilege(
                    c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN'))
            AS foreign_table_write,
        EXISTS (SELECT 1 FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname <> 'identity' AND c.relkind IN ('r','p','v','m','f')
                AND pg_catalog.has_any_column_privilege(
                    c.oid, 'INSERT,UPDATE,REFERENCES'))
            AS foreign_column_write,
       EXISTS (SELECT 1 FROM pg_catalog.pg_class c
               JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname <> 'identity'
               -- AND predicates may be reordered; the ACL function rejects index OIDs.
               AND CASE WHEN c.relkind = 'S' THEN
                   pg_catalog.has_sequence_privilege(c.oid, 'USAGE,UPDATE')
                   ELSE false END)
           AS foreign_sequence_write,
       EXISTS (SELECT 1 FROM pg_catalog.pg_proc p
               JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
               WHERE n.nspname <> 'identity' AND
                   (p.proowner = r.oid OR
                    (p.prosecdef AND n.nspname <> 'pg_catalog' AND
                     pg_catalog.has_function_privilege(p.oid, 'EXECUTE'))))
           AS foreign_function_control
FROM pg_catalog.pg_roles r WHERE r.rolname = current_user
""")

# Fixed fixture contract; never interpolate caller-provided identifiers into SQL.
_MARKER_SQL = text("""
SELECT m.run_id,
       (m.nonce COLLATE pg_catalog."C" = :expected_nonce) AS marker_matches,
       pg_catalog.pg_get_userbyid(n.nspowner) AS schema_owner,
       pg_catalog.pg_get_userbyid(c.relowner) AS table_owner
FROM identity_fixture.marker m
JOIN pg_catalog.pg_namespace n ON n.nspname = 'identity_fixture'
JOIN pg_catalog.pg_class c ON c.relnamespace = n.oid AND c.relname = 'marker'
WHERE c.relkind = 'r'
""")

_REQUIRED_PRIVILEGES = (
    "canlogin",
    "connect",
    "identity_usage",
    "identity_create",
)
_FORBIDDEN_PRIVILEGES = (
    "superuser",
    "createdb",
    "createrole",
    "replication",
    "bypassrls",
    "db_create",
    "db_temp",
    "memberships",
    "owns_database",
    "foreign_schema_control",
    "foreign_relation_owner",
    "foreign_table_write",
    "foreign_column_write",
    "foreign_sequence_write",
    "foreign_function_control",
)


@dataclass(frozen=True, repr=False)
class _Authorization:
    config: Config
    connection: Connection
    transaction: RootTransaction
    target: MigrationTarget
    operation: MigrationOperation
    # A single env.py entry is allowed; the set is private to this invocation.
    entries: set[MigrationOperation] = field(default_factory=set)


_active: ContextVar[_Authorization | None] = ContextVar(
    "identity_migration_authorization", default=None
)


def _require_transaction(connection, transaction):
    if (
        connection.closed
        or connection.invalidated
        or not connection.in_transaction()
        or connection.in_nested_transaction()
        or connection.get_transaction() is not transaction
        or not transaction.is_active
    ):
        raise OnlineMigrationError("Active coordinator transaction required")


def _require_private_logging(connection):
    engine = connection.engine
    if (
        engine.echo
        or connection._echo
        or engine.hide_parameters is not True
        or engine._should_log_info()
        or engine._should_log_debug()
    ):
        raise OnlineMigrationError("Private migration logging required")


def _read_marker(connection, target):
    try:
        return (
            connection.execute(
                _MARKER_SQL, {"expected_nonce": target.marker.get_secret_value()}
            )
            .mappings()
            .one()
        )
    except Exception:
        # Driver exceptions may retain parameters, orig, context or server detail.
        # Raise OUTSIDE except to discard the raw exception chain altogether.
        pass
    raise OnlineMigrationError("Migration fixture verification failed")


def _verify_destination(connection, transaction, target):
    _require_transaction(connection, transaction)
    _require_private_logging(connection)
    identity = connection.execute(_IDENTITY_SQL).mappings().one()
    version = identity.get("server_version")
    if (
        type(version) is not int
        or version // 10000 != 17
        or identity.get("database") != target.database
        or identity.get("session_user") != target.username
        or identity.get("username") != target.username
        or identity.get("schema_owner") != target.username
    ):
        raise OnlineMigrationError("Migration identity or schema mismatch")

    privileges = connection.execute(_PRIVILEGES_SQL).mappings().one()
    for keys, expected in (
        (_REQUIRED_PRIVILEGES, True),
        (_FORBIDDEN_PRIVILEGES, False),
    ):
        for key in keys:
            if privileges.get(key) is not expected:
                raise OnlineMigrationError(
                    "Migration role privileges rejected", privilege=key
                )

    marker = _read_marker(connection, target)
    if (
        marker.get("run_id") != target.run_id
        or marker.get("schema_owner") != target.fixture_owner
        or marker.get("table_owner") != target.fixture_owner
        or marker.get("marker_matches") is not True
    ):
        raise OnlineMigrationError("Migration fixture marker rejected")
    _require_transaction(connection, transaction)


def authorize_environment(config: Config) -> tuple[Connection, MigrationOperation]:
    """Called only by env.py; ordinary CLI/attributes cannot mint this capability."""
    authorization = _active.get()
    if (
        type(authorization) is not _Authorization
        or authorization.config is not config
        or type(authorization.operation) is not MigrationOperation
        or authorization.entries
        or config.attributes
    ):
        raise OnlineMigrationError("Online migrations disabled without coordinator")
    _verify_destination(
        authorization.connection, authorization.transaction, authorization.target
    )
    authorization.entries.add(authorization.operation)
    return authorization.connection, authorization.operation


def run_migration(
    connection: Connection,
    settings: MigrationSettings,
    target: MigrationTarget,
    operation: MigrationOperation,
) -> None:
    """Own one transaction on an already connected, externally attested fixture.

    No caller Config, revision string, callback, Engine or DSN connection factory
    is accepted. Provenance of the fixture is an external prerequisite, not
    established by this API. Errors deliberately propagate through begin().
    """
    if type(operation) is not MigrationOperation or _active.get() is not None:
        raise OnlineMigrationError("Migration operation rejected")
    settings.validate_target(target)
    validate_target_url(connection.engine.url, target)
    _require_private_logging(connection)
    if (
        connection.dialect.name != "postgresql"
        or connection.dialect.driver != "psycopg"
        or connection.closed
        or connection.invalidated
        or connection.in_transaction()
        or connection.in_nested_transaction()
        or connection.get_execution_options().get("isolation_level") == "AUTOCOMMIT"
    ):
        raise OnlineMigrationError("Idle transactional PostgreSQL connection required")
    # Inspect driver state without issuing SHOW/SELECT before begin(). SQLAlchemy's
    # get_isolation_level() may itself execute SQL through the driver.
    driver = connection.connection.dbapi_connection
    if (
        driver.autocommit is not False
        or driver.info.transaction_status != TransactionStatus.IDLE
    ):
        raise OnlineMigrationError("Idle transactional driver connection required")

    # A private Config fixes script location and excludes caller attributes/URLs.
    config = Config(str(Path(__file__).resolve().parents[3] / "alembic.ini"))
    with connection.begin() as transaction:
        _verify_destination(connection, transaction, target)
        connection.execute(text("SET LOCAL search_path TO pg_catalog, identity"))
        authorization = _Authorization(
            config, connection, transaction, target, operation
        )
        token = _active.set(authorization)
        try:
            if operation is MigrationOperation.UPGRADE:
                command.upgrade(config, "head")
            elif operation is MigrationOperation.DOWNGRADE:
                command.downgrade(config, "base")
            elif operation is MigrationOperation.CURRENT:
                command.current(config)
            else:
                command.check(config)
            if authorization.entries != {operation}:
                raise OnlineMigrationError("Authorized Alembic environment not entered")
            _require_transaction(connection, transaction)
        finally:
            _active.reset(token)
