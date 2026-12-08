from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.api.deps import (
    AuthenticatedUser,
    get_current_user,
    get_db_session,
    get_event_catalog_client,
)
from app.application.ports.event_catalog import EventSnapshot
from app.application.use_cases.reservations import create_reservation
from app.core.errors import AppError
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.models.idempotency_key import IdempotencyKeyModel
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.reservation_item import ReservationItemModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.infrastructure.db.repositories.reservation_repository import (
    SqlAlchemyReservationRepository,
)
from app.main import app
from app.schemas.reservation import ReservationCreate


class FakeEventCatalogClient:
    def __init__(self) -> None:
        self.event: EventSnapshot | None = None
        self.exc: Exception | None = None
        self.calls: list[tuple[UUID, str]] = []

    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot:
        self.calls.append((event_id, correlation_id))
        if self.exc:
            raise self.exc
        assert self.event is not None
        return self.event


@pytest.fixture
def event_client() -> FakeEventCatalogClient:
    return FakeEventCatalogClient()


@pytest.fixture
def client(migrated_database, event_client):
    engine = migrated_database["engine"]
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db_session():
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_event_catalog_client] = lambda: event_client
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db_session, None)
    app.dependency_overrides.pop(get_event_catalog_client, None)
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def clean_reservations(migrated_database):
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE sales.event_inventories, sales.idempotency_keys CASCADE"
            )
        )
    yield


def auth(user_id: UUID | None = None, roles: set[str] | None = None) -> UUID:
    user_id = user_id or uuid4()
    user_roles = roles or {"CUSTOMER"}

    def override_user():
        return AuthenticatedUser(user_id=user_id, roles=user_roles)

    app.dependency_overrides[get_current_user] = override_user
    return user_id


def event_snapshot(event_id: UUID, status: str = "PUBLISHED") -> EventSnapshot:
    now = datetime.now(UTC)
    return EventSnapshot(
        id=event_id,
        owner_id=uuid4(),
        status=status,
        version=1,
        starts_at=now,
        ends_at=now + timedelta(hours=2),
    )


def write_inventory(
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


def headers(key: str = "reservation-key-0001", correlation: str = "corr") -> dict:
    return {
        "Idempotency-Key": key,
        "X-Correlation-ID": correlation,
    }


def reservation_payload(event_id: UUID, *selections: dict) -> dict:
    return {"eventId": str(event_id), "selections": list(selections)}


def count_rows(migrated_database, model) -> int:
    session_factory = sessionmaker(bind=migrated_database["engine"])
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_reservation_requires_authentication(client, event_client) -> None:
    response = client.post(
        "/v1/reservations",
        json=reservation_payload(uuid4(), {"zoneCode": "G", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert event_client.calls == []


def test_reservation_forbidden_for_event_owner(client, event_client) -> None:
    event_id = uuid4()
    auth(roles={"EVENT_OWNER"})
    event_client.event = event_snapshot(event_id)

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert event_client.calls == []


def test_creates_general_reservation(client, event_client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=3)])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 2}),
        headers=headers(correlation="corr-general"),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["eventId"] == str(event_id)
    assert body["customerId"] == str(customer_id)
    assert body["status"] == "HELD"
    assert body["selections"] == [{"zoneCode": "G", "quantity": 2}]
    assert datetime.fromisoformat(body["expiresAt"].replace("Z", "+00:00")) > (
        datetime.now(UTC)
    )
    assert event_client.calls == [(event_id, "corr-general")]

    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 1
        )
        item = connection.execute(
            text(
                "SELECT quantity, seat_id FROM sales.reservation_items "
                "WHERE event_id=:event_id"
            ),
            {"event_id": event_id},
        ).one()
        assert item.quantity == 2
        assert item.seat_id is None

    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, ReservationItemModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1


def test_creates_numbered_reservation(client, event_client, migrated_database) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [numbered_zone("1", "2")])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "N", "seatCodes": ["2", "1"]}),
        headers=headers(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "HELD"
    assert body["selections"] == [{"zoneCode": "N", "seatCodes": ["2", "1"]}]

    with migrated_database["engine"].connect() as connection:
        rows = connection.execute(
            text(
                "SELECT code, status, reservation_id FROM sales.seats "
                "WHERE event_id=:event_id ORDER BY code"
            ),
            {"event_id": event_id},
        ).all()
        assert [(row.code, row.status) for row in rows] == [
            ("1", "HELD"),
            ("2", "HELD"),
        ]
        assert {str(row.reservation_id) for row in rows} == {body["id"]}

    assert count_rows(migrated_database, ReservationItemModel) == 2


def test_admin_reserves_with_own_customer_id(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    admin_id = auth(roles={"ADMIN"})
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 201
    assert response.json()["customerId"] == str(admin_id)


@pytest.mark.parametrize(
    "payload",
    [
        {"eventId": uuid4(), "selections": []},
        {
            "eventId": uuid4(),
            "selections": [{"zoneCode": "G"}],
        },
        {
            "eventId": uuid4(),
            "selections": [{"zoneCode": "G", "quantity": 1, "seatCodes": ["1"]}],
        },
        {
            "eventId": uuid4(),
            "selections": [{"zoneCode": "G", "quantity": 0}],
        },
        {
            "eventId": uuid4(),
            "selections": [{"zoneCode": "N", "seatCodes": []}],
        },
        {
            "eventId": uuid4(),
            "selections": [{"zoneCode": "N", "seatCodes": ["1", "1"]}],
        },
        {
            "eventId": uuid4(),
            "selections": [
                {"zoneCode": "G", "quantity": 1},
                {"zoneCode": "G", "quantity": 1},
            ],
        },
        {
            "eventId": uuid4(),
            "selections": [
                {"zoneCode": "A", "seatCodes": ["1"]},
                {"zoneCode": "B", "seatCodes": ["1"]},
            ],
        },
        {
            "eventId": uuid4(),
            "customerId": str(uuid4()),
            "selections": [{"zoneCode": "G", "quantity": 1}],
        },
    ],
)
def test_rejects_invalid_payloads(
    client, event_client, migrated_database, payload
) -> None:
    auth()

    response = client.post(
        "/v1/reservations",
        json={**payload, "eventId": str(payload["eventId"])},
        headers=headers(key=f"invalid-{uuid4()}"),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert event_client.calls == []
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0


def test_requires_idempotency_key(client, event_client) -> None:
    auth()
    event_client.event = event_snapshot(uuid4())

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(uuid4(), {"zoneCode": "G", "quantity": 1}),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert event_client.calls == []


def test_event_not_found(client, event_client, migrated_database) -> None:
    event_id = uuid4()
    auth()
    event_client.exc = AppError(404, "EVENT_NOT_FOUND", "Event not found")

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "EVENT_NOT_FOUND"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0


def test_event_service_unavailable(client, event_client, migrated_database) -> None:
    event_id = uuid4()
    auth()
    event_client.exc = AppError(
        503, "EVENT_SERVICE_UNAVAILABLE", "Event service unavailable"
    )
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 503
    assert response.json()["code"] == "EVENT_SERVICE_UNAVAILABLE"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0
    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 2
        )


def test_event_not_published(client, event_client, migrated_database) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id, status="DRAFT")

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "EVENT_NOT_PUBLISHED"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0


def test_unknown_zone_is_invalid_selection(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "X", "quantity": 1}),
        headers=headers(),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_SELECTION"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0


@pytest.mark.parametrize(
    ("zone", "selection"),
    [
        (general_zone(capacity=2), {"zoneCode": "G", "seatCodes": ["1"]}),
        (numbered_zone("1"), {"zoneCode": "N", "quantity": 1}),
    ],
)
def test_selection_incompatible_with_zone_kind(
    client, event_client, migrated_database, zone, selection
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [zone])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, selection),
        headers=headers(),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_SELECTION"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0


def test_missing_seat_is_invalid_selection(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [numbered_zone("1")])

    response = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "N", "seatCodes": ["2"]}),
        headers=headers(),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_SELECTION"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0


def test_insufficient_capacity_and_error_not_stored(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    payload = reservation_payload(event_id, {"zoneCode": "G", "quantity": 2})

    failed = client.post(
        "/v1/reservations",
        json=payload,
        headers=headers(key="capacity-key-01"),
    )

    assert failed.status_code == 409
    assert failed.json()["code"] == "INSUFFICIENT_CAPACITY"
    assert count_rows(migrated_database, ReservationModel) == 0
    assert count_rows(migrated_database, IdempotencyKeyModel) == 0

    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.zones SET capacity=2, available=2 "
                "WHERE event_id=:event_id AND code='G'"
            ),
            {"event_id": event_id},
        )

    retried = client.post(
        "/v1/reservations",
        json=payload,
        headers=headers(key="capacity-key-01"),
    )

    assert retried.status_code == 201
    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1


def test_unavailable_seat(client, event_client, migrated_database) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [numbered_zone("1")])
    payload = reservation_payload(event_id, {"zoneCode": "N", "seatCodes": ["1"]})

    first = client.post(
        "/v1/reservations",
        json=payload,
        headers=headers(key="seat-key-first"),
    )
    assert first.status_code == 201

    auth()
    second = client.post(
        "/v1/reservations",
        json=payload,
        headers=headers(key="seat-key-second"),
    )

    assert second.status_code == 409
    assert second.json()["code"] == "SEAT_UNAVAILABLE"
    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1


def test_partial_failure_rolls_back_general_capacity(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(
        migrated_database,
        event_id,
        [general_zone(capacity=5), numbered_zone("1")],
    )

    first = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "N", "seatCodes": ["1"]}),
        headers=headers(key="partial-key-01"),
    )
    assert first.status_code == 201

    auth()
    second = client.post(
        "/v1/reservations",
        json=reservation_payload(
            event_id,
            {"zoneCode": "G", "quantity": 2},
            {"zoneCode": "N", "seatCodes": ["1"]},
        ),
        headers=headers(key="partial-key-02"),
    )

    assert second.status_code == 409
    assert second.json()["code"] == "SEAT_UNAVAILABLE"

    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 5
        )

    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1


def test_reservation_event_lookup_has_no_active_business_transaction(
    migrated_database,
) -> None:
    event_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    Session = sessionmaker(
        bind=migrated_database["engine"], autoflush=False, autocommit=False
    )
    with Session() as session:
        states = []

        class TransactionProbe:
            def get_event(self, requested_id, *, correlation_id):
                states.append(session.in_transaction())
                return event_snapshot(requested_id)

        result = create_reservation(
            ReservationCreate.model_validate(
                reservation_payload(event_id, {"zoneCode": "G", "quantity": 1})
            ),
            AuthenticatedUser(user_id=uuid4(), roles={"CUSTOMER"}),
            idempotency_key="transaction-probe-key",
            correlation_id="transaction-probe",
            repo=SqlAlchemyReservationRepository(session),
            inventory_repo=SqlAlchemyInventoryRepository(session),
            session=session,
            event_catalog=TransactionProbe(),
            reservation_ttl_seconds=600,
        )

    assert result.status.value == "HELD"
    assert states == [False]


def test_replays_reservation_without_calling_event_again(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=3)])
    payload = reservation_payload(event_id, {"zoneCode": "G", "quantity": 1})

    first = client.post(
        "/v1/reservations",
        json=payload,
        headers=headers(key="replay-key-01", correlation="corr-first"),
    )
    # Identity/Event are unavailable if a replay incorrectly tries to call them.
    event_client.exc = AppError(
        503, "EVENT_SERVICE_UNAVAILABLE", "Event service unavailable"
    )
    second = client.post(
        "/v1/reservations",
        json=payload,
        headers=headers(key="replay-key-01", correlation="corr-second"),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json() == first.json()
    assert event_client.calls == [(event_id, "corr-first")]
    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1

    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 2
        )


def test_rejects_reused_key_with_different_body(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=3)])

    first = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 1}),
        headers=headers(key="reused-key-01", correlation="corr-first"),
    )
    second = client.post(
        "/v1/reservations",
        json=reservation_payload(event_id, {"zoneCode": "G", "quantity": 2}),
        headers=headers(key="reused-key-01", correlation="corr-second"),
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert event_client.calls == [(event_id, "corr-first")]
    assert count_rows(migrated_database, ReservationModel) == 1

    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 2
        )


def _run_concurrent(
    migrated_database,
    event_client: FakeEventCatalogClient,
    payload: ReservationCreate,
    customer_id: UUID,
    key: str,
    barrier: Barrier,
) -> tuple[str, object]:
    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    actor = AuthenticatedUser(user_id=customer_id, roles={"CUSTOMER"})
    barrier.wait()
    with session_factory() as session:
        repo = SqlAlchemyReservationRepository(session)
        try:
            reservation = create_reservation(
                payload,
                actor,
                idempotency_key=key,
                correlation_id=f"corr-{key}",
                repo=repo,
                inventory_repo=SqlAlchemyInventoryRepository(session),
                session=session,
                event_catalog=event_client,
                reservation_ttl_seconds=600,
            )
            return ("ok", reservation)
        except AppError as exc:
            return ("error", exc)


def _run_pair(
    migrated_database,
    event_client: FakeEventCatalogClient,
    *,
    payload: ReservationCreate,
    customers: tuple[UUID, UUID],
    keys: tuple[str, str],
) -> list[tuple[str, object]]:
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _run_concurrent,
                migrated_database,
                event_client,
                payload,
                customers[index],
                keys[index],
                barrier,
            )
            for index in range(2)
        ]
        return [future.result(timeout=10) for future in futures]


def test_concurrent_same_key_replays_single_reservation(
    migrated_database, event_client
) -> None:
    event_id = uuid4()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    payload = ReservationCreate.model_validate(
        reservation_payload(event_id, {"zoneCode": "G", "quantity": 1})
    )
    customer_id = uuid4()

    results = _run_pair(
        migrated_database,
        event_client,
        payload=payload,
        customers=(customer_id, customer_id),
        keys=("concurrent-same-key", "concurrent-same-key"),
    )

    assert [status for status, _ in results] == ["ok", "ok"]
    reservation_ids = {result.id for _, result in results}
    assert len(reservation_ids) == 1
    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1

    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 0
        )


def test_concurrent_general_capacity_does_not_oversell(
    migrated_database, event_client
) -> None:
    event_id = uuid4()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    payload = ReservationCreate.model_validate(
        reservation_payload(event_id, {"zoneCode": "G", "quantity": 1})
    )

    results = _run_pair(
        migrated_database,
        event_client,
        payload=payload,
        customers=(uuid4(), uuid4()),
        keys=("concurrent-capacity-a", "concurrent-capacity-b"),
    )

    statuses = sorted(status for status, _ in results)
    errors = [result for status, result in results if status == "error"]
    assert statuses == ["error", "ok"]
    assert errors[0].status_code == 409
    assert errors[0].code == "INSUFFICIENT_CAPACITY"
    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1

    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT available FROM sales.zones "
                    "WHERE event_id=:event_id AND code='G'"
                ),
                {"event_id": event_id},
            )
            == 0
        )


def test_concurrent_numbered_seat_has_single_owner(
    migrated_database, event_client
) -> None:
    event_id = uuid4()
    event_client.event = event_snapshot(event_id)
    write_inventory(migrated_database, event_id, [numbered_zone("1")])
    payload = ReservationCreate.model_validate(
        reservation_payload(event_id, {"zoneCode": "N", "seatCodes": ["1"]})
    )

    results = _run_pair(
        migrated_database,
        event_client,
        payload=payload,
        customers=(uuid4(), uuid4()),
        keys=("concurrent-seat-a", "concurrent-seat-b"),
    )

    statuses = sorted(status for status, _ in results)
    errors = [result for status, result in results if status == "error"]
    assert statuses == ["error", "ok"]
    assert errors[0].status_code == 409
    assert errors[0].code == "SEAT_UNAVAILABLE"
    assert count_rows(migrated_database, ReservationModel) == 1
    assert count_rows(migrated_database, IdempotencyKeyModel) == 1

    with migrated_database["engine"].connect() as connection:
        seat = connection.execute(
            text(
                "SELECT status, reservation_id FROM sales.seats "
                "WHERE event_id=:event_id AND code='1'"
            ),
            {"event_id": event_id},
        ).one()
        assert seat.status == "HELD"
        assert seat.reservation_id is not None
