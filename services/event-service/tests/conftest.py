import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

BASE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _admin_database_url() -> str:
    url = os.getenv("EVENT_SERVICE_TEST_ADMIN_DATABASE_URL")
    if url:
        return url
    user = os.getenv("POSTGRES_USER", "ticketera")
    password = os.getenv("POSTGRES_PASSWORD", "ticketera_dev")
    host = os.getenv("POSTGRES_HOST", "postgres")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "ticketera")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"


@pytest.fixture(scope="session")
def migrated_database() -> dict:
    admin_url = _admin_database_url()
    admin_url_obj = make_url(admin_url)
    test_db = f"event_service_test_{uuid4().hex[:12]}"
    schema = "events"

    admin_engine = create_engine(
        admin_url_obj.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{test_db}"'))
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"PostgreSQL test database unavailable: {exc}")
    finally:
        admin_engine.dispose()

    test_url = admin_url_obj.set(database=test_db).render_as_string(hide_password=False)
    os.environ["EVENT_SERVICE_DATABASE_URL"] = test_url
    get_settings.cache_clear()

    alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(test_url)
    yield {
        "database_url": test_url,
        "schema": schema,
        "database": test_db,
        "engine": engine,
    }
    engine.dispose()

    os.environ.pop("EVENT_SERVICE_DATABASE_URL", None)
    get_settings.cache_clear()
    admin_engine = create_engine(
        admin_url_obj.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = :db AND pid <> pg_backend_pid()
                    """
                ),
                {"db": test_db},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db}"'))
    finally:
        admin_engine.dispose()


@pytest.fixture
def db_session(migrated_database):
    engine = create_engine(migrated_database["database_url"])
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
