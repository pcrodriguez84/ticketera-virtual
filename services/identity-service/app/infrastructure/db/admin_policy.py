"""B7 transaction policy. No connections, DDL, grants or deployment fallback."""

from sqlalchemy import text

from app.application.errors import B7StorageError
from app.infrastructure.db.migration_online import (
    _FORBIDDEN_PRIVILEGES,
    _PRIVILEGES_SQL,
)

# Reserved Identity role-administration namespace; also used by bootstrap.
ROLE_LOCK_KEY = (71401, 7)
ROLE_LOCK_SQL = text("SELECT pg_catalog.pg_advisory_xact_lock(:namespace, :operation)")

BOOTSTRAP_ACCESS_SQL = text("""
SELECT session_user AS login_user, current_user AS effective_user,
       pg_catalog.has_table_privilege('identity.users', 'SELECT') AS users_read,
       pg_catalog.has_table_privilege('identity.user_roles', 'SELECT') AS roles_read,
       pg_catalog.has_table_privilege('identity.user_roles', 'INSERT') AS roles_insert,
       pg_catalog.has_table_privilege('identity.users',
           'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') AS users_write,
       pg_catalog.has_any_column_privilege('identity.users',
           'INSERT,UPDATE,REFERENCES') AS users_column_write,
       pg_catalog.has_table_privilege('identity.user_roles',
           'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN') AS roles_write,
       pg_catalog.has_any_column_privilege('identity.user_roles',
           'UPDATE,REFERENCES') AS roles_column_write,
       EXISTS (
           SELECT 1 FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
           WHERE n.nspname NOT IN ('identity', 'pg_catalog', 'information_schema')
             AND c.relkind IN ('r','p','v','m','f')
             AND (pg_catalog.has_table_privilege(c.oid, 'SELECT')
                  OR pg_catalog.has_any_column_privilege(c.oid, 'SELECT'))
       ) AS foreign_data_read
""")


BOOTSTRAP_REQUIRED_FLAGS = ("canlogin", "connect", "identity_usage")
BOOTSTRAP_FORBIDDEN_FLAGS = ("identity_create",) + _FORBIDDEN_PRIVILEGES
BOOTSTRAP_REQUIRED_ACCESS = ("users_read", "roles_read", "roles_insert")
BOOTSTRAP_FORBIDDEN_ACCESS = (
    "users_write",
    "users_column_write",
    "roles_write",
    "roles_column_write",
    "foreign_data_read",
)
BOOTSTRAP_IDENTITY_FIELDS = ("login_user", "effective_user")
BOOTSTRAP_CHECK_NAMES = frozenset(
    BOOTSTRAP_REQUIRED_FLAGS
    + BOOTSTRAP_FORBIDDEN_FLAGS
    + BOOTSTRAP_REQUIRED_ACCESS
    + BOOTSTRAP_FORBIDDEN_ACCESS
    + BOOTSTRAP_IDENTITY_FIELDS
)


def _state(rows, key):
    # Fixed states only; never retain SQL values, role names or credentials.
    if key not in rows:
        return "missing"
    value = rows[key]
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    return "unexpected"


def _failed_booleans(rows, required, forbidden):
    return {
        key: _state(rows, key)
        for key, expected in (
            *((key, True) for key in required),
            *((key, False) for key in forbidden),
        )
        if rows.get(key) is not expected
    }


def verify_bootstrap_account(connection):
    try:
        flags = connection.execute(_PRIVILEGES_SQL).mappings().one()
    except Exception:
        raise B7StorageError("BOOTSTRAP_PRIVILEGES_QUERY") from None
    failed = _failed_booleans(
        flags, BOOTSTRAP_REQUIRED_FLAGS, BOOTSTRAP_FORBIDDEN_FLAGS
    )
    if failed:
        raise B7StorageError("BOOTSTRAP_PRIVILEGES_REJECTED", failed)
    try:
        access = connection.execute(BOOTSTRAP_ACCESS_SQL).mappings().one()
    except Exception:
        raise B7StorageError("BOOTSTRAP_ACCESS_QUERY") from None
    failed = _failed_booleans(
        access, BOOTSTRAP_REQUIRED_ACCESS, BOOTSTRAP_FORBIDDEN_ACCESS
    )
    for key in BOOTSTRAP_IDENTITY_FIELDS:
        if access.get(key) != connection.engine.url.username:
            failed[key] = "mismatch"
    if failed:
        raise B7StorageError("BOOTSTRAP_ACCESS_REJECTED", failed)
