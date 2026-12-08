from collections.abc import Iterable, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, select, tuple_, update
from sqlalchemy.orm import Session

from app.domain.idempotency import (
    IdempotencyOperation,
    IdempotencyRecord,
    IdempotencyResult,
)
from app.domain.inventory import SeatStatus, ZoneKind
from app.infrastructure.db.models.idempotency_key import IdempotencyKeyModel
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.reservation_item import ReservationItemModel
from app.infrastructure.db.models.seat import SeatModel
from app.infrastructure.db.models.zone import ZoneModel


class SqlAlchemyReservationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_idempotency_record(
        self,
        operation: IdempotencyOperation,
        customer_id: UUID,
        key: str,
    ) -> IdempotencyRecord | None:
        row = self.session.scalar(
            select(IdempotencyKeyModel).where(
                IdempotencyKeyModel.operation == operation.value,
                IdempotencyKeyModel.customer_id == customer_id,
                IdempotencyKeyModel.key == key,
            )
        )
        if row is None:
            return None
        return IdempotencyRecord(
            id=row.id,
            operation=IdempotencyOperation(row.operation),
            customer_id=row.customer_id,
            key=row.key,
            request_hash=row.request_hash,
            result=IdempotencyResult(row.result),
            response_status=row.response_status,
            response_body=row.response_body,
            created_at=row.created_at,
        )

    def add_idempotency_record(self, record: IdempotencyRecord) -> None:
        self.session.add(
            IdempotencyKeyModel(
                id=record.id,
                operation=record.operation.value,
                customer_id=record.customer_id,
                key=record.key,
                request_hash=record.request_hash,
                result=record.result.value,
                response_status=record.response_status,
                response_body=dict(record.response_body),
                created_at=record.created_at,
            )
        )

    def find_zones(
        self, event_id: UUID, zone_codes: Iterable[str]
    ) -> dict[str, ZoneModel]:
        codes = set(zone_codes)
        if not codes:
            return {}
        rows = self.session.scalars(
            select(ZoneModel).where(
                ZoneModel.event_id == event_id,
                ZoneModel.code.in_(codes),
            )
        ).all()
        return {zone.code: zone for zone in rows}

    def decrement_general_availability(
        self,
        zone_id: UUID,
        quantity: int,
        now: datetime,
    ) -> bool:
        result = self.session.execute(
            update(ZoneModel)
            .where(
                ZoneModel.id == zone_id,
                ZoneModel.kind == ZoneKind.GENERAL.value,
                ZoneModel.available.is_not(None),
                ZoneModel.available >= quantity,
            )
            .values(
                available=ZoneModel.available - quantity,
                updated_at=now,
            )
        )
        return result.rowcount == 1

    def lock_numbered_seats(
        self,
        event_id: UUID,
        requested: Iterable[tuple[str, str]],
    ) -> list[tuple[ZoneModel, SeatModel]]:
        pairs = list(requested)
        if not pairs:
            return []
        stmt = (
            select(ZoneModel, SeatModel)
            .join(
                SeatModel,
                and_(
                    SeatModel.zone_id == ZoneModel.id,
                    SeatModel.event_id == ZoneModel.event_id,
                ),
            )
            .where(
                ZoneModel.event_id == event_id,
                tuple_(ZoneModel.code, SeatModel.code).in_(pairs),
            )
            .order_by(ZoneModel.code.asc(), SeatModel.code.asc())
            .with_for_update(of=SeatModel)
        )
        return [(zone, seat) for zone, seat in self.session.execute(stmt).all()]

    def add_reservation(self, reservation: ReservationModel) -> None:
        self.session.add(reservation)

    def add_reservation_items(self, items: Sequence[ReservationItemModel]) -> None:
        self.session.add_all(items)

    def hold_seats(
        self,
        seats: Sequence[SeatModel],
        reservation_id: UUID,
        now: datetime,
    ) -> None:
        for seat in seats:
            seat.status = SeatStatus.HELD.value
            seat.reservation_id = reservation_id
            seat.updated_at = now
