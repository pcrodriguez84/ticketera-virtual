"""create reservations, purchases and tickets

Revision ID: 0002_reservations_purchases
Revises: 0001_inventory
Create Date: 2026-12-03 00:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_reservations_purchases"
down_revision = "0001_inventory"
branch_labels = None
depends_on = None


def _schema() -> str:
    return op.get_context().config.attributes.get("db_schema", "sales")


def upgrade() -> None:
    schema = _schema()
    op.create_table(
        "reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('HELD', 'EXPIRED', 'CONSUMED', 'CANCELLED')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            [f"{schema}.event_inventories.event_id"],
            name="fk_reservations_event_id_event_inventories",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_reservations"),
        sa.UniqueConstraint("id", "event_id", name="uq_reservations_id_event_id"),
        sa.UniqueConstraint(
            "id",
            "event_id",
            "customer_id",
            name="uq_reservations_id_event_id_customer_id",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_reservations_event_id_status_expires_at",
        "reservations",
        ["event_id", "status", "expires_at"],
        unique=False,
        schema=schema,
    )
    op.create_index(
        "ix_reservations_customer_id_created_at",
        "reservations",
        ["customer_id", "created_at"],
        unique=False,
        schema=schema,
    )

    op.add_column(
        "seats",
        sa.Column("reservation_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema=schema,
    )
    op.create_check_constraint(
        "held_reservation_consistent",
        "seats",
        "(status = 'HELD' AND reservation_id IS NOT NULL) "
        "OR (status <> 'HELD' AND reservation_id IS NULL)",
        schema=schema,
    )
    op.create_foreign_key(
        "fk_seats_reservation_id_reservations",
        "seats",
        "reservations",
        ["reservation_id", "event_id"],
        ["id", "event_id"],
        source_schema=schema,
        referent_schema=schema,
    )

    op.create_table(
        "reservation_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reservation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("zone_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seat_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(seat_id IS NULL AND quantity IS NOT NULL AND quantity >= 1) "
            "OR (seat_id IS NOT NULL AND quantity IS NULL)",
            name="quantity_or_seat",
        ),
        sa.ForeignKeyConstraint(
            ["reservation_id", "event_id"],
            [f"{schema}.reservations.id", f"{schema}.reservations.event_id"],
            name="fk_reservation_items_reservation_id_reservations",
        ),
        sa.ForeignKeyConstraint(
            ["zone_id", "event_id"],
            [f"{schema}.zones.id", f"{schema}.zones.event_id"],
            name="fk_reservation_items_zone_id_zones",
        ),
        sa.ForeignKeyConstraint(
            ["seat_id", "zone_id"],
            [f"{schema}.seats.id", f"{schema}.seats.zone_id"],
            name="fk_reservation_items_seat_id_seats",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_reservation_items"),
        schema=schema,
    )
    op.create_index(
        "ix_reservation_items_reservation_id",
        "reservation_items",
        ["reservation_id"],
        unique=False,
        schema=schema,
    )
    op.create_index(
        "uq_reservation_items_reservation_id_seat_id",
        "reservation_items",
        ["reservation_id", "seat_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("seat_id IS NOT NULL"),
    )

    op.create_table(
        "purchases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reservation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status = 'CONFIRMED'", name="status_confirmed"),
        sa.ForeignKeyConstraint(
            ["reservation_id", "event_id", "customer_id"],
            [
                f"{schema}.reservations.id",
                f"{schema}.reservations.event_id",
                f"{schema}.reservations.customer_id",
            ],
            name="fk_purchases_reservation_id_reservations",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_purchases"),
        sa.UniqueConstraint("reservation_id", name="uq_purchases_reservation_id"),
        sa.UniqueConstraint("id", "event_id", name="uq_purchases_id_event_id"),
        schema=schema,
    )
    op.create_index(
        "ix_purchases_customer_id_created_at",
        "purchases",
        ["customer_id", "created_at"],
        unique=False,
        schema=schema,
    )

    op.create_table(
        "tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("purchase_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("zone_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seat_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("seat_code", sa.String(length=30), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(seat_id IS NULL AND seat_code IS NULL) "
            "OR (seat_id IS NOT NULL AND seat_code IS NOT NULL)",
            name="seat_consistency",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_id", "event_id"],
            [f"{schema}.purchases.id", f"{schema}.purchases.event_id"],
            name="fk_tickets_purchase_id_purchases",
        ),
        sa.ForeignKeyConstraint(
            ["zone_id", "event_id"],
            [f"{schema}.zones.id", f"{schema}.zones.event_id"],
            name="fk_tickets_zone_id_zones",
        ),
        sa.ForeignKeyConstraint(
            ["seat_id", "seat_code", "zone_id"],
            [
                f"{schema}.seats.id",
                f"{schema}.seats.code",
                f"{schema}.seats.zone_id",
            ],
            name="fk_tickets_seat_id_seat_code_seats",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tickets"),
        schema=schema,
    )
    op.create_index(
        "ix_tickets_purchase_id",
        "tickets",
        ["purchase_id"],
        unique=False,
        schema=schema,
    )
    op.create_index(
        "uq_tickets_purchase_id_seat_id",
        "tickets",
        ["purchase_id", "seat_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("seat_id IS NOT NULL"),
    )


def downgrade() -> None:
    schema = _schema()
    op.drop_index("uq_tickets_purchase_id_seat_id", table_name="tickets", schema=schema)
    op.drop_index("ix_tickets_purchase_id", table_name="tickets", schema=schema)
    op.drop_table("tickets", schema=schema)
    op.drop_index(
        "ix_purchases_customer_id_created_at",
        table_name="purchases",
        schema=schema,
    )
    op.drop_table("purchases", schema=schema)
    op.drop_index(
        "uq_reservation_items_reservation_id_seat_id",
        table_name="reservation_items",
        schema=schema,
    )
    op.drop_index(
        "ix_reservation_items_reservation_id",
        table_name="reservation_items",
        schema=schema,
    )
    op.drop_table("reservation_items", schema=schema)
    op.drop_constraint(
        "fk_seats_reservation_id_reservations",
        "seats",
        type_="foreignkey",
        schema=schema,
    )
    op.drop_constraint(
        "held_reservation_consistent",
        "seats",
        type_="check",
        schema=schema,
    )
    op.drop_column("seats", "reservation_id", schema=schema)
    op.drop_index(
        "ix_reservations_customer_id_created_at",
        table_name="reservations",
        schema=schema,
    )
    op.drop_index(
        "ix_reservations_event_id_status_expires_at",
        table_name="reservations",
        schema=schema,
    )
    op.drop_table("reservations", schema=schema)
