from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.domain.email import normalize_and_validate_email
from app.infrastructure.db.base import Base

if TYPE_CHECKING:
    from app.infrastructure.db.models.user_role import UserRoleModel


class UserModel(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email"),
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 120",
            name="display_name_length",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, nullable=False
    )
    email: Mapped[str] = mapped_column(Text(collation="C"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    roles: Mapped[list[UserRoleModel]] = relationship(
        back_populates="user", lazy="raise", cascade="save-update, merge"
    )

    @validates("email")
    def _validate_email(self, key: str, value: str) -> str:
        # Attribute assignment only: direct SQL/bulk writes can bypass this.
        # Application validation remains necessary when persistence is added.
        return normalize_and_validate_email(value)
