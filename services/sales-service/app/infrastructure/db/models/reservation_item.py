from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.infrastructure.db.base import Base

SCHEMA = get_settings().db_schema


class ReservationItemModel(Base):
    __tablename__ = "reservation_items"
    __table_args__ = (
        CheckConstraint(
            "(seat_id IS NULL AND quantity IS NOT NULL AND quantity >= 1) "
            "OR (seat_id IS NOT NULL AND quantity IS NULL)",
            name="quantity_or_seat",
        ),
        ForeignKeyConstraint(
            ["reservation_id", "event_id"],
            [f"{SCHEMA}.reservations.id", f"{SCHEMA}.reservations.event_id"],
            name="fk_reservation_items_reservation_id_reservations",
        ),
        ForeignKeyConstraint(
            ["zone_id", "event_id"],
            [f"{SCHEMA}.zones.id", f"{SCHEMA}.zones.event_id"],
            name="fk_reservation_items_zone_id_zones",
        ),
        ForeignKeyConstraint(
            ["seat_id", "zone_id"],
            [f"{SCHEMA}.seats.id", f"{SCHEMA}.seats.zone_id"],
            name="fk_reservation_items_seat_id_seats",
        ),
        Index("ix_reservation_items_reservation_id", "reservation_id"),
        Index(
            "uq_reservation_items_reservation_id_seat_id",
            "reservation_id",
            "seat_id",
            unique=True,
            postgresql_where=text("seat_id IS NOT NULL"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    reservation_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    event_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    zone_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    seat_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
