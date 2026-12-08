"""create inventory tables

Revision ID: 0001_inventory
Revises:
Create Date: 2026-12-03 00:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_inventory"
down_revision = None
branch_labels = None
depends_on = None


def _schema() -> str:
    return op.get_context().config.attributes.get("db_schema", "sales")


def upgrade() -> None:
    schema = _schema()
    op.execute(sa.schema.CreateSchema(schema, if_not_exists=True))
    op.create_table(
        "event_inventories",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("event_id", name="pk_event_inventories"),
        schema=schema,
    )
    op.create_table(
        "zones",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("available", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("capacity >= 1", name="capacity_positive"),
        sa.CheckConstraint("kind IN ('GENERAL', 'NUMBERED')", name="kind_valid"),
        sa.CheckConstraint(
            "(kind = 'GENERAL' AND available IS NOT NULL "
            "AND available >= 0 AND available <= capacity) "
            "OR (kind = 'NUMBERED' AND available IS NULL)",
            name="available_matches_kind",
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            [f"{schema}.event_inventories.event_id"],
            name="fk_zones_event_id_event_inventories",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_zones"),
        sa.UniqueConstraint("event_id", "code", name="uq_zones_event_id_code"),
        sa.UniqueConstraint("id", "event_id", name="uq_zones_id_event_id"),
        schema=schema,
    )
    op.create_index(
        "ix_zones_event_id", "zones", ["event_id"], unique=False, schema=schema
    )
    op.create_table(
        "seats",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("zone_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('AVAILABLE', 'HELD', 'SOLD')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["zone_id", "event_id"],
            [f"{schema}.zones.id", f"{schema}.zones.event_id"],
            name="fk_seats_zone_id_zones",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_seats"),
        sa.UniqueConstraint("zone_id", "code", name="uq_seats_zone_id_code"),
        sa.UniqueConstraint("id", "zone_id", name="uq_seats_id_zone_id"),
        sa.UniqueConstraint("id", "code", "zone_id", name="uq_seats_id_code_zone_id"),
        schema=schema,
    )
    op.create_index(
        "ix_seats_event_id_status",
        "seats",
        ["event_id", "status"],
        unique=False,
        schema=schema,
    )


def downgrade() -> None:
    schema = _schema()
    op.drop_index("ix_seats_event_id_status", table_name="seats", schema=schema)
    op.drop_table("seats", schema=schema)
    op.drop_index("ix_zones_event_id", table_name="zones", schema=schema)
    op.drop_table("zones", schema=schema)
    op.drop_table("event_inventories", schema=schema)
