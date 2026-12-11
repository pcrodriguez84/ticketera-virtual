import os

import psycopg
from alembic import context
from sqlalchemy import create_engine

engine = create_engine(
    "postgresql+psycopg://",
    creator=lambda: psycopg.connect(os.environ["ASSISTANT_MIGRATION_URL"]),
)
with engine.connect() as connection:
    context.configure(connection=connection, version_table_schema="assistant")
    with context.begin_transaction():
        context.run_migrations()
