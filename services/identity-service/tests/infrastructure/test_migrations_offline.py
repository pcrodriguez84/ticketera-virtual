import io
import socket
from pathlib import Path

import psycopg
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.operations import ops
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.infrastructure.db.base import Base
from app.infrastructure.db.migration_config import (
    MigrationConfigurationError,
    MigrationSettings,
)
from app.infrastructure.db.migration_scope import (
    include_name,
    include_object,
    process_revision_directives,
    validate_metadata,
    validate_operations,
)

ROOT = Path(__file__).resolve().parents[2]
REVISION = "0001_create_identity_tables"


@pytest.fixture(autouse=True)
def forbid_connections(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline migration test attempted engine construction or network")

    monkeypatch.setattr(sa, "create_engine", forbidden)
    monkeypatch.setattr(sa, "engine_from_config", forbidden)
    monkeypatch.setattr(sa.engine.Engine, "connect", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)


def config():
    return Config(str(ROOT / "alembic.ini"), output_buffer=io.StringIO())


def render(*, downgrade=False):
    cfg = config()
    if downgrade:
        command.downgrade(cfg, f"{REVISION}:base", sql=True)
    else:
        command.upgrade(cfg, "head", sql=True)
    return cfg.output_buffer.getvalue()


def test_history_and_heads():
    script = ScriptDirectory.from_config(config())
    assert script.get_heads() == [REVISION]
    revisions = list(script.walk_revisions())
    assert len(revisions) == 1
    assert revisions[0].down_revision is None
    assert revisions[0].dependencies is None
    command.heads(config())
    command.history(config())


def test_upgrade_sql_order_versioning_and_transaction(monkeypatch):
    monkeypatch.delenv("IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL", raising=False)
    sql = render()
    ordered = [
        "BEGIN;",
        "CREATE SCHEMA IF NOT EXISTS identity;",
        "CREATE TABLE identity.alembic_version",
        "CREATE TABLE identity.users",
        "CREATE TABLE identity.user_roles",
        "INSERT INTO identity.alembic_version",
        "COMMIT;",
    ]
    positions = [sql.index(fragment) for fragment in ordered]
    assert positions == sorted(positions)
    assert sql.count("COMMIT;") == sql.count("BEGIN;") == 1
    assert "events." not in sql and "sales." not in sql and "public." not in sql
    assert "CASCADE" not in sql and "DROP " not in sql
    assert "DEFAULT" not in sql


def test_downgrade_sql_preserves_schema_and_version_table():
    sql = render(downgrade=True)
    assert (
        sql.index("DROP TABLE identity.user_roles;")
        < sql.index("DROP TABLE identity.users;")
        < sql.index("DELETE FROM identity.alembic_version")
    )
    assert "DROP SCHEMA" not in sql and "CASCADE" not in sql
    assert "DROP TABLE identity.alembic_version" not in sql
    assert "CREATE " not in sql
    assert sql.count("DROP TABLE") == 2
    assert sql.count("BEGIN;") == sql.count("COMMIT;") == 1


def test_frozen_revision_matches_b2_metadata(monkeypatch):
    revision = ScriptDirectory.from_config(config()).get_revision(REVISION).module
    historical = sa.MetaData()

    def capture(name, *items, **kwargs):
        return sa.Table(name, historical, *items, **kwargs)

    monkeypatch.setattr(revision.op, "create_table", capture)
    monkeypatch.setattr(revision.op, "f", sa.sql.elements.conv)
    revision.upgrade()
    validate_metadata(Base.metadata)
    assert set(historical.tables) == set(Base.metadata.tables)
    dialect = postgresql.dialect()
    for key, table in historical.tables.items():
        model = Base.metadata.tables[key]
        assert list(table.columns.keys()) == list(model.columns.keys())
        for column in table.columns:
            expected = model.columns[column.name]
            assert column.type.compile(dialect) == expected.type.compile(dialect)
            assert column.nullable == expected.nullable
            assert column.default is column.server_default is None
            assert getattr(column.type, "collation", None) == getattr(
                expected.type, "collation", None
            )
        assert {c.name for c in table.constraints} == {
            c.name for c in model.constraints
        }

        # Constraint ordering differs; every column/constraint DDL line must match.
        def ddl_lines(value):
            ddl = str(CreateTable(value).compile(dialect=dialect))
            return sorted(line.strip().rstrip(",") for line in ddl.splitlines())

        assert ddl_lines(table) == ddl_lines(model)
        for fk in table.foreign_keys:
            assert fk.target_fullname == "identity.users.id"
            assert fk.ondelete is fk.onupdate is None


@pytest.mark.parametrize("schema", [None, "public", "events", "sales", "identity"])
def test_filters(schema):
    allowed = schema == "identity"
    assert include_name(schema, "schema", {}) == allowed
    for name in ("users", "user_roles", "alembic_version", "unexpected"):
        expected = allowed and name in {"users", "user_roles"}
        assert include_name(name, "table", {"schema_name": schema}) == expected
        table = sa.Table(
            name, sa.MetaData(), sa.Column("id", sa.Integer), schema=schema
        )
        assert include_object(table, name, "table", True, None) == expected
        assert include_object(table.c.id, "id", "column", True, None) == expected


def test_metadata_rejects_extra_tables_and_foreign_references():
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.Integer), schema="identity")
    sa.Table(
        "user_roles",
        metadata,
        sa.Column("id", sa.Integer, sa.ForeignKey("sales.users.id")),
        schema="identity",
    )
    with pytest.raises(ValueError, match="Foreign key"):
        validate_metadata(metadata)
    sa.Table("extra", metadata, schema="identity")
    with pytest.raises(ValueError, match="metadata"):
        validate_metadata(metadata)


@pytest.mark.parametrize(
    "operation",
    [
        ops.DropTableOp("users", schema="identity"),
        ops.DropColumnOp("users", "email", schema="identity"),
        ops.CreateTableOp("events", [], schema="events"),
        ops.CreateTableOp("users", [], schema="public"),
        ops.CreateTableOp("unexpected", [], schema="identity"),
        ops.ExecuteSQLOp("DROP SCHEMA sales CASCADE"),
        ops.ModifyTableOps("users", [], schema="identity"),
    ],
)
def test_autogeneration_rejects_outside_or_destructive_operations(operation):
    script = ops.MigrationScript(
        None, ops.UpgradeOps([operation]), ops.DowngradeOps([])
    )
    with pytest.raises(ValueError):
        process_revision_directives(None, None, [script])


def test_autogeneration_validates_reverse_and_foreign_keys():
    safe = ops.CreateTableOp("users", [sa.Column("id", sa.Integer)], schema="identity")
    script = ops.MigrationScript(
        None,
        ops.UpgradeOps([safe]),
        ops.DowngradeOps([ops.DropTableOp("users", schema="identity")]),
    )
    process_revision_directives(None, None, [script])
    script.downgrade_ops.ops.append(ops.DropTableOp("orders", schema="sales"))
    with pytest.raises(ValueError):
        process_revision_directives(None, None, [script])
    for items in (
        [sa.Column("id", sa.Integer, sa.ForeignKey("sales.users.id"))],
        [sa.Column("id", sa.Integer), sa.ForeignKeyConstraint(["id"], ["events.x.id"])],
    ):
        with pytest.raises(ValueError, match="Foreign key"):
            validate_operations(
                ops.UpgradeOps([ops.CreateTableOp("users", items, schema="identity")])
            )


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "secret-invalid",
        "sqlite:///test.db",
        "postgresql://user:secret@localhost/test",
        "postgresql+psycopg://user:secret@localhost/test?host=shared",
    ],
)
def test_configuration_rejects_missing_invalid_or_implicit_destinations(
    monkeypatch, value
):
    monkeypatch.setenv("DATABASE_URL", "postgresql://shared/ignored")
    monkeypatch.setenv("POSTGRES_DB", "shared")
    monkeypatch.delenv("IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL", raising=False)
    if value is not None:
        monkeypatch.setenv("IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL", value)
    with pytest.raises(MigrationConfigurationError) as error:
        MigrationSettings.from_environment()
    assert "secret" not in str(error.value)
    assert error.value.__cause__ is None


def test_secret_configuration_is_unused_offline(monkeypatch):
    secret = "synthetic-only-password"
    monkeypatch.setenv(
        "IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL",
        f"postgresql+psycopg://test:{secret}@discardable:5432/identity_test",
    )
    settings = MigrationSettings.from_environment()
    assert settings.validated_url().drivername == "postgresql+psycopg"
    assert secret not in repr(settings)
    assert secret not in render()
    with pytest.raises(RuntimeError, match="Online migrations disabled") as error:
        command.upgrade(config(), "head")
    assert secret not in str(error.value)


@pytest.mark.parametrize("operation", ["upgrade", "downgrade", "current", "check"])
@pytest.mark.parametrize(
    "attributes", [{}, {"connection": object()}, {"authorized": True}]
)
def test_online_cli_rejects_url_and_external_attributes(operation, attributes):
    cfg = config()
    cfg.set_main_option(
        "sqlalchemy.url", "postgresql+psycopg://test:synthetic-only@shared/forbidden"
    )
    cfg.attributes.update(attributes)
    args = {"upgrade": ("head",), "downgrade": ("base",)}.get(operation, ())
    with pytest.raises(RuntimeError, match="Online migrations disabled"):
        getattr(command, operation)(cfg, *args)


def test_offline_does_not_consult_online_authorization(monkeypatch):
    from app.infrastructure.db import migration_online

    def forbidden(*args, **kwargs):
        pytest.fail("Offline SQL consulted online authorization")

    monkeypatch.setattr(migration_online, "authorize_environment", forbidden)
    assert "CREATE TABLE identity.users" in render()
    assert "DROP TABLE identity.users" in render(downgrade=True)


def test_import_and_health_do_not_run_migrations(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Application invoked Alembic")

    monkeypatch.setattr(command, "upgrade", forbidden)
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200


def test_revision_has_no_application_imports():
    import ast

    path = ROOT / "migrations/versions/0001_create_identity_tables.py"
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert not node.module.startswith("app")
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("app") for alias in node.names)


def test_template_is_renderable():
    from mako.template import Template

    output = Template(filename=str(ROOT / "migrations/script.py.mako")).render(
        message="test",
        up_revision="test",
        down_revision=None,
        comma=lambda value: value or "",
        branch_labels=None,
        depends_on=None,
        imports="",
        upgrades="pass",
        downgrades="pass",
    )
    compile(output, "revision", "exec")
