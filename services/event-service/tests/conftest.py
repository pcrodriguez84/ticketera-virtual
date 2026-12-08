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
    pytest.skip("Explicit EVENT_SERVICE_TEST_ADMIN_DATABASE_URL required; no fallback")


@pytest.fixture(scope="session")
def migrated_database(request) -> dict:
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

    def drop_test_db():
        try:
            with admin_engine.connect() as conn:
                conn.execute(text(f'DROP DATABASE "{test_db}" WITH (FORCE)'))
                assert not conn.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname=:db"), {"db": test_db}
                )
        finally:
            admin_engine.dispose()

    request.addfinalizer(drop_test_db)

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
