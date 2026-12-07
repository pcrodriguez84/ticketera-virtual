import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import (
    ServicePrincipal,
    get_current_service,
    get_db_session,
)
from app.core.config import get_settings
from app.main import app

BASE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _admin_database_url() -> str:
    url = os.getenv("SALES_SERVICE_TEST_ADMIN_DATABASE_URL")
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
    test_db = f"sales_service_test_{uuid4().hex[:12]}"
    schema = "sales"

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
    os.environ["SALES_SERVICE_DATABASE_URL"] = test_url
    get_settings.cache_clear()

    alembic_cfg = _alembic_config(test_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(test_url)
    yield {
        "database_url": test_url,
        "admin_database_url": admin_url,
        "schema": schema,
        "database": test_db,
        "engine": engine,
    }
    engine.dispose()

    os.environ.pop("SALES_SERVICE_DATABASE_URL", None)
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
def alembic_config(migrated_database) -> Config:
    return _alembic_config(migrated_database["database_url"])


@pytest.fixture
def db_session(migrated_database) -> Session:
    engine = create_engine(migrated_database["database_url"])
    session_factory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def db_client(migrated_database):
    engine = migrated_database["engine"]
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db_session():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_db_session, None)


@pytest.fixture
def service_auth():
    def override(
        subject: str = "event-service",
        roles: set[str] | None = None,
    ) -> None:
        service_roles = set(roles) if roles is not None else {"SERVICE"}

        def override_service():
            return ServicePrincipal(
                subject=subject,
                roles=service_roles,
                audience="ticketera-internal",
            )

        app.dependency_overrides[get_current_service] = override_service

    yield override
    app.dependency_overrides.pop(get_current_service, None)


def _alembic_config(database_url: str) -> Config:
    alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return alembic_cfg
