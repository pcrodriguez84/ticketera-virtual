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


class SeatModel(Base):
    __tablename__ = "seats"
    __table_args__ = (
        CheckConstraint(
            "status IN ('AVAILABLE', 'HELD', 'SOLD')",
            name="status_valid",
        ),
        CheckConstraint(
            "(status = 'HELD' AND reservation_id IS NOT NULL) "
            "OR (status <> 'HELD' AND reservation_id IS NULL)",
            name="held_reservation_consistent",
        ),
        UniqueConstraint("zone_id", "code", name="uq_seats_zone_id_code"),
        UniqueConstraint("id", "zone_id", name="uq_seats_id_zone_id"),
        UniqueConstraint("id", "code", "zone_id", name="uq_seats_id_code_zone_id"),
        ForeignKeyConstraint(
            ["zone_id", "event_id"],
            [f"{SCHEMA}.zones.id", f"{SCHEMA}.zones.event_id"],
            name="fk_seats_zone_id_zones",
        ),
        ForeignKeyConstraint(
            ["reservation_id", "event_id"],
            [f"{SCHEMA}.reservations.id", f"{SCHEMA}.reservations.event_id"],
            name="fk_seats_reservation_id_reservations",
        ),
        Index("ix_seats_event_id_status", "event_id", "status"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    event_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    zone_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reservation_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
