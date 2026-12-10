"""create event inbox and published event projection

Revision ID: 0004_event_inbox
Revises: 0003_idempotency_keys
Create Date: 2026-12-09 00:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_event_inbox"
down_revision = "0003_idempotency_keys"
branch_labels = None
depends_on = None


def _schema() -> str:
    return op.get_context().config.attributes.get("db_schema", "sales")


def upgrade() -> None:
    schema = _schema()
    op.create_table(
        "published_events",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("venue", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.PrimaryKeyConstraint("event_id", name="pk_published_events"),
        schema=schema,
    )
    op.create_table(
        "inbox_messages",
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.PrimaryKeyConstraint("message_id", name="pk_inbox_messages"),
        schema=schema,
    )


def downgrade() -> None:
    schema = _schema()
    op.drop_table("inbox_messages", schema=schema)
    op.drop_table("published_events", schema=schema)
