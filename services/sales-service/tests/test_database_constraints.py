from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.models.event_inventory import EventInventoryModel
from app.infrastructure.db.models.idempotency_key import IdempotencyKeyModel
from app.infrastructure.db.models.purchase import PurchaseModel
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.reservation_item import ReservationItemModel
from app.infrastructure.db.models.seat import SeatModel
from app.infrastructure.db.models.ticket import TicketModel
from app.infrastructure.db.models.zone import ZoneModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _create_inventory(session, event_id: UUID, zones: list[ZoneDraft]) -> None:
    SqlAlchemyInventoryRepository(session).replace_inventory(event_id, zones)


def _create_reservation(session, event_id: UUID, customer_id: UUID) -> ReservationModel:
    now = _now()
    reservation = ReservationModel(
        id=uuid4(),
        event_id=event_id,
        customer_id=customer_id,
        status="HELD",
        expires_at=now + timedelta(seconds=600),
        created_at=now,
        updated_at=now,
    )
    session.add(reservation)
    session.commit()
    return reservation


def _create_purchase(
    session,
    *,
    reservation_id: UUID,
    event_id: UUID,
    customer_id: UUID,
) -> PurchaseModel:
    purchase = PurchaseModel(
        id=uuid4(),
        reservation_id=reservation_id,
        event_id=event_id,
        customer_id=customer_id,
        status="CONFIRMED",
        created_at=_now(),
    )
    session.add(purchase)
    session.commit()
    return purchase


def test_general_zone_available_must_stay_within_capacity(db_session):
    event_id = uuid4()
    now = _now()
    db_session.add(
        EventInventoryModel(event_id=event_id, created_at=now, updated_at=now)
    )
    db_session.flush()
    db_session.add(
        ZoneModel(
            id=uuid4(),
            event_id=event_id,
            code="G",
            name="General",
            kind="GENERAL",
            capacity=2,
            available=3,
            created_at=now,
            updated_at=now,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_numbered_zone_available_must_be_null(db_session):
    event_id = uuid4()
    now = _now()
    db_session.add(
        EventInventoryModel(event_id=event_id, created_at=now, updated_at=now)
    )
    db_session.flush()
    db_session.add(
        ZoneModel(
            id=uuid4(),
            event_id=event_id,
            code="N",
            name="Numerada",
            kind="NUMBERED",
            capacity=2,
            available=0,
            created_at=now,
            updated_at=now,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_seat_cannot_reference_zone_from_another_event(db_session):
    event_a = uuid4()
    event_b = uuid4()
    _create_inventory(
        db_session,
        event_a,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            )
        ],
    )
    _create_inventory(
        db_session,
        event_b,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            )
        ],
    )
    zone_a = SqlAlchemyInventoryRepository(db_session).list_zones(event_a)[0]
    now = _now()
    db_session.add(
        SeatModel(
            id=uuid4(),
            event_id=event_b,
            zone_id=zone_a.id,
            code="X",
            status="AVAILABLE",
            reservation_id=None,
            created_at=now,
            updated_at=now,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_held_seat_requires_reservation_reference(db_session):
    event_id = uuid4()
    _create_inventory(
        db_session,
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            )
        ],
    )
    zone = SqlAlchemyInventoryRepository(db_session).list_zones(event_id)[0]
    now = _now()
    db_session.add(
        SeatModel(
            id=uuid4(),
            event_id=event_id,
            zone_id=zone.id,
            code="X",
            status="HELD",
            reservation_id=None,
            created_at=now,
            updated_at=now,
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_purchase_must_match_reservation_customer(db_session):
    event_id = uuid4()
    customer_id = uuid4()
    other_customer_id = uuid4()
    _create_inventory(
        db_session,
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=2)],
    )
    reservation = _create_reservation(db_session, event_id, customer_id)
    db_session.add(
        PurchaseModel(
            id=uuid4(),
            reservation_id=reservation.id,
            event_id=event_id,
            customer_id=other_customer_id,
            status="CONFIRMED",
            created_at=_now(),
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_reservation_item_cannot_repeat_seat_in_same_reservation(db_session):
    event_id = uuid4()
    customer_id = uuid4()
    _create_inventory(
        db_session,
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            )
        ],
    )
    zone = SqlAlchemyInventoryRepository(db_session).list_zones(event_id)[0]
    seat = SqlAlchemyInventoryRepository(db_session).list_seats(event_id)[0]
    reservation = _create_reservation(db_session, event_id, customer_id)
    now = _now()

    for _ in range(2):
        db_session.add(
            ReservationItemModel(
                id=uuid4(),
                reservation_id=reservation.id,
                event_id=event_id,
                zone_id=zone.id,
                seat_id=seat.id,
                quantity=None,
                created_at=now,
            )
        )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_ticket_cannot_repeat_seat_in_same_purchase(db_session):
    event_id = uuid4()
    customer_id = uuid4()
    _create_inventory(
        db_session,
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            )
        ],
    )
    zone = SqlAlchemyInventoryRepository(db_session).list_zones(event_id)[0]
    seat = SqlAlchemyInventoryRepository(db_session).list_seats(event_id)[0]
    reservation = _create_reservation(db_session, event_id, customer_id)
    purchase = _create_purchase(
        db_session,
        reservation_id=reservation.id,
        event_id=event_id,
        customer_id=customer_id,
    )

    for _ in range(2):
        db_session.add(
            TicketModel(
                id=uuid4(),
                purchase_id=purchase.id,
                event_id=event_id,
                zone_id=zone.id,
                seat_id=seat.id,
                seat_code=seat.code,
                created_at=_now(),
            )
        )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_ticket_seat_code_must_match_seat(db_session):
    event_id = uuid4()
    customer_id = uuid4()
    _create_inventory(
        db_session,
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            )
        ],
    )
    zone = SqlAlchemyInventoryRepository(db_session).list_zones(event_id)[0]
    seat = SqlAlchemyInventoryRepository(db_session).list_seats(event_id)[0]
    reservation = _create_reservation(db_session, event_id, customer_id)
    purchase = _create_purchase(
        db_session,
        reservation_id=reservation.id,
        event_id=event_id,
        customer_id=customer_id,
    )
    db_session.add(
        TicketModel(
            id=uuid4(),
            purchase_id=purchase.id,
            event_id=event_id,
            zone_id=zone.id,
            seat_id=seat.id,
            seat_code="OTHER",
            created_at=_now(),
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_ticket_seat_must_belong_to_ticket_zone(db_session):
    event_id = uuid4()
    customer_id = uuid4()
    _create_inventory(
        db_session,
        event_id,
        [
            ZoneDraft(
                code="A",
                name="A",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("A-1",),
            ),
            ZoneDraft(
                code="B",
                name="B",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("B-1",),
            ),
        ],
    )
    zones = SqlAlchemyInventoryRepository(db_session).list_zones(event_id)
    zone_a = next(zone for zone in zones if zone.code == "A")
    zone_b = next(zone for zone in zones if zone.code == "B")
    seat_b = next(
        seat
        for seat in SqlAlchemyInventoryRepository(db_session).list_seats(event_id)
        if seat.zone_id == zone_b.id
    )
    reservation = _create_reservation(db_session, event_id, customer_id)
    purchase = _create_purchase(
        db_session,
        reservation_id=reservation.id,
        event_id=event_id,
        customer_id=customer_id,
    )
    db_session.add(
        TicketModel(
            id=uuid4(),
            purchase_id=purchase.id,
            event_id=event_id,
            zone_id=zone_a.id,
            seat_id=seat_b.id,
            seat_code=seat_b.code,
            created_at=_now(),
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize(
    ("operation", "result", "status"),
    [
        ("RESERVATION_CREATE", "RESERVATION_CREATED", 201),
        ("PURCHASE_CREATE", "PURCHASE_CONFIRMED", 201),
        ("PURCHASE_CREATE", "PAYMENT_DECLINED", 409),
        ("PURCHASE_CREATE", "RESERVATION_EXPIRED", 409),
        ("PURCHASE_CREATE", "RESERVATION_NOT_HELD", 409),
    ],
)
def test_idempotency_accepts_only_defined_terminal_results(
    db_session, operation, result, status
):
    db_session.add(
        IdempotencyKeyModel(
            id=uuid4(),
            operation=operation,
            customer_id=uuid4(),
            key=f"key-{uuid4()}",
            request_hash="a" * 64,
            result=result,
            response_status=status,
            response_body={},
            created_at=_now(),
        )
    )
    db_session.commit()


def test_idempotency_rejects_invalid_status_for_result(db_session):
    db_session.add(
        IdempotencyKeyModel(
            id=uuid4(),
            operation="PURCHASE_CREATE",
            customer_id=uuid4(),
            key=f"key-{uuid4()}",
            request_hash="a" * 64,
            result="PAYMENT_DECLINED",
            response_status=201,
            response_body={},
            created_at=_now(),
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
