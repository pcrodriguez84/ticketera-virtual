"""Replay de C sobre la cadena completa en el PG17 privado de A."""

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from test_c3_actions import flow as flow
from test_c3_actions import system as system
from test_c3_actions import (
    test_invalid_receipt_recovered_in_new_process as test_process_replay,
)
from test_c3_actions import (
    test_timeout_after_commit_restart_and_double_confirmation as test_concurrent_replay,
)
from test_storage_cpu import database as database

__all__ = ["test_process_replay", "test_concurrent_replay"]


@pytest.fixture(scope="module")
def databases(database):
    with psycopg.connect(database, user="admin", autocommit=True) as conn:
        conn.execute("CREATE DATABASE i2_sales")
    socket = conninfo_to_dict(database)["host"]
    # URLs de la fixture C3, no DSN de despliegue. El clúster entero es temporal.
    return tuple(
        f"postgresql://admin@/{db}?host={socket}" for db in ("postgres", "i2_sales")
    )


def test_head_and_isolation(database):
    with psycopg.connect(database, user="assistant_migrator") as migrator:
        assert migrator.execute(
            "SELECT version_num FROM assistant.alembic_version"
        ).fetchall() == [("0003_private_actions",)]
        assert migrator.execute(
            "SELECT extnamespace::regnamespace::text FROM pg_extension "
            "WHERE extname='vector'"
        ).fetchone() == ("public",)
    for role in ("assistant_runtime", "assistant_migrator"):
        with psycopg.connect(database, user=role, autocommit=True) as conn:
            for schema in ("identity", "events", "sales"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(f"SELECT * FROM {schema}.private_data")
            assert not conn.execute(
                "SELECT has_database_privilege(current_database(), 'TEMP')"
            ).fetchone()[0]
    with psycopg.connect(database, autocommit=True) as runtime:
        for stmt in (
            "DELETE FROM assistant.actions",
            "UPDATE assistant.actions SET sales_key=id",
            "UPDATE assistant.actions SET body=draft",
            "DELETE FROM assistant.alembic_version",
            "CREATE TABLE assistant.other (id int)",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                runtime.execute(stmt)
