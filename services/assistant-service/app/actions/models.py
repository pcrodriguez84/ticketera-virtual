"""Independent metadata: coordination attaches this table to A's Alembic chain."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData(schema="assistant")
actions = Table(
    "actions",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("subject", String(36), nullable=False),
    Column("operation", String(16), nullable=False),
    Column("body", Text, nullable=False),
    Column("sales_key", String(36), nullable=False, unique=True),
    Column("draft", JSONB, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("state", String(16), nullable=False),
    Column("dispatch_count", Integer, nullable=False, server_default="0"),
    Column("claim", String(36)),
    Column("lease_until", DateTime(timezone=True)),
    Column("receipt", JSONB),
    Column("result_status", String(3)),
    UniqueConstraint("subject", "id", name="uq_actions_subject_id"),
    CheckConstraint(
        "operation IN ('reserve', 'purchase')", name="ck_actions_operation"
    ),
    CheckConstraint("dispatch_count >= 0", name="ck_actions_dispatch_count"),
    CheckConstraint(
        "state IN ('PREPARED', 'DISPATCHING', 'UNKNOWN', 'SUCCEEDED', 'REJECTED')",
        name="ck_actions_state",
    ),
)
