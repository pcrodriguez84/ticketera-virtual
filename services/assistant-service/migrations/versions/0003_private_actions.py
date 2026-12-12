"""Private immutable proposals and durable Sales dispatch state."""

from alembic import op

revision = "0003_private_actions"
down_revision = "0002_catalog_sync"


def upgrade():
    op.execute("""CREATE TABLE assistant.actions (
        id uuid PRIMARY KEY, subject uuid NOT NULL,
        operation text NOT NULL CHECK (operation IN ('reserve','purchase')),
        sales_key uuid NOT NULL UNIQUE, body jsonb NOT NULL, draft jsonb NOT NULL,
        conditions jsonb NOT NULL, expires_at timestamptz NOT NULL,
        phase text NOT NULL DEFAULT 'prepared'
            CHECK (phase IN ('prepared','sending','terminal')),
        status integer, result jsonb,
        CHECK ((phase = 'terminal') = (result IS NOT NULL)),
        CHECK ((phase = 'terminal') = (status IS NOT NULL))
    )""")
    op.execute("""CREATE INDEX actions_held ON assistant.actions
        (subject, (result->>'id')) WHERE operation='reserve' AND status=200""")
    op.execute("""GRANT SELECT, INSERT, UPDATE (phase, status, result)
        ON assistant.actions TO assistant_runtime""")


def downgrade():
    op.execute("DROP TABLE assistant.actions")
