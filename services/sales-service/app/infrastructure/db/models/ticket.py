from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.infrastructure.db.base import Base

SCHEMA = get_settings().db_schema


class TicketModel(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint(
            "(seat_id IS NULL AND seat_code IS NULL) "
            "OR (seat_id IS NOT NULL AND seat_code IS NOT NULL)",
            name="seat_consistency",
        ),
        ForeignKeyConstraint(
            ["purchase_id", "event_id"],
            [f"{SCHEMA}.purchases.id", f"{SCHEMA}.purchases.event_id"],
            name="fk_tickets_purchase_id_purchases",
        ),
        ForeignKeyConstraint(
            ["zone_id", "event_id"],
            [f"{SCHEMA}.zones.id", f"{SCHEMA}.zones.event_id"],
            name="fk_tickets_zone_id_zones",
        ),
        ForeignKeyConstraint(
            ["seat_id", "seat_code", "zone_id"],
            [
                f"{SCHEMA}.seats.id",
                f"{SCHEMA}.seats.code",
                f"{SCHEMA}.seats.zone_id",
            ],
            name="fk_tickets_seat_id_seat_code_seats",
        ),
        Index("ix_tickets_purchase_id", "purchase_id"),
        Index(
            "uq_tickets_purchase_id_seat_id",
            "purchase_id",
            "seat_id",
            unique=True,
            postgresql_where=text("seat_id IS NOT NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    purchase_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    event_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    zone_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    seat_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    seat_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
