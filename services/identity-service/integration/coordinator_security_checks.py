"""R-01, setup-only PostgreSQL checks on the externally inspected disposable run.

No connector, Docker client, B3 capability or caller-supplied SQL. Admin material
stays in setup. All observations are private; only fixed case/stage codes escape.
"""

import hashlib
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass, replace

from psycopg import sql
from psycopg.pq import TransactionStatus
from pydantic import SecretStr
from sqlalchemy import event, text

from app.infrastructure.db.migration_online import (
    _FORBIDDEN_PRIVILEGES,
    _PRIVILEGES_SQL,
    _REQUIRED_PRIVILEGES,
    MigrationOperation,
    OnlineMigrationError,
    run_migration,
)


@dataclass(frozen=True)
class Case:
    name: str
    prepare: tuple[str, ...]
    restore: tuple[str, ...]
    effect: str
    flags: tuple[str, ...] = ()
    code: str = "PRIVILEGE_POLICY_REJECTED"
    operation: MigrationOperation = MigrationOperation.CURRENT


def matrix():
    """All guards via CURRENT; other dispatches on one representative ACL each.

    No Cartesian product: destination checks are shared by all four dispatches.
    Positive controls separately execute all four real Alembic operations.
    """
    cases = []
    for privilege in ("INSERT", "UPDATE", "REFERENCES", "MAINTAIN"):
        cases.append(
            Case(
                "table_" + privilege.lower(),
                (f"GRANT {privilege} ON events.probe TO {{migrator}}",),
                (f"REVOKE {privilege} ON events.probe FROM {{migrator}}",),
                f"SELECT has_table_privilege('events.probe', '{privilege}')",
                ("foreign_table_write",),
            )
        )
    for privilege in ("INSERT", "UPDATE", "REFERENCES"):
        cases.append(
            Case(
                "column_" + privilege.lower(),
                (f"GRANT {privilege}(payload) ON events.probe TO {{migrator}}",),
                (f"REVOKE {privilege}(payload) ON events.probe FROM {{migrator}}",),
                "SELECT has_any_column_privilege('events.probe', "
                f"'{privilege}') AND NOT "
                f"has_table_privilege('events.probe', '{privilege}')",
                ("foreign_column_write",),
            )
        )
    for column in (False, True):
        grant = "UPDATE(payload)" if column else "UPDATE"
        cases.append(
            Case(
                "public_column" if column else "public_table",
                (f"GRANT {grant} ON events.probe TO PUBLIC",),
                (f"REVOKE {grant} ON events.probe FROM PUBLIC",),
                "SELECT has_any_column_privilege('events.probe', 'UPDATE') "
                "AND EXISTS (SELECT 1 FROM "
                + (
                    "pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) acl "
                    "WHERE a.attrelid='events.probe'::regclass "
                    "AND a.attname='payload' "
                    if column
                    else "pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) acl "
                    "WHERE c.oid='events.probe'::regclass "
                )
                + "AND acl.grantee=0 AND acl.privilege_type='UPDATE')",
                ("foreign_column_write" if column else "foreign_table_write",),
            )
        )
    for inherited in (False, True):
        cases.append(
            Case(
                "membership_inherit" if inherited else "membership_noinherit",
                (
                    "GRANT UPDATE(payload) ON events.probe TO {group}",
                    "GRANT {group} TO {migrator} WITH INHERIT "
                    + ("TRUE" if inherited else "FALSE")
                    + ", SET FALSE",
                ),
                (
                    "REVOKE {group} FROM {migrator}",
                    "REVOKE UPDATE(payload) ON events.probe FROM {group}",
                ),
                "SELECT EXISTS (SELECT 1 FROM pg_auth_members m "
                "JOIN pg_roles r ON r.oid=m.roleid "
                "WHERE m.member=(SELECT oid FROM pg_roles WHERE rolname=current_user) "
                "AND r.rolname=:group AND NOT m.set_option "
                "AND m.inherit_option=" + ("true" if inherited else "false") + ") "
                "AND has_any_column_privilege('events.probe','UPDATE')="
                + ("true" if inherited else "false"),
                ("memberships", "foreign_column_write")
                if inherited
                else ("memberships",),
            )
        )
    for privilege in ("USAGE", "UPDATE"):
        cases.append(
            Case(
                "sequence_" + privilege.lower(),
                (f"GRANT {privilege} ON SEQUENCE events.r01_sequence TO {{migrator}}",),
                (
                    f"REVOKE {privilege} ON SEQUENCE "
                    "events.r01_sequence FROM {migrator}",
                ),
                f"SELECT has_sequence_privilege('events.r01_sequence','{privilege}')",
                ("foreign_sequence_write",),
            )
        )
    for kind, relation in (("TABLE", "probe"), ("SEQUENCE", "r01_sequence")):
        cases.append(
            Case(
                "owner_" + kind.lower(),
                (f"ALTER {kind} events.{relation} OWNER TO {{migrator}}",),
                (f"ALTER {kind} events.{relation} OWNER TO {{decoy}}",),
                "SELECT pg_get_userbyid(relowner)=current_user FROM pg_class "
                f"WHERE oid='events.{relation}'::regclass",
                ("foreign_relation_owner",),
            )
        )
    marker_cases = (
        Case(
            "marker_nonce",
            (),
            (),
            'SELECT NOT (nonce COLLATE pg_catalog."C" = :nonce) '
            "FROM identity_fixture.marker",
            code="MARKER_MISMATCH",
        ),
        Case(
            "marker_empty",
            ("DELETE FROM identity_fixture.marker",),
            (
                "INSERT INTO identity_fixture.marker(singleton,run_id,nonce) "
                "VALUES (1,%s,%s)",
            ),
            "SELECT count(*)=0 FROM identity_fixture.marker",
            code="MARKER_READ_FAILED",
        ),
        Case(
            "marker_absent",
            ("ALTER TABLE identity_fixture.marker RENAME TO r01_marker_held",),
            ("ALTER TABLE identity_fixture.r01_marker_held RENAME TO marker",),
            "SELECT to_regclass('identity_fixture.marker') IS NULL",
            code="MARKER_READ_FAILED",
        ),
        Case(
            "marker_table_owner",
            ("ALTER TABLE identity_fixture.marker OWNER TO {decoy}",),
            ("ALTER TABLE identity_fixture.marker OWNER TO {control}",),
            "SELECT pg_get_userbyid(relowner)=:decoy FROM pg_class "
            "WHERE oid='identity_fixture.marker'::regclass",
            code="MARKER_MISMATCH",
        ),
        Case(
            "marker_schema_owner",
            ("ALTER SCHEMA identity_fixture OWNER TO {decoy}",),
            ("ALTER SCHEMA identity_fixture OWNER TO {control}",),
            "SELECT pg_get_userbyid(nspowner)=:decoy FROM pg_namespace "
            "WHERE nspname='identity_fixture'",
            code="MARKER_MISMATCH",
        ),
        Case(
            "pg_settings_insert",
            ("GRANT INSERT ON pg_catalog.pg_settings TO {migrator}",),
            ("REVOKE INSERT ON pg_catalog.pg_settings FROM {migrator}",),
            "SELECT has_table_privilege('pg_catalog.pg_settings','INSERT')",
            ("foreign_table_write",),
        ),
    )
    cases.extend(marker_cases)
    representative = cases[0]
    cases.extend(
        replace(representative, name="dispatch_" + op.value, operation=op)
        for op in (
            MigrationOperation.UPGRADE,
            MigrationOperation.DOWNGRADE,
            MigrationOperation.CHECK,
        )
    )
    return tuple(cases)


CASES = matrix()
STAGES = frozenset(
    {
        "BASELINE",
        "PREPARE",
        "EFFECT",
        "REJECTION",
        "STATE",
        "RESTORE",
        "POSITIVE_DOWNGRADE",
        "POSITIVE_UPGRADE",
        "POSITIVE_CURRENT",
        "POSITIVE_CHECK",
        "SNAPSHOT_RELATIONS",
        "SNAPSHOT_SCHEMAS",
        "SNAPSHOT_COLUMNS",
        "SNAPSHOT_CONSTRAINTS",
        "SNAPSHOT_MEMBERSHIPS",
        "SNAPSHOT_DATA",
        "SNAPSHOT_HASH",
        "SCAFFOLD_ROLE",
        "SCAFFOLD_SEQUENCE",
        "SCAFFOLD_OWNER",
        "SCAFFOLD_ACL",
        "BASELINE_FLAGS",
    }
)
POSITIVE_STAGES = {
    MigrationOperation.DOWNGRADE: "POSITIVE_DOWNGRADE",
    MigrationOperation.UPGRADE: "POSITIVE_UPGRADE",
    MigrationOperation.CURRENT: "POSITIVE_CURRENT",
    MigrationOperation.CHECK: "POSITIVE_CHECK",
}


class SecurityCheckError(RuntimeError):
    def __init__(self, case, stage):
        self.case = case if case in {c.name for c in CASES} else "baseline"
        self.stage = stage if stage in STAGES else "BASELINE"
        super().__init__("Coordinator security verification failed")

    def diagnostic(self):
        return {"code": "R01_SECURITY_FAILURE", "case": self.case, "stage": self.stage}


def _require(condition):
    if not condition:
        raise RuntimeError("Coordinator security assertion failed")


@contextmanager
def _classified(case, stage):
    """Retain precise closed metadata, never the raw error or its message."""
    failed = False
    try:
        yield
    except SecurityCheckError as error:
        case = error.case if error.case != "baseline" else case
        stage = error.stage if error.stage != "BASELINE" else stage
        failed = True
    except Exception:
        failed = True
    if failed:
        # contextlib throws the caller's active exception into this generator.
        # Remove that implicit context as well; only closed metadata may escape.
        safe = SecurityCheckError(case, stage)
        try:
            raise safe from None
        finally:
            safe.__context__ = None


def _change(admin, statements, names, target, stages=None):
    # Each administrative unit is atomic, and committed before migrator reads it.
    stage = stages[0] if stages else None
    try:
        with admin.transaction():
            for index, statement in enumerate(statements):
                if stages:
                    stage = stages[index]
                bindings = (
                    (target.run_id, target.marker.get_secret_value())
                    if statement.startswith("INSERT INTO identity_fixture.marker")
                    else ()
                )
                admin.execute(
                    sql.SQL(statement).format(
                        **{k: sql.Identifier(v) for k, v in names.items()}
                    ),
                    bindings,
                )
    except Exception:
        if stages is None:
            raise
    else:
        return
    raise SecurityCheckError("baseline", stage)


def _snapshot(admin, names, case="baseline"):
    # Normalize ACL semantics: NULL and explicit default-owner ACLs are equivalent.
    # No snapshots, SQL, nonces or row values are emitted, even on mismatch.
    stage = "SNAPSHOT_RELATIONS"
    try:
        with admin.transaction():
            relations = admin.execute("""
            SELECT n.nspname,c.relname,c.relkind,c.relowner,c.oid,
                   ARRAY(SELECT ROW(a.grantor,a.grantee,a.privilege_type,
                                    a.is_grantable)::text
                         FROM aclexplode(COALESCE(c.relacl,
                              acldefault(CASE WHEN c.relkind='S' THEN 's'::"char"
                                              ELSE 'r'::"char" END,c.relowner))) a
                         ORDER BY 1)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname IN ('identity','identity_fixture','events','sales')
               OR c.oid='pg_catalog.pg_settings'::regclass
            ORDER BY n.nspname,c.relname
            """).fetchall()
            stage = "SNAPSHOT_SCHEMAS"
            schemas = admin.execute("""
            SELECT nspname,nspowner,nspacl::text FROM pg_namespace
            WHERE nspname IN ('identity','identity_fixture','events','sales')
            ORDER BY nspname
            """).fetchall()
            stage = "SNAPSHOT_COLUMNS"
            columns = admin.execute("""
            SELECT n.nspname,c.relname,a.attnum,a.attname,a.atttypid,a.attnotnull,
                   a.attcollation,
                   ARRAY(SELECT ROW(x.grantor,x.grantee,x.privilege_type,
                                    x.is_grantable)::text
                         FROM aclexplode(a.attacl) x
                         ORDER BY 1) FROM pg_attribute a
            JOIN pg_class c ON c.oid=a.attrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname IN ('identity','identity_fixture','events','sales')
              AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY 1,2,3
            """).fetchall()
            stage = "SNAPSHOT_CONSTRAINTS"
            constraints = admin.execute("""
            SELECT n.nspname,c.relname,k.conname,k.contype,
                   pg_get_constraintdef(k.oid)
            FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname IN ('identity','identity_fixture','events','sales')
            ORDER BY 1,2,3
            """).fetchall()
            stage = "SNAPSHOT_MEMBERSHIPS"
            memberships = admin.execute(
                """
            SELECT m.roleid,m.member,m.inherit_option,m.set_option,m.admin_option
            FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member
            WHERE r.rolname=%s ORDER BY 1,2
                """,
                (names["migrator"],),
            ).fetchall()
            stage = "SNAPSHOT_DATA"
            data = []
            for schema, table in (
                ("identity", "users"),
                ("identity", "user_roles"),
                ("identity", "alembic_version"),
                ("identity_fixture", "marker"),
                ("identity_fixture", "r01_marker_held"),
                ("events", "probe"),
                ("events", "alembic_version"),
                ("sales", "probe"),
                ("sales", "alembic_version"),
            ):
                exists = admin.execute(
                    "SELECT to_regclass(%s) IS NOT NULL", (schema + "." + table,)
                ).fetchone()[0]
                rows = (
                    admin.execute(
                        sql.SQL(
                            "SELECT row_to_json(t)::text FROM {}.{} t "
                            "ORDER BY row_to_json(t)::text"
                        ).format(sql.Identifier(schema), sql.Identifier(table))
                    ).fetchall()
                    if exists
                    else None
                )
                data.append((schema, table, rows))
        stage = "SNAPSHOT_HASH"
        return hashlib.sha256(
            json.dumps(
                (relations, schemas, columns, constraints, memberships, data),
                default=str,
            ).encode()
        ).digest()
    except Exception:
        pass
    raise SecurityCheckError(case, stage)


@contextmanager
def _dispatch_observer(connection):
    reached = []

    def observe(conn, cursor, statement, parameters, context, executemany):
        if statement == "SET LOCAL search_path TO pg_catalog, identity":
            reached.append(True)

    event.listen(connection, "before_cursor_execute", observe)
    try:
        yield reached
    finally:
        event.remove(connection, "before_cursor_execute", observe)


def _positive_dispatch(engine, settings, target, operation):
    with _classified("baseline", POSITIVE_STAGES[operation]):
        with engine.connect() as connection, _dispatch_observer(connection) as reached:
            run_migration(connection, settings, target, operation)
            _require(not connection.in_transaction() and len(reached) == 1)


def _positive(engine, settings, target, operations):
    for operation in operations:
        _positive_dispatch(engine, settings, target, operation)
    with _classified("baseline", "BASELINE_FLAGS"):
        with engine.connect() as connection, connection.begin():
            flags = connection.execute(_PRIVILEGES_SQL).mappings().one()
            _require(all(flags.get(k) is True for k in _REQUIRED_PRIVILEGES))
            _require(all(flags.get(k) is False for k in _FORBIDDEN_PRIVILEGES))
            _require(
                connection.execute(
                    text(
                        "SELECT NOT has_sequence_privilege("
                        "'events.r01_sequence','USAGE,UPDATE') "
                        "AND has_table_privilege('pg_catalog.pg_settings','UPDATE')"
                    )
                ).scalar_one()
                is True
            )


def _effect(engine, target, case, names):
    if case.name == "marker_nonce":
        target = replace(
            target, marker=SecretStr(target.marker.get_secret_value() + "x")
        )
    with engine.connect() as connection, connection.begin():
        _require(
            connection.execute(
                text(case.effect),
                {
                    "group": names["group"],
                    "decoy": names["decoy"],
                    "nonce": target.marker.get_secret_value(),
                },
            ).scalar_one()
            is True
        )
        flags = connection.execute(_PRIVILEGES_SQL).mappings().one()
        _require(all(flags.get(k) is True for k in case.flags))


def _negative(engine, settings, target, case, names):
    if case.name == "marker_nonce":
        target = replace(
            target, marker=SecretStr(target.marker.get_secret_value() + "x")
        )
    with engine.connect() as connection, _dispatch_observer(connection) as reached:
        rejected = False
        try:
            run_migration(connection, settings, target, case.operation)
        except OnlineMigrationError as error:
            diagnostic = error.safe_diagnostic()
            rejected = diagnostic["code"] == case.code and set(case.flags) <= set(
                diagnostic["failed_checks"]
            )
        _require(rejected and not connection.in_transaction() and not reached)


def _case(admin, engine, settings, target, case, names):
    with _classified(case.name, "STATE"):
        baseline = _snapshot(admin, names, case.name)
    stage, failure, applied = "PREPARE", None, False
    try:
        _change(admin, case.prepare, names, target)
        applied = True
        perturbed = _snapshot(admin, names, case.name)
        stage = "EFFECT"
        _effect(engine, target, case, names)
        stage = "REJECTION"
        _negative(engine, settings, target, case, names)
        stage = "STATE"
        _require(_snapshot(admin, names, case.name) == perturbed)
    except SecurityCheckError as error:
        failure = error.stage
    except Exception:
        failure = stage
    # Restoration failure always aborts; never continue a contaminated setup.
    try:
        if applied:
            _change(admin, case.restore, names, target)
        _require(_snapshot(admin, names, case.name) == baseline)
        _positive(engine, settings, target, (MigrationOperation.CURRENT,))
    except Exception:
        failure = "RESTORE"
    if failure:
        raise SecurityCheckError(case.name, failure)


def run_security_checks(admin, engine, settings, target):
    """Only setup calls this after server/logging/provenance checks and baseline."""
    _require(re.fullmatch(r"[a-f0-9]{32}", target.run_id) is not None)
    names = {
        "migrator": target.username,
        "control": target.fixture_owner,
        "decoy": "identity_decoy_" + target.run_id,
        "group": "identity_r01_group_" + target.run_id,
    }
    # Recheck the newly opened administrative connection before any perturbation.
    # A completed transaction here is essential: nested uncommitted GRANTs would
    # be invisible to the fresh migrator connections and cause false evidence.
    _require(
        admin.autocommit is False
        and admin.info.transaction_status == TransactionStatus.IDLE
    )
    with admin.transaction():
        identity = admin.execute(
            "SELECT current_setting('server_version_num')::int,current_database(),"
            "session_user,current_user"
        ).fetchone()
        _require(
            170000 <= identity[0] < 180000
            and tuple(identity[1:])
            == (
                target.database,
                "identity_admin_" + target.run_id,
                "identity_admin_" + target.run_id,
            )
        )
        logging = admin.execute(
            "SELECT current_setting('log_statement'),"
            "current_setting('log_parameter_max_length'),"
            "current_setting('log_parameter_max_length_on_error'),"
            "current_setting('log_min_error_statement'),"
            "current_setting('log_error_verbosity'),"
            "current_setting('log_min_duration_statement'),"
            "current_setting('log_min_duration_sample'),"
            "current_setting('log_transaction_sample_rate')"
        ).fetchone()
        _require(
            tuple(logging) == ("none", "0", "0", "panic", "terse", "-1", "-1", "0")
        )
        _require(
            admin.execute(
                "SELECT NOT EXISTS (SELECT 1 FROM identity.users) "
                "AND NOT EXISTS (SELECT 1 FROM identity.user_roles)"
            ).fetchone()[0]
            is True
        )
    original, prepared = None, False
    failure = None
    try:
        # No application data exists yet. These are real positive dispatches,
        # not negative-case probes. Capture the baseline AFTER table recreation.
        for operation in (MigrationOperation.DOWNGRADE, MigrationOperation.UPGRADE):
            _positive_dispatch(engine, settings, target, operation)
        original = _snapshot(admin, names)
        _change(
            admin,
            (
                "CREATE ROLE {group} NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS",
                "CREATE SEQUENCE events.r01_sequence",
                "ALTER SEQUENCE events.r01_sequence OWNER TO {decoy}",
                "REVOKE ALL ON SEQUENCE events.r01_sequence FROM PUBLIC",
            ),
            names,
            target,
            ("SCAFFOLD_ROLE", "SCAFFOLD_SEQUENCE", "SCAFFOLD_OWNER", "SCAFFOLD_ACL"),
        )
        prepared = True
        _positive(
            engine,
            settings,
            target,
            (
                MigrationOperation.CURRENT,
                MigrationOperation.CHECK,
            ),
        )
        for case in CASES:
            _case(admin, engine, settings, target, case, names)
            print(
                json.dumps(
                    {
                        "code": "R01_CASE_PASSED",
                        "case": case.name,
                        "operation": case.operation.value,
                        "restored": True,
                    }
                ),
                flush=True,
            )
    except Exception as error:
        failure = (
            error
            if type(error) is SecurityCheckError
            else SecurityCheckError("baseline", "BASELINE")
        )
    try:
        if prepared:
            _change(
                admin,
                ("DROP SEQUENCE events.r01_sequence", "DROP ROLE {group}"),
                names,
                target,
            )
            _require(_snapshot(admin, names) == original)
        if failure is None:
            # The normal setup storage/catalog validation runs again afterwards.
            _positive_dispatch(engine, settings, target, MigrationOperation.CHECK)
    except Exception:
        failure = SecurityCheckError(
            failure.case if failure is not None else "baseline", "RESTORE"
        )
    if failure is not None:
        raise failure from None
    print(
        json.dumps(
            {
                "code": "R01_SECURITY_PASSED",
                "negative_cases": len(CASES),
                "initial_positive_dispatches": 4,
                "restoration_checks": len(CASES),
                "final_check": True,
                "restored": True,
            }
        ),
        flush=True,
    )
