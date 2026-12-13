import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from app.actions.models import metadata
from app.actions.repository import ActionRepository
from app.tools.contracts import Contracts
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.fixture
def contracts():
    return Contracts(Path(__file__).resolve().parents[3] / "docs/api")


@pytest.fixture
def fixtures():
    path = (
        Path(__file__).resolve().parents[3] / "docs/api/assistant-tools/fixtures.yaml"
    )
    return yaml.safe_load(path.read_text())


@pytest.fixture
def ctx():
    return SimpleNamespace(
        subject="50000000-0000-4000-8000-000000000001",
        roles={"CUSTOMER"},
        bearer="test-only",
        correlationId="test-c",
    )


@pytest.fixture
def repository():
    url = os.environ.get("ASSISTANT_TEST_ADMIN_DATABASE_URL")
    if not url:
        pytest.skip("Explicit ASSISTANT_TEST_ADMIN_DATABASE_URL required; no fallback")
    base = make_url(url)
    name = "assistant_test_" + uuid4().hex[:12]
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    engine = None
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        engine = create_engine(base.set(database=name))
        with engine.begin() as conn:
            conn.execute(text("CREATE SCHEMA assistant"))
            metadata.create_all(conn)
        yield ActionRepository(engine)
    finally:
        if engine:
            engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            assert (
                conn.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname=:name"),
                    {"name": name},
                )
                is None
            )
        admin.dispose()
