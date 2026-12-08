from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.api.deps import (
    AuthenticatedUser,
    get_current_user,
    get_db_session,
    get_event_catalog_client,
)
from app.application.ports.event_catalog import EventSnapshot
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.main import app


class FakeEventCatalogClient:
    def __init__(self) -> None:
        self.owner_id = uuid4()
        self.statuses: dict[str, str] = {}
        self.calls: list[tuple[UUID, str]] = []

    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot:
        self.calls.append((event_id, correlation_id))
        now = datetime.now(UTC)
        return EventSnapshot(
            id=event_id,
            owner_id=self.owner_id,
            status=self.statuses.get(correlation_id, "PUBLISHED"),
            version=1,
            starts_at=now,
            ends_at=now + timedelta(hours=2),
        )


@pytest.fixture
def event_client() -> FakeEventCatalogClient:
    return FakeEventCatalogClient()


@pytest.fixture
def client_factory(migrated_database, event_client):
    testing_session = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    def override_db_session():
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    def override_user(request: Request) -> AuthenticatedUser:
        user_id = request.headers["X-Test-User-Id"]
        roles = set(request.headers["X-Test-Roles"].split(","))
        return AuthenticatedUser(user_id=UUID(user_id), roles=roles)

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_event_catalog_client] = lambda: event_client
    app.dependency_overrides[get_current_user] = override_user

    yield lambda: TestClient(app, raise_server_exceptions=False)

    app.dependency_overrides.pop(get_db_session, None)
    app.dependency_overrides.pop(get_event_catalog_client, None)
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def clean_sales(migrated_database):
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE sales.event_inventories, sales.idempotency_keys CASCADE"
            )
        )
    yield


def general_zone(code: str, capacity: int) -> ZoneDraft:
    return ZoneDraft(
        code=code,
        name=code,
        kind=ZoneKind.GENERAL,
        capacity=capacity,
    )


def seed_inventory(
    migrated_database,
    event_id: UUID,
    zones: list[ZoneDraft],
) -> None:
    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    with session_factory() as session:
        SqlAlchemyInventoryRepository(session).replace_inventory(event_id, zones)
        session.commit()


def put_headers(event_client: FakeEventCatalogClient, correlation_id: str) -> dict:
    return {
        "X-Test-User-Id": str(event_client.owner_id),
        "X-Test-Roles": "EVENT_OWNER",
        "X-Correlation-ID": correlation_id,
    }


def reservation_headers(customer_id: UUID, key: str, correlation_id: str) -> dict:
    return {
        "X-Test-User-Id": str(customer_id),
        "X-Test-Roles": "CUSTOMER",
        "Idempotency-Key": key,
        "X-Correlation-ID": correlation_id,
    }


def inventory_payload(zone_code: str, capacity: int) -> dict:
    return {
        "zones": [
            {
                "code": zone_code,
                "name": zone_code,
                "kind": "GENERAL",
                "capacity": capacity,
            }
        ]
    }


def reservation_payload(event_id: UUID, zone_code: str, quantity: int = 1) -> dict:
    return {
        "eventId": str(event_id),
        "selections": [{"zoneCode": zone_code, "quantity": quantity}],
    }


def put_inventory(
    client_factory,
    event_client: FakeEventCatalogClient,
    event_id: UUID,
    zone_code: str,
    capacity: int,
    correlation_id: str,
):
    with client_factory() as client:
        return client.put(
            f"/v1/events/{event_id}/inventory",
            json=inventory_payload(zone_code, capacity),
            headers=put_headers(event_client, correlation_id),
        )


def create_reservation(
    client_factory,
    event_id: UUID,
    customer_id: UUID,
    zone_code: str,
    correlation_id: str,
    key: str,
):
    with client_factory() as client:
        return client.post(
            "/v1/reservations",
            json=reservation_payload(event_id, zone_code),
            headers=reservation_headers(customer_id, key, correlation_id),
        )


def count_rows(engine, query: str, event_id: UUID) -> int:
    with engine.connect() as connection:
        return int(connection.scalar(text(query), {"event_id": event_id}) or 0)


def zone_codes(engine, event_id: UUID) -> list[str]:
    with engine.connect() as connection:
        return list(
            connection.execute(
                text(
                    "SELECT code FROM sales.zones "
                    "WHERE event_id=:event_id ORDER BY code"
                ),
                {"event_id": event_id},
            ).scalars()
        )


def general_zone_state(engine, event_id: UUID, code: str) -> tuple[int, int] | None:
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT capacity, available FROM sales.zones "
                "WHERE event_id=:event_id AND code=:code"
            ),
            {"event_id": event_id, "code": code},
        ).one_or_none()
        return None if row is None else (row[0], row[1])


def wait_for_lock_waiter(engine, timeout: float = 5.0) -> None:
    query = text(
        """
        SELECT count(*)
        FROM pg_stat_activity
        WHERE datname = current_database()
          AND wait_event_type = 'Lock'
          AND query ILIKE '%event_inventories%'
        """
    )
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        with engine.connect() as connection:
            if int(connection.scalar(query) or 0) > 0:
                return
        sleep(0.01)
    raise AssertionError("expected concurrent transaction to wait on a lock")


def assert_no_orphans(engine, event_id: UUID) -> None:
    queries = [
        """
        SELECT count(*) FROM sales.zones z
        LEFT JOIN sales.event_inventories e ON e.event_id = z.event_id
        WHERE z.event_id = :event_id AND e.event_id IS NULL
        """,
        """
        SELECT count(*) FROM sales.seats s
        LEFT JOIN sales.zones z
          ON z.id = s.zone_id AND z.event_id = s.event_id
        WHERE s.event_id = :event_id AND z.id IS NULL
        """,
        """
        SELECT count(*) FROM sales.reservations r
        LEFT JOIN sales.event_inventories e ON e.event_id = r.event_id
        WHERE r.event_id = :event_id AND e.event_id IS NULL
        """,
        """
        SELECT count(*) FROM sales.reservation_items ri
        LEFT JOIN sales.zones z
          ON z.id = ri.zone_id AND z.event_id = ri.event_id
        WHERE ri.event_id = :event_id AND z.id IS NULL
        """,
        """
        SELECT count(*) FROM sales.reservation_items ri
        LEFT JOIN sales.seats s
          ON s.id = ri.seat_id AND s.zone_id = ri.zone_id
        WHERE ri.event_id = :event_id
          AND ri.seat_id IS NOT NULL
          AND s.id IS NULL
        """,
    ]
    for query in queries:
        assert count_rows(engine, query, event_id) == 0


def test_concurrent_replacement_and_reservation_leave_consistent_state(
    migrated_database, event_client, client_factory
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    engine = migrated_database["engine"]
    seed_inventory(migrated_database, event_id, [general_zone("G", 2)])
    event_client.statuses["corr-put"] = "DRAFT"
    event_client.statuses["corr-reserve"] = "PUBLISHED"

    barrier = Barrier(2)

    def run_put():
        barrier.wait(timeout=5)
        return put_inventory(client_factory, event_client, event_id, "G", 3, "corr-put")

    def run_reservation():
        barrier.wait(timeout=5)
        return create_reservation(
            client_factory,
            event_id,
            customer_id,
            "G",
            "corr-reserve",
            "concurrent-race-key",
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        put_future = executor.submit(run_put)
        reservation_future = executor.submit(run_reservation)
        put_response = put_future.result(timeout=15)
        reservation_response = reservation_future.result(timeout=15)

    assert put_response.status_code in {200, 409}
    assert reservation_response.status_code == 201
    assert general_zone_state(engine, event_id, "G") in {(3, 2), (2, 1)}
    assert (
        count_rows(
            engine,
            "SELECT count(*) FROM sales.reservations WHERE event_id=:event_id",
            event_id,
        )
        == 1
    )
    assert_no_orphans(engine, event_id)


@pytest.mark.parametrize(
    ("requested_zone", "expected_status"),
    [("OLD", 422), ("NEW", 201)],
    ids=["deleted-zone", "new-zone"],
)
def test_replacement_started_first_serializes_reservation(
    migrated_database,
    event_client,
    client_factory,
    monkeypatch,
    requested_zone: str,
    expected_status: int,
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    engine = migrated_database["engine"]
    seed_inventory(migrated_database, event_id, [general_zone("OLD", 2)])
    event_client.statuses["corr-put"] = "DRAFT"

    replacement_locked = Event()
    release_replacement = Event()
    original_lock = SqlAlchemyInventoryRepository.lock_inventory_for_update

    def blocking_lock(self, event_id: UUID):
        inventory = original_lock(self, event_id)
        replacement_locked.set()
        assert release_replacement.wait(10)
        return inventory

    monkeypatch.setattr(
        SqlAlchemyInventoryRepository,
        "lock_inventory_for_update",
        blocking_lock,
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        put_future = executor.submit(
            put_inventory, client_factory, event_client, event_id, "NEW", 2, "corr-put"
        )
        reservation_future = None
        try:
            assert replacement_locked.wait(10)
            event_client.statuses["corr-reserve"] = "PUBLISHED"
            reservation_future = executor.submit(
                create_reservation,
                client_factory,
                event_id,
                customer_id,
                requested_zone,
                "corr-reserve",
                f"replacement-first-{requested_zone}",
            )
            wait_for_lock_waiter(engine)
            assert (
                count_rows(
                    engine,
                    "SELECT count(*) FROM sales.reservations WHERE event_id=:event_id",
                    event_id,
                )
                == 0
            )
        finally:
            release_replacement.set()

        put_response = put_future.result(timeout=15)
        assert reservation_future is not None
        reservation_response = reservation_future.result(timeout=15)

    assert put_response.status_code == 200
    assert reservation_response.status_code == expected_status
    if expected_status == 422:
        assert reservation_response.json()["code"] == "INVALID_SELECTION"
        assert (
            count_rows(
                engine,
                "SELECT count(*) FROM sales.reservations WHERE event_id=:event_id",
                event_id,
            )
            == 0
        )
    else:
        assert reservation_response.json()["selections"] == [
            {"zoneCode": "NEW", "quantity": 1}
        ]
        assert (
            count_rows(
                engine,
                "SELECT count(*) FROM sales.reservations WHERE event_id=:event_id",
                event_id,
            )
            == 1
        )
    assert zone_codes(engine, event_id) == ["NEW"]
    expected_available = 2 if expected_status == 422 else 1
    assert general_zone_state(engine, event_id, "NEW") == (2, expected_available)
    assert_no_orphans(engine, event_id)


def test_reservation_started_first_serializes_replacement(
    migrated_database, event_client, client_factory, monkeypatch
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    engine = migrated_database["engine"]
    seed_inventory(migrated_database, event_id, [general_zone("OLD", 3)])
    event_client.statuses["corr-reserve"] = "PUBLISHED"

    reservation_locked = Event()
    release_reservation = Event()
    original_lock = SqlAlchemyInventoryRepository.lock_inventory_for_reservation

    def blocking_lock(self, event_id: UUID):
        inventory = original_lock(self, event_id)
        reservation_locked.set()
        assert release_reservation.wait(10)
        return inventory

    monkeypatch.setattr(
        SqlAlchemyInventoryRepository,
        "lock_inventory_for_reservation",
        blocking_lock,
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        reservation_future = executor.submit(
            create_reservation,
            client_factory,
            event_id,
            customer_id,
            "OLD",
            "corr-reserve",
            "reservation-first-key",
        )
        put_future = None
        try:
            assert reservation_locked.wait(10)
            event_client.statuses["corr-put"] = "DRAFT"
            put_future = executor.submit(
                put_inventory,
                client_factory,
                event_client,
                event_id,
                "NEW",
                2,
                "corr-put",
            )
            wait_for_lock_waiter(engine)
            assert zone_codes(engine, event_id) == ["OLD"]
        finally:
            release_reservation.set()

        reservation_response = reservation_future.result(timeout=15)
        assert put_future is not None
        put_response = put_future.result(timeout=15)

    assert reservation_response.status_code == 201
    assert put_response.status_code == 409
    assert put_response.json()["code"] == "INVENTORY_HAS_RESERVATIONS"
    assert zone_codes(engine, event_id) == ["OLD"]
    assert general_zone_state(engine, event_id, "OLD") == (3, 2)
    assert (
        count_rows(
            engine,
            "SELECT count(*) FROM sales.reservations WHERE event_id=:event_id",
            event_id,
        )
        == 1
    )
    assert_no_orphans(engine, event_id)


def test_reservation_without_inventory_is_invalid_selection(
    migrated_database, event_client, client_factory
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    engine = migrated_database["engine"]
    event_client.statuses["corr-reserve"] = "PUBLISHED"

    response = create_reservation(
        client_factory,
        event_id,
        customer_id,
        "G",
        "corr-reserve",
        "missing-inventory-key",
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_SELECTION"
    assert (
        count_rows(
            engine,
            "SELECT count(*) FROM sales.reservations WHERE event_id=:event_id",
            event_id,
        )
        == 0
    )
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM sales.idempotency_keys "
                    "WHERE customer_id=:customer_id"
                ),
                {"customer_id": customer_id},
            )
            == 0
        )
    assert_no_orphans(engine, event_id)
