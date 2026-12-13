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


class PurchaseModel(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        CheckConstraint("status = 'CONFIRMED'", name="status_confirmed"),
        UniqueConstraint("reservation_id", name="uq_purchases_reservation_id"),
        UniqueConstraint("id", "event_id", name="uq_purchases_id_event_id"),
        ForeignKeyConstraint(
            ["reservation_id", "event_id", "customer_id"],
            [
                f"{SCHEMA}.reservations.id",
                f"{SCHEMA}.reservations.event_id",
                f"{SCHEMA}.reservations.customer_id",
            ],
            name="fk_purchases_reservation_id_reservations",
        ),
        Index("ix_purchases_customer_id_created_at", "customer_id", "created_at"),
        Index("ix_purchases_history", "customer_id", "created_at", "id"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    reservation_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    event_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
