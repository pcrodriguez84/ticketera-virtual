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

_REJECTION_CODES = {
    "Active coordinator transaction required": "TRANSACTION_REQUIRED",
    "Private migration logging required": "PRIVATE_LOGGING_REQUIRED",
    "Migration fixture verification failed": "MARKER_READ_FAILED",
    "Migration identity or schema mismatch": "IDENTITY_MISMATCH",
    "Migration role privileges rejected": "PRIVILEGE_POLICY_REJECTED",
    "Migration fixture marker rejected": "MARKER_MISMATCH",
    "Online migrations disabled without coordinator": "AUTHORIZATION_REQUIRED",
    "Migration operation rejected": "OPERATION_REJECTED",
    "Idle transactional PostgreSQL connection required": "CONNECTION_NOT_IDLE",
    "Idle transactional driver connection required": "DRIVER_NOT_IDLE",
    "Authorized Alembic environment not entered": "ENVIRONMENT_NOT_ENTERED",
}


class OnlineMigrationError(RuntimeError):
    def __init__(self, message, *, failed_checks=()):
        super().__init__(message)
        self._failed_checks = tuple(
            key
            for key in failed_checks
            if type(key) is str and key in _REQUIRED_PRIVILEGES + _FORBIDDEN_PRIVILEGES
        )

    def safe_diagnostic(self):
        # Never serialize exception text, SQL, values or arbitrary attributes.
        message = self.args[0] if self.args and type(self.args[0]) is str else ""
        return {
            "code": _REJECTION_CODES.get(message, "MIGRATION_REJECTED"),
            "failed_checks": list(self._failed_checks),
        }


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

# PostgreSQL 17: toast -> parent is INTERNAL; its index has AUTO dependencies
# on chunk_id/chunk_seq (columns 1/2). Names alone never establish ownership.
_IDENTITY_TOAST_AUXILIARIES_SQL = """
WITH own_toast AS (
    SELECT t.oid AS toast_oid, p.oid AS parent_oid, p.relowner AS owner_oid
    FROM pg_catalog.pg_class p
    JOIN pg_catalog.pg_namespace pn ON pn.oid = p.relnamespace
    JOIN pg_catalog.pg_roles owner_role ON owner_role.oid = p.relowner
    JOIN pg_catalog.pg_class t ON t.oid = p.reltoastrelid
    JOIN pg_catalog.pg_namespace tn ON tn.oid = t.relnamespace
    WHERE pn.nspname = 'identity' AND p.relkind = 'r'
      AND owner_role.rolname = current_user
      AND tn.nspname = 'pg_toast' AND t.relkind = 't'
      AND t.relowner = p.relowner
      AND EXISTS (
          SELECT 1 FROM pg_catalog.pg_depend d
          WHERE d.classid = 'pg_catalog.pg_class'::pg_catalog.regclass
            AND d.objid = t.oid AND d.objsubid = 0
            AND d.refclassid = 'pg_catalog.pg_class'::pg_catalog.regclass
            AND d.refobjid = p.oid AND d.refobjsubid = 0 AND d.deptype = 'i'
      )
)
SELECT toast_oid AS oid, parent_oid, 't' AS kind FROM own_toast
UNION ALL
SELECT i.oid, own_toast.parent_oid, 'i' AS kind
FROM own_toast
JOIN pg_catalog.pg_index x ON x.indrelid = own_toast.toast_oid
JOIN pg_catalog.pg_class i ON i.oid = x.indexrelid
JOIN pg_catalog.pg_namespace ixn ON ixn.oid = i.relnamespace
WHERE ixn.nspname = 'pg_toast' AND i.relkind = 'i'
  AND i.relowner = own_toast.owner_oid
  AND x.indisunique AND x.indisprimary AND x.indisvalid
  AND x.indisready AND x.indislive
  AND x.indnatts = 2 AND x.indnkeyatts = 2 AND x.indkey::text = '1 2'
  AND x.indexprs IS NULL AND x.indpred IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM (VALUES (1), (2)) AS expected(attnum)
      WHERE NOT EXISTS (
          SELECT 1 FROM pg_catalog.pg_depend d
          WHERE d.classid = 'pg_catalog.pg_class'::pg_catalog.regclass
            AND d.objid = i.oid AND d.objsubid = 0
            AND d.refclassid = 'pg_catalog.pg_class'::pg_catalog.regclass
            AND d.refobjid = own_toast.toast_oid
            AND d.refobjsubid = expected.attnum AND d.deptype = 'a'
      )
  )
"""

_PRIVILEGES_SQL = text(f"""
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
                AND NOT EXISTS (
                    SELECT 1 FROM ({_IDENTITY_TOAST_AUXILIARIES_SQL}) legitimate
                    WHERE legitimate.oid = c.oid))
           AS foreign_relation_owner,
       EXISTS (SELECT 1 FROM pg_catalog.pg_class c
               JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname <> 'identity' AND c.relkind IN ('r','p','v','m','f')
                AND CASE WHEN n.nspname = 'pg_catalog'
                         AND c.relname = 'pg_settings' AND c.relkind = 'v'
                         AND c.oid = 'pg_catalog.pg_settings'::pg_catalog.regclass
                    THEN pg_catalog.has_table_privilege(
                        c.oid, 'INSERT,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                    ELSE pg_catalog.has_table_privilege(
                        c.oid,
                        'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                    END)
            AS foreign_table_write,
        EXISTS (SELECT 1 FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname <> 'identity' AND c.relkind IN ('r','p','v','m','f')
                 AND CASE WHEN n.nspname = 'pg_catalog'
                          AND c.relname = 'pg_settings' AND c.relkind = 'v'
                          AND c.oid = 'pg_catalog.pg_settings'::pg_catalog.regclass
                     THEN pg_catalog.has_any_column_privilege(
                         c.oid, 'INSERT,REFERENCES')
                     ELSE pg_catalog.has_any_column_privilege(
                         c.oid, 'INSERT,UPDATE,REFERENCES')
                     END)
            AS foreign_column_write,
       EXISTS (SELECT 1 FROM pg_catalog.pg_class c
               JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname <> 'identity'
                AND CASE WHEN c.relkind = 'S'
                    THEN pg_catalog.has_sequence_privilege(c.oid, 'USAGE,UPDATE')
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
    failed_checks = tuple(
        key for key in _REQUIRED_PRIVILEGES if privileges.get(key) is not True
    ) + tuple(key for key in _FORBIDDEN_PRIVILEGES if privileges.get(key) is not False)
    if failed_checks:
        raise OnlineMigrationError(
            "Migration role privileges rejected", failed_checks=failed_checks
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
