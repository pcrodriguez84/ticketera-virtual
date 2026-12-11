"""Metadatos públicos de sincronización y último barrido válido."""

from alembic import op

revision = "0002_catalog_sync"
down_revision = "0001_catalog_vectors"


def upgrade():
    op.execute("""ALTER TABLE assistant.catalog_vectors
        ADD COLUMN source_version integer CHECK (source_version > 0),
        ADD COLUMN text_hash text,
        ADD COLUMN public_text text""")
    op.execute("""CREATE TABLE assistant.catalog_sync (
        singleton boolean PRIMARY KEY CHECK (singleton),
        model text NOT NULL, revision text NOT NULL,
        synced_at timestamptz NOT NULL, row_count integer NOT NULL
    )""")
    op.execute("""GRANT SELECT, INSERT, UPDATE ON assistant.catalog_sync
        TO assistant_runtime""")


def downgrade():
    op.execute("DROP TABLE assistant.catalog_sync")
    op.execute("""ALTER TABLE assistant.catalog_vectors
        DROP COLUMN public_text, DROP COLUMN text_hash, DROP COLUMN source_version""")
