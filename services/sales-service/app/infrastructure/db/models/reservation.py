from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.infrastructure.db.base import Base

SCHEMA = get_settings().db_schema


class ReservationModel(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('HELD', 'EXPIRED', 'CONSUMED', 'CANCELLED')",
            name="status_valid",
        ),
        UniqueConstraint("id", "event_id", name="uq_reservations_id_event_id"),
        UniqueConstraint(
            "id",
            "event_id",
            "customer_id",
            name="uq_reservations_id_event_id_customer_id",
        ),
        ForeignKeyConstraint(
            ["event_id"],
            [f"{SCHEMA}.event_inventories.event_id"],
            name="fk_reservations_event_id_event_inventories",
        ),
        Index(
            "ix_reservations_event_id_status_expires_at",
            "event_id",
            "status",
            "expires_at",
        ),
        Index(
            "ix_reservations_customer_id_created_at",
            "customer_id",
            "created_at",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    event_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
