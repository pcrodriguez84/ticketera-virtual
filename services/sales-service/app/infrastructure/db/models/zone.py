from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.infrastructure.db.base import Base

SCHEMA = get_settings().db_schema


class ZoneModel(Base):
    __tablename__ = "zones"
    __table_args__ = (
        CheckConstraint("capacity >= 1", name="capacity_positive"),
        CheckConstraint("kind IN ('GENERAL', 'NUMBERED')", name="kind_valid"),
        CheckConstraint(
            "(kind = 'GENERAL' AND available IS NOT NULL "
            "AND available >= 0 AND available <= capacity) "
            "OR (kind = 'NUMBERED' AND available IS NULL)",
            name="available_matches_kind",
        ),
        UniqueConstraint("event_id", "code", name="uq_zones_event_id_code"),
        UniqueConstraint("id", "event_id", name="uq_zones_id_event_id"),
        ForeignKeyConstraint(
            ["event_id"],
            [f"{SCHEMA}.event_inventories.event_id"],
            name="fk_zones_event_id_event_inventories",
        ),
        Index("ix_zones_event_id", "event_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    event_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    available: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
