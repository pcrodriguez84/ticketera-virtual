"""create outbox messages table

Revision ID: 0002_create_outbox_messages
Revises: 0001_create_events
Create Date: 2026-11-22 00:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_create_outbox_messages"
down_revision = "0001_create_events"
branch_labels = None
depends_on = None

SCHEMA = "events"


def upgrade() -> None:
    op.create_table(
        "outbox_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("aggregate_version", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=128), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_outbox_messages"),
        sa.UniqueConstraint(
            "aggregate_id",
            "event_type",
            "aggregate_version",
            name="uq_outbox_aggregate_event_version",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_outbox_status_available_at_created_at",
        "outbox_messages",
        ["status", "available_at", "created_at"],
        unique=False,
        schema=SCHEMA,
    )
    op.create_index(
        "ix_outbox_aggregate_id_created_at",
        "outbox_messages",
        ["aggregate_id", "created_at"],
        unique=False,
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_outbox_aggregate_id_created_at",
        table_name="outbox_messages",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_outbox_status_available_at_created_at",
        table_name="outbox_messages",
        schema=SCHEMA,
    )
    op.drop_table("outbox_messages", schema=SCHEMA)
