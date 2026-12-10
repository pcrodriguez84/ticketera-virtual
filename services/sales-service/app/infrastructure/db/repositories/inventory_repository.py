from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.domain.inventory import (
    InventoryConflictError,
    InventoryValidationError,
    SeatStatus,
    ZoneDraft,
    ZoneKind,
)
from app.infrastructure.db.models.event_inventory import EventInventoryModel
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.seat import SeatModel
from app.infrastructure.db.models.zone import ZoneModel


class SqlAlchemyInventoryRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def replace_inventory(
        self,
        event_id: UUID,
        zones: Sequence[ZoneDraft],
        *,
        now: datetime | None = None,
        seat_batch_size: int = 1000,
    ) -> EventInventoryModel:
        self._validate(zones)
        if seat_batch_size < 1:
            raise ValueError("seat_batch_size must be >= 1")
        timestamp = now or datetime.now(UTC)

        inventory = self._lock_or_create_inventory(event_id, timestamp)
        reservation_count = self.session.scalar(
            select(func.count())
            .select_from(ReservationModel)
            .where(ReservationModel.event_id == event_id)
        )
        if reservation_count:
            raise InventoryConflictError(
                "inventory cannot be replaced after reservations exist"
            )

        self.session.execute(delete(SeatModel).where(SeatModel.event_id == event_id))
        self.session.execute(delete(ZoneModel).where(ZoneModel.event_id == event_id))
        inventory.updated_at = timestamp

        zones_with_seats: list[tuple[ZoneModel, tuple[str, ...]]] = []
        for zone_draft in zones:
            zone_kind = ZoneKind(zone_draft.kind)
            zone = ZoneModel(
                id=uuid4(),
                event_id=event_id,
                code=zone_draft.code,
                name=zone_draft.name,
                kind=zone_kind.value,
                capacity=zone_draft.capacity,
                available=(
                    zone_draft.capacity if zone_kind is ZoneKind.GENERAL else None
                ),
                created_at=timestamp,
                updated_at=timestamp,
            )
            self.session.add(zone)
            zones_with_seats.append((zone, zone_draft.seats))

        self.session.flush()

        seat_rows = [
            {
                "id": uuid4(),
                "event_id": event_id,
                "zone_id": zone.id,
                "code": seat_code,
                "status": SeatStatus.AVAILABLE.value,
                "reservation_id": None,
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            for zone, seat_codes in zones_with_seats
            for seat_code in seat_codes
        ]
        for start in range(0, len(seat_rows), seat_batch_size):
            batch = seat_rows[start : start + seat_batch_size]
            self.session.execute(pg_insert(SeatModel), batch)

        self.session.flush()
        self.session.refresh(inventory)
        return inventory

    def get_inventory(self, event_id: UUID) -> EventInventoryModel | None:
        return self.session.get(EventInventoryModel, event_id)

    def _lock_inventory(
        self, event_id: UUID, *, key_share: bool
    ) -> EventInventoryModel | None:
        stmt = (
            select(EventInventoryModel)
            .where(EventInventoryModel.event_id == event_id)
            .with_for_update(key_share=key_share)
        )
        return self.session.scalar(stmt)

    def lock_inventory_for_update(self, event_id: UUID) -> EventInventoryModel | None:
        return self._lock_inventory(event_id, key_share=False)

    def lock_inventory_for_reservation(
        self, event_id: UUID
    ) -> EventInventoryModel | None:
        return self._lock_inventory(event_id, key_share=True)

    def list_zones(self, event_id: UUID) -> list[ZoneModel]:
        stmt = (
            select(ZoneModel)
            .where(ZoneModel.event_id == event_id)
            .order_by(ZoneModel.code.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_zones_with_seat_counts(
        self, event_id: UUID
    ) -> list[tuple[ZoneModel, int]]:
        stmt = (
            select(ZoneModel, func.count(SeatModel.id))
            .outerjoin(
                SeatModel,
                and_(
                    SeatModel.event_id == ZoneModel.event_id,
                    SeatModel.zone_id == ZoneModel.id,
                ),
            )
            .where(ZoneModel.event_id == event_id)
            .group_by(ZoneModel.id)
            .order_by(ZoneModel.code.asc())
        )
        return [
            (zone, int(seat_count))
            for zone, seat_count in self.session.execute(stmt).all()
        ]

    def list_seats(self, event_id: UUID) -> list[SeatModel]:
        stmt = (
            select(SeatModel)
            .where(SeatModel.event_id == event_id)
            .order_by(SeatModel.zone_id.asc(), SeatModel.code.asc())
        )
        return list(self.session.scalars(stmt).all())

    def list_available_seats(self, event_id: UUID) -> list[SeatModel]:
        stmt = (
            select(SeatModel)
            .where(
                SeatModel.event_id == event_id,
                SeatModel.status == SeatStatus.AVAILABLE.value,
            )
            .order_by(SeatModel.zone_id.asc(), SeatModel.code.asc())
        )
        return list(self.session.scalars(stmt).all())

    def _lock_or_create_inventory(
        self, event_id: UUID, timestamp: datetime
    ) -> EventInventoryModel:
        self.session.execute(
            pg_insert(EventInventoryModel)
            .values(
                event_id=event_id,
                created_at=timestamp,
                updated_at=timestamp,
            )
            .on_conflict_do_nothing(index_elements=["event_id"])
        )
        inventory = self.lock_inventory_for_update(event_id)
        if inventory is None:
            raise RuntimeError("event inventory could not be locked")
        return inventory

    @staticmethod
    def _validate(zones: Sequence[ZoneDraft]) -> None:
        if not zones:
            raise InventoryValidationError("inventory must contain at least one zone")

        seen_zone_codes: set[str] = set()
        for zone in zones:
            _validate_text(zone.code, "zone code", max_length=50)
            _validate_text(zone.name, "zone name", max_length=120)
            if zone.code in seen_zone_codes:
                raise InventoryValidationError(f"duplicate zone code: {zone.code}")
            seen_zone_codes.add(zone.code)

            if not isinstance(zone.capacity, int) or zone.capacity < 1:
                raise InventoryValidationError(
                    f"zone {zone.code} capacity must be >= 1"
                )

            try:
                kind = ZoneKind(zone.kind)
            except ValueError as exc:
                raise InventoryValidationError(
                    f"zone {zone.code} has invalid kind: {zone.kind}"
                ) from exc

            if kind is ZoneKind.GENERAL:
                if zone.seats:
                    raise InventoryValidationError(
                        f"GENERAL zone {zone.code} must not define seats"
                    )
                continue

            if len(zone.seats) != zone.capacity:
                raise InventoryValidationError(
                    f"NUMBERED zone {zone.code} must have exactly {zone.capacity} seats"
                )

            seen_seat_codes: set[str] = set()
            for seat_code in zone.seats:
                _validate_text(seat_code, "seat code", max_length=30)
                if seat_code in seen_seat_codes:
                    raise InventoryValidationError(
                        f"duplicate seat code in zone {zone.code}: {seat_code}"
                    )
                seen_seat_codes.add(seat_code)


def _validate_text(value: str, field: str, *, max_length: int) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InventoryValidationError(f"{field} must not be empty")
    if len(value) > max_length:
        raise InventoryValidationError(
            f"{field} must be at most {max_length} characters"
        )
