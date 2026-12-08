"""Create Identity tables; schema bootstrap belongs to the Alembic environment.

Revision ID: 0001_create_identity_tables
Revises: None
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_create_identity_tables"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.Text(collation="C"), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 120",
            name=op.f("ck_users_display_name_length"),
        ),
        schema="identity",
    )
    op.create_table(
        "user_roles",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(collation="C"), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "role", name="pk_user_roles"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity.users.id"],
            name="fk_user_roles_user_id_users",
        ),
        sa.CheckConstraint(
            "role IN ('ADMIN', 'EVENT_OWNER', 'CUSTOMER')",
            name=op.f("ck_user_roles_role_allowed"),
        ),
        schema="identity",
    )


def downgrade() -> None:
    op.drop_table("user_roles", schema="identity")
    op.drop_table("users", schema="identity")
