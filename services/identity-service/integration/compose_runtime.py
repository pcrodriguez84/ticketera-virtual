"""B6 jobs for the isolated Compose only; no Docker client or arbitrary DSNs.

The host launcher checks Docker resources BEFORE starting these jobs. Local tmpfs,
fixed endpoint and PostgreSQL checks are defense in depth, not Docker attestation.
"""

import json
import logging
import os
import re
import secrets
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from uuid import uuid4

import psycopg
import sqlalchemy as sa
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.infrastructure.db.database import Database
from app.infrastructure.db.migration_config import (
    MigrationSettings,
    MigrationTarget,
    reject_libpq_environment,
)
from app.infrastructure.db.migration_online import (
    _IDENTITY_TOAST_AUXILIARIES_SQL,
    MigrationOperation,
    OnlineMigrationError,
    run_migration,
)
from integration.contracts import MigratorSecrets
from integration.coordinator_security_checks import (
    SecurityCheckError,
    run_security_checks,
)
from integration.fixture import AdminPhase, build_compose_bootstrap_plan

ADMIN = Path("/run/identity-admin")
APPLICATION = Path("/run/identity-application")
TESTING = Path("/run/identity-testing")
KEYS = Path("/run/identity-keys")
HOST = "postgres-integration"
REVISION = "0001_create_identity_tables"


def require_tmpfs(path):
    if not Path("/.dockerenv").is_file():
        raise RuntimeError("B6 requires the inspected Compose container")
    records = Path("/proc/self/mountinfo").read_text().splitlines()
    if not any(
        line.split()[4] == str(path) and line.split(" - ")[1].split()[0] == "tmpfs"
        for line in records
    ):
        raise RuntimeError("B6 requires tmpfs test material")


def document(path):
    require_tmpfs(path.parent)
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("Invalid B6 test material")
    run_id = value.get("run_id", "")
    if not isinstance(run_id, str) or not re.fullmatch("[a-f0-9]{32}", run_id):
        raise ValueError("Invalid B6 run ID")
    return value


def write_new(path, value, mode=0o600):
    # No adoption/overwriting of a partially initialized run.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(value)


def prepare():
    run_id = os.environ.get("IDENTITY_B6_RUN_ID", "")
    if not re.fullmatch("[a-f0-9]{32}", run_id):
        raise ValueError("Invalid B6 run ID")
    for directory in (ADMIN, APPLICATION, TESTING, KEYS):
        require_tmpfs(directory)
        if any(directory.iterdir()):
            raise RuntimeError("B6 needs fresh empty secret volumes")
    admin = {
        "run_id": run_id,
        "password": secrets.token_urlsafe(36),
        "migrator_password": secrets.token_urlsafe(36),
        "marker": secrets.token_urlsafe(36),
    }
    write_new(ADMIN / "credentials.json", json.dumps(admin))
    # PostgreSQL drops privileges to its own UID; only this file needs read access.
    write_new(ADMIN / "password", admin["password"], mode=0o444)
    for directory, prefix in (
        (APPLICATION, "identity_app"),
        (TESTING, "identity_test"),
    ):
        write_new(
            directory / "credentials.json",
            json.dumps(
                {
                    "run_id": run_id,
                    "username": f"{prefix}_{run_id}",
                    "password": secrets.token_urlsafe(36),
                }
            ),
        )
    write_new(
        TESTING / "bootstrap.json",
        json.dumps(
            {
                "run_id": run_id,
                "username": f"identity_bootstrap_{run_id}",
                "password": secrets.token_urlsafe(36),
                "operator_id": str(uuid4()),
            }
        ),
    )
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    write_new(
        KEYS / "private.pem",
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii"),
    )
    import jwt

    numbers = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    write_new(
        KEYS / "jwks.json",
        json.dumps(
            {
                "keys": [
                    {
                        "kty": "RSA",
                        "kid": f"b6-{run_id}",
                        "use": "sig",
                        "alg": "RS256",
                        "n": numbers["n"],
                        "e": numbers["e"],
                    }
                ]
            }
        ),
    )
    write_new(KEYS / ".prepared", "ready")


def prepare_and_hold():
    prepare()
    # local-driver tmpfs contents vanish on the final unmount. Keep these mounts
    # alive between dependent jobs, without another container or persistent disk.
    Event().wait()


def prepared():
    require_tmpfs(KEYS)
    if not (KEYS / ".prepared").is_file():
        raise RuntimeError("Test material not prepared")


def private_logging():
    reject_libpq_environment()
    for name in ("sqlalchemy.engine", "sqlalchemy.pool", "psycopg", "alembic"):
        logging.getLogger(name).setLevel(logging.WARNING)


def connection_url(credentials):
    run_id = credentials["run_id"]
    if credentials["username"] not in (
        f"identity_app_{run_id}",
        f"identity_test_{run_id}",
        f"identity_migrator_{run_id}",
        f"identity_bootstrap_{run_id}",
    ):
        raise ValueError("Invalid B6 database account")
    return URL.create(
        "postgresql+psycopg",
        username=credentials["username"],
        password=credentials["password"],
        host=HOST,
        port=5432,
        database=f"identity_b6_test_{run_id}",
    )


def engine(credentials):
    private_logging()
    return sa.create_engine(
        connection_url(credentials),
        poolclass=NullPool,
        echo=False,
        echo_pool=False,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def check_server(connection, database, username):
    row = connection.execute(
        sa.text(
            "SELECT current_setting('server_version_num')::int, current_database(), "
            "session_user, current_user"
        )
    ).one()
    if not (
        170000 <= row[0] < 180000 and tuple(row[1:]) == (database, username, username)
    ):
        raise RuntimeError("Unexpected B6 PostgreSQL destination")


def setup():
    private_logging()
    admin = document(ADMIN / "credentials.json")
    application = document(APPLICATION / "credentials.json")
    testing = document(TESTING / "credentials.json")
    bootstrap = document(TESTING / "bootstrap.json")
    run_id = admin["run_id"]
    if any(c["run_id"] != run_id for c in (application, testing, bootstrap)):
        raise ValueError("B6 run mismatch")
    secret = MigratorSecrets(
        run_id=run_id,
        password=SecretStr(admin["migrator_password"]),
        fixture_nonce=SecretStr(admin["marker"]),
    )
    plan = build_compose_bootstrap_plan(run_id, secret)
    options = dict(
        host=HOST,
        port=5432,
        user=plan.roles.administrator,
        password=admin["password"],
        connect_timeout=5,
    )
    # Exactly the shared B3 SQL rules; only the local lifecycle has changed.
    for phases, database, autocommit in (
        ({AdminPhase.ROLES}, "postgres", False),
        ({AdminPhase.DATABASE}, "postgres", True),
        (
            {
                AdminPhase.HARDEN,
                AdminPhase.SCHEMAS,
                AdminPhase.MARKER,
                AdminPhase.DECOYS,
            },
            plan.database,
            False,
        ),
    ):
        print(
            "B6 setup: bootstrap " + ",".join(sorted(p.value for p in phases)),
            flush=True,
        )
        with psycopg.connect(**options, dbname=database, autocommit=autocommit) as conn:
            identity = conn.execute(
                "SELECT current_setting('server_version_num')::int, "
                "current_database(), session_user, current_user"
            ).fetchone()
            if not (
                170000 <= identity[0] < 180000
                and tuple(identity[1:]) == (database, options["user"], options["user"])
            ):
                raise RuntimeError("Unexpected bootstrap destination")
            logging_options = conn.execute(
                "SELECT current_setting('log_statement'), "
                "current_setting('log_parameter_max_length'), "
                "current_setting('log_parameter_max_length_on_error'), "
                "current_setting('log_min_error_statement'), "
                "current_setting('log_error_verbosity'), "
                "current_setting('log_min_duration_statement'), "
                "current_setting('log_min_duration_sample'), "
                "current_setting('log_transaction_sample_rate')"
            ).fetchone()
            if tuple(logging_options) != (
                "none",
                "0",
                "0",
                "panic",
                "terse",
                "-1",
                "-1",
                "0",
            ):
                raise RuntimeError("Unsafe PostgreSQL test logging")
            for step in plan.steps:
                if step.phase in phases:
                    statement, bindings = step._materialize()
                    conn.execute(statement, bindings)
    migrator = dict(
        run_id=run_id, username=plan.roles.migrator, password=admin["migrator_password"]
    )
    target = MigrationTarget(
        HOST,
        5432,
        plan.database,
        plan.roles.migrator,
        plan.roles.control_owner,
        run_id,
        secret.fixture_nonce,
    )
    migration_engine = engine(migrator)
    try:
        settings = MigrationSettings(
            SecretStr(connection_url(migrator).render_as_string(hide_password=False))
        )
        baseline = None
        for operation in (
            MigrationOperation.UPGRADE,
            MigrationOperation.CURRENT,
            MigrationOperation.CHECK,
            MigrationOperation.UPGRADE,
        ):
            print(f"B6 setup: Alembic {operation.value}", flush=True)
            with migration_engine.connect() as conn:
                run_migration(conn, settings, target, operation)
                observed = catalog_snapshot(conn)
                print("B6 setup: verify storage metadata", flush=True)
                storage = validate_identity_storage(conn)
                print("B6 storage metadata: " + json.dumps(storage), flush=True)
                if baseline is None:
                    baseline = observed
                elif observed != baseline:
                    raise RuntimeError(
                        "Migration inspection/repeat changed the catalog"
                    )
        # Administrator and migrator material never leaves setup. Run before
        # application/testing grants or API startup, on the inspected tmpfs DB.
        with psycopg.connect(**options, dbname=plan.database) as admin_connection:
            run_security_checks(admin_connection, migration_engine, settings, target)
        with migration_engine.connect() as conn:
            validate_catalog(conn)
            validate_identity_storage(conn)
    finally:
        migration_engine.dispose()
    with psycopg.connect(**options, dbname=plan.database) as conn:
        print("B6 setup: application/test grants", flush=True)
        for credentials, grants in (
            (application, "SELECT, INSERT"),
            (testing, "SELECT, INSERT, UPDATE, DELETE"),
        ):
            name = sql.Identifier(credentials["username"])
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER "
                    "NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(name, sql.Literal(credentials["password"]))
            )
            conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(plan.database), name
                )
            )
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA identity TO {}").format(name))
            conn.execute(
                sql.SQL(
                    "GRANT " + grants + " ON identity.users, identity.user_roles TO {}"
                ).format(name)
            )
        conn.execute(
            sql.SQL("GRANT DELETE ON identity.user_roles TO {}").format(
                sql.Identifier(application["username"])
            )
        )
        bootstrap_name = sql.Identifier(bootstrap["username"])
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(bootstrap_name, sql.Literal(bootstrap["password"]))
        )
        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(plan.database), bootstrap_name
            )
        )
        conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA identity TO {}").format(bootstrap_name)
        )
        conn.execute(
            sql.SQL("GRANT SELECT ON identity.users TO {}").format(bootstrap_name)
        )
        conn.execute(
            sql.SQL("GRANT SELECT, INSERT ON identity.user_roles TO {}").format(
                bootstrap_name
            )
        )
        conn.execute(
            sql.SQL("GRANT SELECT ON identity.alembic_version TO {}").format(
                sql.Identifier(testing["username"])
            )
        )
        # Read-only observation of disposable decoys for before/after assertions.
        # No foreign-schema privilege is granted to the application account.
        for schema in ("events", "sales"):
            conn.execute(
                sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                    sql.Identifier(schema), sql.Identifier(testing["username"])
                )
            )
            conn.execute(
                sql.SQL("GRANT SELECT ON {}.probe, {}.alembic_version TO {}").format(
                    sql.Identifier(schema),
                    sql.Identifier(schema),
                    sql.Identifier(testing["username"]),
                )
            )
    # Check least privileges using the account itself, before API starts.
    app_engine = engine(application)
    try:
        with app_engine.connect() as conn:
            check_server(conn, plan.database, application["username"])
            validate_application_privileges(conn)
    finally:
        app_engine.dispose()
    write_new(TESTING / "ready.json", json.dumps({"run_id": run_id}))
    print(
        "B6 setup: catalog, idempotence and application privileges checked", flush=True
    )


def validate_identity_storage(conn):
    """Catalog-only check on the already verified B6 migrator connection.

    Return fixed counters/booleans only, never arbitrary object names or owners.
    The shared classifier is also used by the coordinator's ownership policy.
    """
    tables = conn.execute(
        sa.text("""
        SELECT c.relname, c.relkind, c.relowner = r.oid AS owned, c.oid
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_catalog.pg_roles r ON r.rolname = current_user
        WHERE n.nspname = 'identity' AND c.relkind IN ('r', 'p')
        ORDER BY c.relname
        """)
    ).all()
    if {row[0] for row in tables} != {"users", "user_roles", "alembic_version"} or any(
        row[1] != "r" or row[2] is not True for row in tables
    ):
        raise RuntimeError("Unexpected Identity storage metadata")
    versions = conn.execute(
        sa.text("""
        SELECT n.nspname FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_catalog.pg_roles r ON r.oid = c.relowner
        WHERE r.rolname = current_user AND c.relname = 'alembic_version'
        ORDER BY n.nspname
        """)
    ).all()
    if versions != [("identity",)]:
        raise RuntimeError("Unexpected version table location")
    auxiliaries = conn.execute(sa.text(_IDENTITY_TOAST_AUXILIARIES_SQL)).all()
    own_foreign = conn.execute(
        sa.text("""
        SELECT c.oid FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_catalog.pg_roles r ON r.oid = c.relowner
        WHERE r.rolname = current_user AND n.nspname <> 'identity'
        """)
    ).all()
    if {row[0] for row in own_foreign} != {row[0] for row in auxiliaries}:
        raise RuntimeError("Unexpected foreign owned relation")
    expected_parents = {row[3] for row in tables if row[0] != "alembic_version"}
    for parent in expected_parents:
        if sorted(row[2] for row in auxiliaries if row[1] == parent) != ["i", "t"]:
            raise RuntimeError("Incomplete Identity TOAST metadata")
    return {
        "identity_tables": len(tables),
        "version_in_identity": True,
        "toast_tables": sum(row[2] == "t" for row in auxiliaries),
        "toast_indexes": sum(row[2] == "i" for row in auxiliaries),
        "unexpected_foreign_owned_relations": 0,
    }


def catalog_snapshot(conn):
    columns = conn.execute(
        sa.text("""
        SELECT c.relname, a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod),
               a.attnotnull, a.attcollation
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
        WHERE n.nspname = 'identity' AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY c.relname, a.attnum
    """)
    ).all()
    constraints = conn.execute(
        sa.text("""
        SELECT c.conname, pg_catalog.pg_get_constraintdef(c.oid)
        FROM pg_catalog.pg_constraint c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.connamespace
        WHERE n.nspname = 'identity' ORDER BY c.conname
    """)
    ).all()
    revision = conn.execute(
        sa.text("SELECT version_num FROM identity.alembic_version ORDER BY version_num")
    ).all()
    return (
        tuple(map(tuple, columns)),
        tuple(map(tuple, constraints)),
        tuple(map(tuple, revision)),
    )


def validate_catalog(conn):
    inspector = sa.inspect(conn)
    if set(inspector.get_table_names(schema="identity")) != {
        "users",
        "user_roles",
        "alembic_version",
    }:
        raise RuntimeError("Unexpected Identity tables")
    revision = (
        conn.execute(sa.text("SELECT version_num FROM identity.alembic_version"))
        .scalars()
        .all()
    )
    if revision != [REVISION]:
        raise RuntimeError("Unexpected Alembic revision")
    if inspector.get_pk_constraint("users", schema="identity")[
        "constrained_columns"
    ] != ["id"]:
        raise RuntimeError("Invalid user primary key")
    if inspector.get_pk_constraint("user_roles", schema="identity")[
        "constrained_columns"
    ] != ["user_id", "role"]:
        raise RuntimeError("Invalid role primary key")
    unique = inspector.get_unique_constraints("users", schema="identity")
    if not any(
        c["name"] == "uq_users_email" and c["column_names"] == ["email"] for c in unique
    ):
        raise RuntimeError("Invalid email uniqueness")
    foreign = inspector.get_foreign_keys("user_roles", schema="identity")
    if len(foreign) != 1 or not all(
        (
            foreign[0]["referred_schema"] == "identity",
            foreign[0]["referred_table"] == "users",
            foreign[0]["constrained_columns"] == ["user_id"],
            foreign[0]["referred_columns"] == ["id"],
            not foreign[0]["options"].get("ondelete"),
            not foreign[0]["options"].get("onupdate"),
        )
    ):
        raise RuntimeError("Invalid role foreign key")
    for table, name in (
        ("users", "ck_users_display_name_length"),
        ("user_roles", "ck_user_roles_role_allowed"),
    ):
        if name not in {
            c["name"] for c in inspector.get_check_constraints(table, schema="identity")
        }:
            raise RuntimeError("Missing Identity check")
        if any(c["nullable"] for c in inspector.get_columns(table, schema="identity")):
            raise RuntimeError("Unexpected nullable column")


def validate_application_privileges(conn):
    result = conn.execute(
        sa.text("""
        SELECT rolsuper OR rolcreatedb OR rolcreaterole
            OR rolreplication OR rolbypassrls
            OR has_database_privilege(current_database(), 'CREATE,TEMP')
            OR has_schema_privilege('identity', 'CREATE')
            OR has_table_privilege('identity.users', 'UPDATE,DELETE,TRUNCATE')
            OR has_table_privilege('identity.user_roles', 'UPDATE,TRUNCATE')
            OR NOT has_table_privilege('identity.user_roles', 'DELETE')
        FROM pg_roles WHERE rolname = current_user
    """)
    ).scalar_one()
    if result is not False:
        raise RuntimeError("Excessive application privileges")


@contextmanager
def persistence_context():
    private_logging()
    app = document(APPLICATION / "credentials.json")
    test = document(TESTING / "credentials.json")
    ready = document(TESTING / "ready.json")
    if not app["run_id"] == test["run_id"] == ready["run_id"]:
        raise RuntimeError("B6 run mismatch")
    database = Database(
        SecretStr(connection_url(app).render_as_string(hide_password=False))
    )
    test_engine = engine(test)
    try:
        with test_engine.connect() as conn:
            check_server(conn, connection_url(test).database, test["username"])
            validate_catalog(conn)
        yield PersistenceRuntime(
            database, sessionmaker(bind=test_engine, expire_on_commit=False)
        )
    finally:
        try:
            database.close()
        finally:
            test_engine.dispose()


class PersistenceRuntime:
    def __init__(self, database, sessions):
        self.unit_of_work = database.unit_of_work
        self.session_factory = sessions


def serve():
    import uvicorn

    from app.main import create_app

    private_logging()
    credentials = document(APPLICATION / "credentials.json")
    require_tmpfs(KEYS)
    settings = Settings(
        environment="test",
        database_url=SecretStr(
            connection_url(credentials).render_as_string(hide_password=False)
        ),
        jwt_private_key_path=str(KEYS / "private.pem"),
        jwt_jwks_path=str(KEYS / "jwks.json"),
        jwt_active_kid=f"b6-{credentials['run_id']}",
    )
    application = create_app(settings)
    # Fail startup rather than wait for the first login to discover invalid keys.
    application.state.auth_runtime.tokens()
    uvicorn.run(application, host="0.0.0.0", port=8001, access_log=False)


def health():
    from urllib.request import urlopen

    with urlopen("http://127.0.0.1:8001/health", timeout=3) as response:
        if response.status != 200:
            raise RuntimeError("Health failed")


def main():
    commands = {
        "prepare": prepare_and_hold,
        "prepared": prepared,
        "setup": setup,
        "serve": serve,
        "health": health,
    }
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in commands:
            raise ValueError()
        commands[sys.argv[1]]()
    except Exception as error:
        if type(error) is SecurityCheckError:
            print(json.dumps(error.diagnostic()), file=sys.stderr)
        if type(error) is OnlineMigrationError:
            print(json.dumps(error.safe_diagnostic()), file=sys.stderr)
        command = (
            sys.argv[1] if len(sys.argv) == 2 and sys.argv[1] in commands else "invalid"
        )
        print(
            f"B6 {command} failed ({type(error).__name__}); details suppressed",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
