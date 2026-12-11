"""Índice público, separado por identidad inmutable del encoder."""

from alembic import op

revision = "0001_catalog_vectors"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE assistant.catalog_vectors (
            event_id uuid NOT NULL,
            model text NOT NULL,
            revision text NOT NULL,
            embedding public.vector(384) NOT NULL,
            PRIMARY KEY (event_id, model, revision)
        )
    """)
    op.execute("""
        GRANT SELECT, INSERT, UPDATE, DELETE ON assistant.catalog_vectors
        TO assistant_runtime
    """)


def downgrade():
    op.execute("DROP TABLE assistant.catalog_vectors")
