from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, select, tuple_, update
from sqlalchemy.orm import Session

from app.domain.idempotency import (
    IdempotencyOperation,
    IdempotencyRecord,
    IdempotencyResult,
)
from app.domain.inventory import SeatStatus, ZoneKind
from app.domain.reservation import ReservationStatus
from app.infrastructure.db.models.idempotency_key import IdempotencyKeyModel
from app.infrastructure.db.models.purchase import PurchaseModel
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.reservation_item import ReservationItemModel
from app.infrastructure.db.models.seat import SeatModel
from app.infrastructure.db.models.ticket import TicketModel
from app.infrastructure.db.models.zone import ZoneModel


@dataclass(frozen=True, slots=True)
class ReservationItemDetail:
    zone_id: UUID
    zone_code: str
    seat_id: UUID | None
    seat_code: str | None
    quantity: int | None


class SqlAlchemyPurchaseRepository:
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

    def get_reservation_state(
        self,
        reservation_id: UUID,
    ) -> tuple[ReservationModel, bool] | None:
        row = self.session.execute(
            select(
                ReservationModel,
                ReservationModel.expires_at <= func.clock_timestamp(),
            )
            .where(ReservationModel.id == reservation_id)
            .execution_options(populate_existing=True)
        ).first()
        if row is None:
            return None
        return row[0], bool(row[1])

    def lock_expired_reservations(self, limit: int) -> list[ReservationModel]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        stmt = (
            select(ReservationModel)
            .where(
                ReservationModel.status == ReservationStatus.HELD.value,
                ReservationModel.expires_at <= func.clock_timestamp(),
            )
            .order_by(
                ReservationModel.expires_at.asc(),
                ReservationModel.id.asc(),
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(self.session.scalars(stmt).all())

    def mark_reservation_expired(self, reservation_id: UUID) -> bool:
        result = self.session.execute(
            update(ReservationModel)
            .where(
                ReservationModel.id == reservation_id,
                ReservationModel.status == ReservationStatus.HELD.value,
                ReservationModel.expires_at <= func.clock_timestamp(),
            )
            .values(
                status=ReservationStatus.EXPIRED.value,
                updated_at=func.clock_timestamp(),
            )
            .returning(ReservationModel.id)
        )
        return result.scalar_one_or_none() is not None

    def transition_held_reservation(
        self,
        reservation_id: UUID,
        customer_id: UUID,
        target_status: str,
    ) -> bool:
        result = self.session.execute(
            update(ReservationModel)
            .where(
                ReservationModel.id == reservation_id,
                ReservationModel.customer_id == customer_id,
                ReservationModel.status == "HELD",
                ReservationModel.expires_at > func.clock_timestamp(),
            )
            .values(
                status=target_status,
                updated_at=func.clock_timestamp(),
            )
            .returning(ReservationModel.id)
        )
        return result.scalar_one_or_none() is not None

    def list_reservation_item_details(
        self,
        reservation_id: UUID,
    ) -> list[ReservationItemDetail]:
        stmt = (
            select(ReservationItemModel, ZoneModel.code, SeatModel.code)
            .join(
                ZoneModel,
                and_(
                    ZoneModel.id == ReservationItemModel.zone_id,
                    ZoneModel.event_id == ReservationItemModel.event_id,
                ),
            )
            .outerjoin(
                SeatModel,
                and_(
                    SeatModel.id == ReservationItemModel.seat_id,
                    SeatModel.zone_id == ReservationItemModel.zone_id,
                ),
            )
            .where(ReservationItemModel.reservation_id == reservation_id)
            .order_by(
                ReservationItemModel.created_at.asc(),
                ReservationItemModel.id.asc(),
            )
        )
        return [
            ReservationItemDetail(
                zone_id=item.zone_id,
                zone_code=zone_code,
                seat_id=item.seat_id,
                seat_code=seat_code,
                quantity=item.quantity,
            )
            for item, zone_code, seat_code in self.session.execute(stmt).all()
        ]

    def release_general_availability(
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
                ZoneModel.available + quantity <= ZoneModel.capacity,
            )
            .values(
                available=ZoneModel.available + quantity,
                updated_at=now,
            )
        )
        return result.rowcount == 1

    def mark_held_seats_sold(self, reservation_id: UUID, now: datetime) -> int:
        result = self.session.execute(
            update(SeatModel)
            .where(
                SeatModel.reservation_id == reservation_id,
                SeatModel.status == SeatStatus.HELD.value,
            )
            .values(
                status=SeatStatus.SOLD.value,
                reservation_id=None,
                updated_at=now,
            )
        )
        return result.rowcount or 0

    def release_held_seats(self, reservation_id: UUID, now: datetime) -> int:
        result = self.session.execute(
            update(SeatModel)
            .where(
                SeatModel.reservation_id == reservation_id,
                SeatModel.status == SeatStatus.HELD.value,
            )
            .values(
                status=SeatStatus.AVAILABLE.value,
                reservation_id=None,
                updated_at=now,
            )
        )
        return result.rowcount or 0

    def add_purchase(self, purchase: PurchaseModel) -> None:
        self.session.add(purchase)

    def add_tickets(self, tickets: Sequence[TicketModel]) -> None:
        self.session.add_all(tickets)

    def get_purchase(self, purchase_id: UUID) -> PurchaseModel | None:
        return self.session.get(PurchaseModel, purchase_id)

    def list_owned(
        self,
        subject: UUID,
        limit: int,
        after: tuple[datetime, UUID] | None = None,
    ) -> list[PurchaseModel]:
        query = select(PurchaseModel).where(PurchaseModel.customer_id == subject)
        if after is not None:
            query = query.where(
                tuple_(PurchaseModel.created_at, PurchaseModel.id) < tuple_(*after)
            )
        return list(
            self.session.scalars(
                query.order_by(
                    PurchaseModel.created_at.desc(), PurchaseModel.id.desc()
                ).limit(limit)
            ).all()
        )

    def page_tickets(
        self,
        purchase_ids: Sequence[UUID],
    ) -> dict[UUID, list[tuple[TicketModel, str]]]:
        if not purchase_ids:
            return {}
        rows = self.session.execute(
            select(TicketModel, ZoneModel.code)
            .join(
                ZoneModel,
                and_(
                    ZoneModel.id == TicketModel.zone_id,
                    ZoneModel.event_id == TicketModel.event_id,
                ),
            )
            .where(TicketModel.purchase_id.in_(purchase_ids))
            .order_by(TicketModel.created_at, TicketModel.id)
        ).all()
        grouped = {identifier: [] for identifier in purchase_ids}
        for ticket, code in rows:
            grouped[ticket.purchase_id].append((ticket, code))
        return grouped

    def get_tickets_with_zone_codes(
        self,
        purchase_id: UUID,
    ) -> list[tuple[TicketModel, str]]:
        stmt = (
            select(TicketModel, ZoneModel.code)
            .join(
                ZoneModel,
                and_(
                    ZoneModel.id == TicketModel.zone_id,
                    ZoneModel.event_id == TicketModel.event_id,
                ),
            )
            .where(TicketModel.purchase_id == purchase_id)
            .order_by(TicketModel.created_at.asc(), TicketModel.id.asc())
        )
        rows = self.session.execute(stmt).all()
        return [(ticket, zone_code) for ticket, zone_code in rows]
