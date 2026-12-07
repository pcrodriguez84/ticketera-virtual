"""create idempotency keys table

Revision ID: 0003_idempotency_keys
Revises: 0002_reservations_purchases
Create Date: 2026-12-03 00:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_idempotency_keys"
down_revision = "0002_reservations_purchases"
branch_labels = None
depends_on = None


def _schema() -> str:
    return op.get_context().config.attributes.get("db_schema", "sales")


def upgrade() -> None:
    schema = _schema()
    op.create_table(
        "idempotency_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(length=32), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("result", sa.String(length=40), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column(
            "response_body",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "operation IN ('RESERVATION_CREATE', 'PURCHASE_CREATE')",
            name="operation_valid",
        ),
        sa.CheckConstraint(
            "(operation = 'RESERVATION_CREATE' "
            "AND result = 'RESERVATION_CREATED' AND response_status = 201) "
            "OR (operation = 'PURCHASE_CREATE' "
            "AND ((result = 'PURCHASE_CONFIRMED' AND response_status = 201) "
            "OR (result IN ('PAYMENT_DECLINED', 'RESERVATION_EXPIRED', "
            "'RESERVATION_NOT_HELD') AND response_status = 409)))",
            name="result_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_idempotency_keys"),
        sa.UniqueConstraint(
            "operation",
            "customer_id",
            "key",
            name="uq_idempotency_keys_operation_customer_id_key",
        ),
        schema=schema,
    )


def downgrade() -> None:
    op.drop_table("idempotency_keys", schema=_schema())
