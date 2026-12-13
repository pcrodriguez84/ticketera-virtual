"""Add keyset history index without changing sale transactions."""

from alembic import op

revision = "0005_purchase_history"
down_revision = "0004_event_inbox"
branch_labels = None
depends_on = None


def upgrade():
    schema = op.get_context().config.attributes.get("db_schema", "sales")
    op.create_index(
        "ix_purchases_history",
        "purchases",
        ["customer_id", "created_at", "id"],
        schema=schema,
    )


def downgrade():
    schema = op.get_context().config.attributes.get("db_schema", "sales")
    op.drop_index("ix_purchases_history", table_name="purchases", schema=schema)
