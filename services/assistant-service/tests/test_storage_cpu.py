"""Integración A2: jamás acepta un DSN externo. Ver bitácora para prerrequisitos."""

import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from app.bootstrap import create_app

SERVICE = Path(__file__).resolve().parents[1]


@contextmanager
def private_pg(bin_dir, root):
    data = root / "data"
    subprocess.run(
        [bin_dir / "initdb", "-D", data, "-U", "admin", "-E", "UTF8", "-A", "trust"],
        check=True,
    )
    ctl = [bin_dir / "pg_ctl", "-D", data, "-w"]
    subprocess.run(
        [*ctl, "-l", root / "pg.log", "-o", f"-h '' -k {root}", "start"], check=True
    )
    try:
        yield make_conninfo(host=str(root), port=5432, dbname="postgres")
    finally:
        subprocess.run([*ctl, "-m", "immediate", "stop"], check=True)


@pytest.fixture(scope="module")
def database():
    if "ASSISTANT_TEST_PG_BIN" not in os.environ:
        pytest.skip("Requiere binarios PG17 con pgvector para initdb temporal")
    with (
        TemporaryDirectory() as tmp,
        private_pg(Path(os.environ["ASSISTANT_TEST_PG_BIN"]), Path(tmp)) as dsn,
    ):
        with psycopg.connect(dsn, user="admin") as admin:
            assert admin.info.server_version // 10000 == 17
            admin.execute("REVOKE ALL ON DATABASE postgres FROM PUBLIC")
            admin.execute((SERVICE / "migrations/provision.sql").read_text())
            for schema in ["identity", "events", "sales"]:
                admin.execute(f"CREATE SCHEMA {schema}")
                admin.execute(f"CREATE TABLE {schema}.private_data(id int)")
        env = dict(
            os.environ,
            ASSISTANT_MIGRATION_URL=make_conninfo(dsn, user="assistant_migrator"),
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=SERVICE,
            env=env,
            check=True,
        )
        yield make_conninfo(dsn, user="assistant_runtime")


def test_runtime_privileges(database):
    with psycopg.connect(database, autocommit=True) as conn:
        for schema in ["identity", "events", "sales"]:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"SELECT * FROM {schema}.private_data")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE assistant.unwanted(id int)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM assistant.alembic_version")


def test_real_cpu_vectors_persist_and_rank_offline(database, monkeypatch):
    if "ASSISTANT_MODEL_CACHE_DIR" not in os.environ:
        pytest.skip("Requiere snapshot precargado")
    monkeypatch.setenv("ASSISTANT_DATABASE_URL", database)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    app = create_app()
    encode = app.state.encoder.encode
    query = encode("I want to hear a piano concert")
    music = encode("Concierto de piano clásico")
    sports = encode("Partido de fútbol en el estadio")
    assert len(query) == len(music) == len(sports) == 384
    concert, football = uuid4(), uuid4()
    with app.state.open_index() as index:
        index.put(concert, sports)
        index.put(football, sports)
        index.put(concert, music)
    with app.state.open_index() as index:
        matches = index.nearest(query, limit=3)
        assert [match.event_id for match in matches] == [concert, football]
        assert matches[0].similarity > matches[1].similarity
        with pytest.raises(ValueError):
            index.put(concert, (1.0,))
