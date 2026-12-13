import runpy
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.actions.models import actions
from sqlalchemy import inspect


def test_inactive_migration_template_upgrade_and_downgrade(repository):
    path = (
        Path(__file__).resolve().parents[1] / "migrations/actions_revision.py.template"
    )
    migration = runpy.run_path(str(path))
    with repository.engine.begin() as conn:
        actions.drop(conn)
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
            assert inspect(conn).has_table("actions", schema="assistant")
            migration["downgrade"]()
            assert not inspect(conn).has_table("actions", schema="assistant")
