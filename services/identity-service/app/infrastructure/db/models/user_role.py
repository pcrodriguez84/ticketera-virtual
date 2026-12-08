from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, column
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.user import Role
from app.infrastructure.db.base import Base

if TYPE_CHECKING:
    from app.infrastructure.db.models.user import UserModel


class UserRoleModel(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        CheckConstraint(
            column("role").in_([role.value for role in Role]), name="role_allowed"
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("identity.users.id"),
        primary_key=True,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(
        Text(collation="C"), primary_key=True, nullable=False
    )

    user: Mapped[UserModel] = relationship(
        back_populates="roles", lazy="raise", cascade="save-update, merge"
    )
