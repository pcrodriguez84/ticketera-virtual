from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings

BASE_DIR = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "event_inventories",
    "zones",
    "seats",
    "reservations",
    "reservation_items",
    "purchases",
    "tickets",
    "idempotency_keys",
}


def _alembic_config(database_url: str) -> Config:
    alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return alembic_cfg


def test_upgrade_creates_expected_tables_in_sales_schema(migrated_database):
    with migrated_database["engine"].connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = :schema
                """
            ),
            {"schema": migrated_database["schema"]},
        ).scalars()

    assert EXPECTED_TABLES <= set(rows)


def test_downgrade_base_keeps_schema_and_alembic_version(
    alembic_config, migrated_database
):
    engine = create_engine(migrated_database["database_url"])
    try:
        command.downgrade(alembic_config, "base")

        with engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT to_regclass('sales.event_inventories')"))
                is None
            )
            assert (
                connection.scalar(text("SELECT to_regclass('sales.alembic_version')"))
                is not None
            )
            assert (
                connection.scalar(text("SELECT to_regnamespace('sales')")) is not None
            )
            version_count = connection.scalar(
                text("SELECT count(*) FROM sales.alembic_version")
            )
            assert version_count == 0
    finally:
        command.upgrade(alembic_config, "head")
        engine.dispose()


def test_migrations_use_configured_schema(migrated_database, monkeypatch):
    admin_url = make_url(migrated_database["admin_database_url"])
    test_db = f"sales_schema_test_{uuid4().hex[:12]}"
    schema = f"sales_custom_{uuid4().hex[:8]}"

    admin_engine = create_engine(
        admin_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{test_db}"'))
    finally:
        admin_engine.dispose()

    test_url = admin_url.set(database=test_db).render_as_string(hide_password=False)
    try:
        monkeypatch.setenv("SALES_SERVICE_DATABASE_URL", test_url)
        monkeypatch.setenv("SALES_SERVICE_DB_SCHEMA", schema)
        get_settings.cache_clear()

        command.upgrade(_alembic_config(test_url), "head")

        engine = create_engine(test_url)
        try:
            with engine.connect() as connection:
                assert (
                    connection.scalar(
                        text("SELECT to_regnamespace(:name)"), {"name": "sales"}
                    )
                    is None
                )
                for table in EXPECTED_TABLES | {"alembic_version"}:
                    assert (
                        connection.scalar(
                            text("SELECT to_regclass(:name)"),
                            {"name": f"{schema}.{table}"},
                        )
                        is not None
                    )
        finally:
            engine.dispose()
    finally:
        get_settings.cache_clear()
        admin_engine = create_engine(
            admin_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
        )
        try:
            with admin_engine.connect() as connection:
                connection.execute(
                    text(
                        """
                        SELECT pg_terminate_backend(pid)
                        FROM pg_stat_activity
                        WHERE datname = :db AND pid <> pg_backend_pid()
                        """
                    ),
                    {"db": test_db},
                )
                connection.execute(text(f'DROP DATABASE IF EXISTS "{test_db}"'))
        finally:
            admin_engine.dispose()
