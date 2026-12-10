from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app import worker
from app.api.deps import AuthenticatedUser
from app.application.ports.event_catalog import EventSnapshot
from app.application.use_cases.expire_reservations import (
    ReservationExpirationError,
    expire_reservations_once,
)
from app.application.use_cases.purchases import create_purchase
from app.application.use_cases.reservations import create_reservation
from app.core.config import Settings
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.models.idempotency_key import IdempotencyKeyModel
from app.infrastructure.db.models.purchase import PurchaseModel
from app.infrastructure.db.models.ticket import TicketModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.infrastructure.db.repositories.purchase_repository import (
    SqlAlchemyPurchaseRepository,
)
from app.infrastructure.db.repositories.reservation_repository import (
    SqlAlchemyReservationRepository,
)
from app.schemas.purchase import PurchaseCreate
from app.schemas.reservation import Reservation, ReservationCreate


class FakeEventCatalogClient:
    def __init__(self) -> None:
        self.event: EventSnapshot | None = None

    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot:
        assert self.event is not None
        assert event_id == self.event.id
        return self.event


@pytest.fixture(autouse=True)
def clean_worker_data(migrated_database):
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE sales.event_inventories, sales.idempotency_keys CASCADE"
            )
        )
    yield


def session_factory(migrated_database):
    return sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def event_snapshot(event_id: UUID) -> EventSnapshot:
    now = datetime.now(UTC)
    return EventSnapshot(
        id=event_id,
        owner_id=uuid4(),
        status="PUBLISHED",
        version=1,
        starts_at=now,
        ends_at=now + timedelta(hours=2),
    )


def write_inventory(
    migrated_database,
    event_id: UUID,
    zones: list[ZoneDraft],
) -> None:
    with session_factory(migrated_database)() as session:
        SqlAlchemyInventoryRepository(session).replace_inventory(event_id, zones)
        session.commit()


def general_zone(capacity: int = 3) -> ZoneDraft:
    return ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=capacity)


def numbered_zone(*seats: str) -> ZoneDraft:
    return ZoneDraft(
        code="N",
        name="Numbered",
        kind=ZoneKind.NUMBERED,
        capacity=len(seats),
        seats=seats,
    )


def reserve(
    migrated_database,
    *,
    event_id: UUID,
    customer_id: UUID,
    selections: list[dict],
) -> Reservation:
    event_client = FakeEventCatalogClient()
    event_client.event = event_snapshot(event_id)
    payload = ReservationCreate.model_validate(
        {"eventId": str(event_id), "selections": selections}
    )
    with session_factory(migrated_database)() as session:
        return create_reservation(
            payload,
            AuthenticatedUser(user_id=customer_id, roles={"CUSTOMER"}),
            idempotency_key=f"setup-{uuid4()}",
            correlation_id="corr-setup",
            repo=SqlAlchemyReservationRepository(session),
            inventory_repo=SqlAlchemyInventoryRepository(session),
            session=session,
            event_catalog=event_client,
            reservation_ttl_seconds=600,
        )


def purchase(
    migrated_database,
    *,
    reservation_id: UUID,
    customer_id: UUID,
) -> None:
    with session_factory(migrated_database)() as session:
        result = create_purchase(
            PurchaseCreate.model_validate({"reservationId": str(reservation_id)}),
            AuthenticatedUser(user_id=customer_id, roles={"CUSTOMER"}),
            idempotency_key=f"purchase-{uuid4()}",
            correlation_id="corr-purchase",
            payment_approved=True,
            repo=SqlAlchemyPurchaseRepository(session),
            session=session,
        )
    assert result.status_code == 201


def expire_at(migrated_database, reservation_id: UUID, *, seconds_ago: int = 1) -> None:
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations "
                "SET expires_at = clock_timestamp() - make_interval(secs => :seconds) "
                "WHERE id=:reservation_id"
            ),
            {"seconds": seconds_ago, "reservation_id": reservation_id},
        )


def run_batch(migrated_database, *, batch_size: int = 100) -> int:
    with session_factory(migrated_database)() as session:
        return expire_reservations_once(
            repo=SqlAlchemyPurchaseRepository(session),
            session=session,
            batch_size=batch_size,
        )


def reservation_status(migrated_database, reservation_id: UUID) -> str:
    with migrated_database["engine"].connect() as connection:
        return connection.scalar(
            text("SELECT status FROM sales.reservations WHERE id=:reservation_id"),
            {"reservation_id": reservation_id},
        )


def zone_available(migrated_database, event_id: UUID, code: str = "G") -> int | None:
    with migrated_database["engine"].connect() as connection:
        return connection.scalar(
            text(
                "SELECT available FROM sales.zones "
                "WHERE event_id=:event_id AND code=:code"
            ),
            {"event_id": event_id, "code": code},
        )


def seat_states(
    migrated_database, event_id: UUID
) -> list[tuple[str, str, UUID | None]]:
    with migrated_database["engine"].connect() as connection:
        rows = connection.execute(
            text(
                "SELECT code, status, reservation_id FROM sales.seats "
                "WHERE event_id=:event_id ORDER BY code"
            ),
            {"event_id": event_id},
        ).all()
    return [(row.code, row.status, row.reservation_id) for row in rows]


def count_rows(migrated_database, model) -> int:
    with session_factory(migrated_database)() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_expires_due_reservation_and_releases_general_inventory(
    migrated_database,
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "G", "quantity": 1}],
    )
    expire_at(migrated_database, reservation.id)

    assert zone_available(migrated_database, event_id) == 1
    assert run_batch(migrated_database) == 1

    assert reservation_status(migrated_database, reservation.id) == "EXPIRED"
    assert zone_available(migrated_database, event_id) == 2


def test_does_not_expire_future_reservation(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "G", "quantity": 1}],
    )

    assert run_batch(migrated_database) == 0

    assert reservation_status(migrated_database, reservation.id) == "HELD"
    assert zone_available(migrated_database, event_id) == 1


def test_expires_numbered_reservation_and_releases_seats(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [numbered_zone("1", "2")])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "N", "seatCodes": ["1", "2"]}],
    )
    expire_at(migrated_database, reservation.id)

    assert run_batch(migrated_database) == 1

    assert reservation_status(migrated_database, reservation.id) == "EXPIRED"
    assert seat_states(migrated_database, event_id) == [
        ("1", "AVAILABLE", None),
        ("2", "AVAILABLE", None),
    ]


@pytest.mark.parametrize("status", ["CONSUMED", "CANCELLED"])
def test_does_not_modify_consumed_or_cancelled_reservations(
    migrated_database, status
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "G", "quantity": 1}],
    )
    expire_at(migrated_database, reservation.id)
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations SET status=:status WHERE id=:reservation_id"
            ),
            {"status": status, "reservation_id": reservation.id},
        )

    assert run_batch(migrated_database) == 0

    assert reservation_status(migrated_database, reservation.id) == status
    assert zone_available(migrated_database, event_id) == 0


def test_does_not_modify_sold_seats(migrated_database) -> None:
    event_id = uuid4()
    sold_customer = uuid4()
    expiring_customer = uuid4()
    write_inventory(migrated_database, event_id, [numbered_zone("1", "2")])
    sold_reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=sold_customer,
        selections=[{"zoneCode": "N", "seatCodes": ["1"]}],
    )
    expiring_reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=expiring_customer,
        selections=[{"zoneCode": "N", "seatCodes": ["2"]}],
    )
    purchase(
        migrated_database,
        reservation_id=sold_reservation.id,
        customer_id=sold_customer,
    )
    expire_at(migrated_database, expiring_reservation.id)

    assert run_batch(migrated_database) == 1

    assert reservation_status(migrated_database, sold_reservation.id) == "CONSUMED"
    assert reservation_status(migrated_database, expiring_reservation.id) == "EXPIRED"
    assert seat_states(migrated_database, event_id) == [
        ("1", "SOLD", None),
        ("2", "AVAILABLE", None),
    ]


def test_does_not_release_same_reservation_twice(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "G", "quantity": 1}],
    )
    expire_at(migrated_database, reservation.id)

    assert run_batch(migrated_database) == 1
    assert zone_available(migrated_database, event_id) == 2
    assert run_batch(migrated_database) == 0
    assert zone_available(migrated_database, event_id) == 2
    assert reservation_status(migrated_database, reservation.id) == "EXPIRED"


def test_processes_expired_reservations_in_stable_batches(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=5)])
    reservations = [
        reserve(
            migrated_database,
            event_id=event_id,
            customer_id=customer_id,
            selections=[{"zoneCode": "G", "quantity": 1}],
        )
        for _ in range(3)
    ]
    for reservation, seconds_ago in zip(reservations, (180, 120, 60), strict=True):
        expire_at(migrated_database, reservation.id, seconds_ago=seconds_ago)

    assert run_batch(migrated_database, batch_size=2) == 2

    assert [
        reservation_status(migrated_database, item.id) for item in reservations
    ] == [
        "EXPIRED",
        "EXPIRED",
        "HELD",
    ]
    assert zone_available(migrated_database, event_id) == 4

    assert run_batch(migrated_database, batch_size=2) == 1
    assert [
        reservation_status(migrated_database, item.id) for item in reservations
    ] == [
        "EXPIRED",
        "EXPIRED",
        "EXPIRED",
    ]
    assert zone_available(migrated_database, event_id) == 5


def _run_worker_concurrently(
    migrated_database, batch_size: int, barrier: Barrier
) -> int:
    barrier.wait()
    return run_batch(migrated_database, batch_size=batch_size)


def test_two_workers_do_not_double_release(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=10)])
    reservations = [
        reserve(
            migrated_database,
            event_id=event_id,
            customer_id=customer_id,
            selections=[{"zoneCode": "G", "quantity": 1}],
        )
        for _ in range(10)
    ]
    for reservation in reservations:
        expire_at(migrated_database, reservation.id)

    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_worker_concurrently, migrated_database, 5, barrier)
            for _ in range(2)
        ]
        processed = [future.result(timeout=10) for future in futures]

    assert sum(processed) == 10
    assert all(count <= 5 for count in processed)
    assert all(
        reservation_status(migrated_database, reservation.id) == "EXPIRED"
        for reservation in reservations
    )
    assert zone_available(migrated_database, event_id) == 10


def test_rolls_back_entire_batch_when_inventory_release_fails(
    migrated_database, monkeypatch
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(
        migrated_database,
        event_id,
        [general_zone(capacity=4), numbered_zone("1")],
    )
    first = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "G", "quantity": 1}],
    )
    second = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[
            {"zoneCode": "G", "quantity": 1},
            {"zoneCode": "N", "seatCodes": ["1"]},
        ],
    )
    expire_at(migrated_database, first.id, seconds_ago=120)
    expire_at(migrated_database, second.id, seconds_ago=60)

    monkeypatch.setattr(
        SqlAlchemyPurchaseRepository,
        "release_held_seats",
        lambda self, reservation_id, now: 0,
    )

    with pytest.raises(ReservationExpirationError):
        run_batch(migrated_database)

    assert reservation_status(migrated_database, first.id) == "HELD"
    assert reservation_status(migrated_database, second.id) == "HELD"
    assert zone_available(migrated_database, event_id) == 2
    assert seat_states(migrated_database, event_id) == [("1", "HELD", second.id)]


def test_once_cli_processes_a_single_batch(migrated_database, monkeypatch) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=3)])
    reservations = [
        reserve(
            migrated_database,
            event_id=event_id,
            customer_id=customer_id,
            selections=[{"zoneCode": "G", "quantity": 1}],
        )
        for _ in range(2)
    ]
    for reservation in reservations:
        expire_at(migrated_database, reservation.id)

    settings = Settings(
        database_url=migrated_database["database_url"],
        reservation_expiration_batch_size=1,
        reservation_expiration_poll_seconds=10,
    )
    monkeypatch.setattr(worker, "get_settings", lambda: settings)

    assert worker.main(["--once"]) == 0

    statuses = [
        reservation_status(migrated_database, reservation.id)
        for reservation in reservations
    ]
    assert sorted(statuses) == ["EXPIRED", "HELD"]
    assert zone_available(migrated_database, event_id) == 2


def test_worker_continues_after_batch_failure(monkeypatch) -> None:
    calls = 0
    sleeps = 0

    def process_batch(session_factory, *, batch_size):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary failure")
        return 0

    def stop_after_second_sleep(seconds):
        nonlocal sleeps
        sleeps += 1
        if sleeps == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(worker, "process_batch", process_batch)
    monkeypatch.setattr(worker.time, "sleep", stop_after_second_sleep)

    result = worker.run_worker(
        Settings(),
        once=False,
        session_factory=object(),
    )

    assert result == 0
    assert calls == 2


def _run_purchase(
    migrated_database,
    *,
    reservation_id: UUID,
    customer_id: UUID,
    barrier: Barrier,
):
    barrier.wait()
    with session_factory(migrated_database)() as session:
        return create_purchase(
            PurchaseCreate.model_validate({"reservationId": str(reservation_id)}),
            AuthenticatedUser(user_id=customer_id, roles={"CUSTOMER"}),
            idempotency_key=f"race-purchase-{uuid4()}",
            correlation_id="corr-race",
            payment_approved=True,
            repo=SqlAlchemyPurchaseRepository(session),
            session=session,
        )


def _run_expiration_worker(
    migrated_database,
    *,
    barrier: Barrier,
) -> int:
    barrier.wait()
    return run_batch(migrated_database, batch_size=10)


def test_purchase_and_expiration_race_is_consistent(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selections=[{"zoneCode": "G", "quantity": 1}],
    )
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations "
                "SET expires_at = clock_timestamp() + interval '20 milliseconds' "
                "WHERE id=:reservation_id"
            ),
            {"reservation_id": reservation.id},
        )

    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        purchase_future = executor.submit(
            _run_purchase,
            migrated_database,
            reservation_id=reservation.id,
            customer_id=customer_id,
            barrier=barrier,
        )
        expiration_future = executor.submit(
            _run_expiration_worker,
            migrated_database,
            barrier=barrier,
        )
        purchase_result = purchase_future.result(timeout=10)
        worker_processed = expiration_future.result(timeout=10)

    status = reservation_status(migrated_database, reservation.id)
    if status == "HELD":
        assert purchase_result.status_code == 409
        assert purchase_result.body["code"] == "RESERVATION_EXPIRED"
        worker_processed += run_batch(migrated_database)
        status = reservation_status(migrated_database, reservation.id)

    if status == "EXPIRED":
        assert worker_processed == 1
        assert purchase_result.status_code == 409
        assert purchase_result.body["code"] == "RESERVATION_EXPIRED"
        assert zone_available(migrated_database, event_id) == 1
        assert count_rows(migrated_database, PurchaseModel) == 0
        assert count_rows(migrated_database, TicketModel) == 0
    else:
        assert status == "CONSUMED"
        assert worker_processed == 0
        assert purchase_result.status_code == 201
        assert zone_available(migrated_database, event_id) == 0
        assert count_rows(migrated_database, PurchaseModel) == 1
        assert count_rows(migrated_database, TicketModel) == 1
        assert count_rows(migrated_database, IdempotencyKeyModel) >= 1
