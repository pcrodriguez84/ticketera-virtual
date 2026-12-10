from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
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
from app.application.use_cases.inventory import put_inventory
from app.core.errors import AppError
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.main import app
from app.schemas.inventory import InventoryPut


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
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db_session():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_event_catalog_client] = lambda: event_client
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_db_session, None)
    app.dependency_overrides.pop(get_event_catalog_client, None)
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def clean_inventory(migrated_database):
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE sales.event_inventories, sales.idempotency_keys CASCADE"
            )
        )
    yield


def auth(user_id: UUID | None = None, roles: set[str] | None = None) -> UUID:
    uid = user_id or uuid4()
    user_roles = roles or {"EVENT_OWNER"}

    def override_user():
        return AuthenticatedUser(user_id=uid, roles=user_roles)

    app.dependency_overrides[get_current_user] = override_user
    return uid


def event_snapshot(
    event_id: UUID, owner_id: UUID, status: str = "DRAFT"
) -> EventSnapshot:
    now = datetime.now(UTC)
    return EventSnapshot(
        id=event_id,
        owner_id=owner_id,
        status=status,
        version=1,
        starts_at=now,
        ends_at=now + timedelta(hours=2),
    )


def payload() -> dict:
    return {
        "zones": [
            {"code": "G", "name": "General", "kind": "GENERAL", "capacity": 3},
            {
                "code": "N",
                "name": "Numerada",
                "kind": "NUMBERED",
                "capacity": 2,
                "seats": ["2", "1"],
            },
        ]
    }


def write_inventory(migrated_database, event_id: UUID, zones: list[ZoneDraft]) -> None:
    engine = migrated_database["engine"]
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSession() as session:
        SqlAlchemyInventoryRepository(session).replace_inventory(event_id, zones)
        session.commit()


def test_put_inventory_requires_auth(client, event_client) -> None:
    response = client.put(f"/v1/events/{uuid4()}/inventory", json=payload())

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert event_client.calls == []


def test_put_inventory_forbidden_role(client, event_client) -> None:
    event_id = uuid4()
    auth(roles={"CUSTOMER"})
    event_client.event = event_snapshot(event_id, uuid4())

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert event_client.calls == []


def test_put_inventory_forbidden_other_owner(client, event_client) -> None:
    event_id = uuid4()
    auth(roles={"EVENT_OWNER"})
    event_client.event = event_snapshot(event_id, uuid4())

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_put_inventory_admin_can_configure_other_owner(client, event_client) -> None:
    event_id = uuid4()
    auth(roles={"ADMIN"})
    event_client.event = event_snapshot(event_id, uuid4())

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 200
    assert response.json()["ready"] is True


def test_put_inventory_event_not_found(client, event_client) -> None:
    event_id = uuid4()
    auth()
    event_client.exc = AppError(404, "EVENT_NOT_FOUND", "Event not found")

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 404
    assert response.json()["code"] == "EVENT_NOT_FOUND"


def test_put_inventory_event_unavailable(client, event_client) -> None:
    event_id = uuid4()
    auth()
    event_client.exc = AppError(
        503, "EVENT_SERVICE_UNAVAILABLE", "Event service unavailable"
    )

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 503
    assert response.json()["code"] == "EVENT_SERVICE_UNAVAILABLE"


def test_put_inventory_auth_failure_preserves_existing_inventory(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    auth()
    write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="OLD", name="Old", kind=ZoneKind.GENERAL, capacity=2)],
    )
    event_client.exc = AppError(
        503, "EVENT_SERVICE_UNAVAILABLE", "Event service unavailable"
    )

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 503
    with migrated_database["engine"].connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT code || ':' || available FROM sales.zones "
                    "WHERE event_id=:id"
                ),
                {"id": event_id},
            )
            == "OLD:2"
        )
        assert connection.scalar(text("SELECT count(*) FROM sales.reservations")) == 0
        assert (
            connection.scalar(text("SELECT count(*) FROM sales.idempotency_keys")) == 0
        )


def test_inventory_event_lookup_has_no_active_business_transaction(
    migrated_database,
) -> None:
    event_id = uuid4()
    owner_id = uuid4()
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as session:
        states = []

        class TransactionProbe:
            def get_event(self, requested_id, *, correlation_id):
                states.append(session.in_transaction())
                return event_snapshot(requested_id, owner_id)

        result = put_inventory(
            event_id,
            InventoryPut.model_validate(payload()),
            AuthenticatedUser(user_id=owner_id, roles={"EVENT_OWNER"}),
            repo=SqlAlchemyInventoryRepository(session),
            session=session,
            event_catalog=TransactionProbe(),
            correlation_id="transaction-probe",
            seat_batch_size=100,
        )

    assert result.event_id == event_id
    assert states == [False]


def test_put_inventory_rejects_published_event(client, event_client) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner, status="PUBLISHED")

    response = client.put(f"/v1/events/{event_id}/inventory", json=payload())

    assert response.status_code == 409
    assert response.json()["code"] == "EVENT_NOT_EDITABLE"


def test_put_inventory_success_persists_mixed_inventory(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner)

    response = client.put(
        f"/v1/events/{event_id}/inventory",
        json=payload(),
        headers={"X-Correlation-ID": "corr-inventory"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["eventId"] == str(event_id)
    assert body["ready"] is True
    assert [zone["code"] for zone in body["zones"]] == ["G", "N"]
    assert body["zones"][0] == {
        "code": "G",
        "name": "General",
        "kind": "GENERAL",
        "capacity": 3,
    }
    assert body["zones"][1]["seats"] == ["1", "2"]
    assert event_client.calls == [(event_id, "corr-inventory")]

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT available FROM sales.zones WHERE event_id=:id AND code='G'"
                ),
                {"id": event_id},
            )
            == 3
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM sales.seats WHERE event_id=:id"),
                {"id": event_id},
            )
            == 2
        )


def test_put_inventory_can_replace_without_reservations(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner)

    first = client.put(
        f"/v1/events/{event_id}/inventory",
        json={
            "zones": [{"code": "OLD", "name": "Old", "kind": "GENERAL", "capacity": 1}]
        },
    )
    assert first.status_code == 200

    second = client.put(
        f"/v1/events/{event_id}/inventory",
        json={
            "zones": [
                {
                    "code": "NEW",
                    "name": "New",
                    "kind": "NUMBERED",
                    "capacity": 1,
                    "seats": ["A"],
                }
            ]
        },
    )

    assert second.status_code == 200
    assert [zone["code"] for zone in second.json()["zones"]] == ["NEW"]
    engine = migrated_database["engine"]
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM sales.zones WHERE event_id=:id"),
                {"id": event_id},
            )
            == 1
        )


def test_put_inventory_rejects_when_reservations_exist(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner)
    write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="OLD", name="Old", kind=ZoneKind.GENERAL, capacity=1)],
    )
    engine = migrated_database["engine"]
    now = datetime.now(UTC)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sales.reservations "
                "(id, event_id, customer_id, status, expires_at, created_at, "
                "updated_at) "
                "VALUES (:id, :event_id, :customer_id, 'HELD', :expires_at, "
                ":created_at, :updated_at)"
            ),
            {
                "id": uuid4(),
                "event_id": event_id,
                "customer_id": uuid4(),
                "expires_at": now + timedelta(minutes=10),
                "created_at": now,
                "updated_at": now,
            },
        )

    response = client.put(
        f"/v1/events/{event_id}/inventory",
        json={
            "zones": [{"code": "NEW", "name": "New", "kind": "GENERAL", "capacity": 2}]
        },
    )

    assert response.status_code == 409
    assert response.json()["code"] == "INVENTORY_HAS_RESERVATIONS"
    with engine.connect() as conn:
        assert list(
            conn.execute(
                text("SELECT code FROM sales.zones WHERE event_id=:id"),
                {"id": event_id},
            ).scalars()
        ) == ["OLD"]


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"zones": []},
        {
            "zones": [
                {"code": "G", "name": "General", "kind": "GENERAL", "capacity": 1},
                {"code": "G", "name": "Otra", "kind": "GENERAL", "capacity": 1},
            ]
        },
        {
            "zones": [
                {
                    "code": "G",
                    "name": "General",
                    "kind": "GENERAL",
                    "capacity": 2,
                    "seats": ["1"],
                }
            ]
        },
        {
            "zones": [
                {
                    "code": "N",
                    "name": "Numerada",
                    "kind": "NUMBERED",
                    "capacity": 2,
                    "seats": ["1"],
                }
            ]
        },
        {
            "zones": [
                {
                    "code": "N",
                    "name": "Numerada",
                    "kind": "NUMBERED",
                    "capacity": 2,
                    "seats": ["1", "1"],
                }
            ]
        },
        {"zones": [{"code": "G", "name": "General", "kind": "GENERAL", "capacity": 0}]},
    ],
)
def test_put_inventory_rejects_invalid_payload(
    client, event_client, invalid_payload
) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner)

    response = client.put(f"/v1/events/{event_id}/inventory", json=invalid_payload)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert event_client.calls == []


def test_get_availability_without_inventory_returns_404(client) -> None:
    response = client.get(f"/v1/events/{uuid4()}/availability")

    assert response.status_code == 404
    assert response.json()["code"] == "INVENTORY_NOT_FOUND"


def test_get_availability_general_is_public(client, event_client) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner)
    created = client.put(
        f"/v1/events/{event_id}/inventory",
        json={
            "zones": [
                {"code": "G", "name": "General", "kind": "GENERAL", "capacity": 4}
            ]
        },
    )
    assert created.status_code == 200

    response = client.get(f"/v1/events/{event_id}/availability")

    assert response.status_code == 200
    body = response.json()
    assert body["eventId"] == str(event_id)
    assert body["zones"] == [
        {"code": "G", "kind": "GENERAL", "capacity": 4, "available": 4}
    ]


def test_get_availability_numbered_excludes_held_and_sold(
    client, event_client, migrated_database
) -> None:
    event_id = uuid4()
    owner = auth()
    event_client.event = event_snapshot(event_id, owner)
    created = client.put(
        f"/v1/events/{event_id}/inventory",
        json={
            "zones": [
                {
                    "code": "N",
                    "name": "Numerada",
                    "kind": "NUMBERED",
                    "capacity": 3,
                    "seats": ["1", "2", "3"],
                }
            ]
        },
    )
    assert created.status_code == 200

    engine = migrated_database["engine"]
    now = datetime.now(UTC)
    with engine.begin() as conn:
        zone_id = conn.scalar(
            text("SELECT id FROM sales.zones WHERE event_id=:id AND code='N'"),
            {"id": event_id},
        )
        reservation_id = uuid4()
        conn.execute(
            text(
                "INSERT INTO sales.reservations "
                "(id, event_id, customer_id, status, expires_at, created_at, "
                "updated_at) "
                "VALUES (:id, :event_id, :customer_id, 'HELD', :expires_at, "
                ":created_at, :updated_at)"
            ),
            {
                "id": reservation_id,
                "event_id": event_id,
                "customer_id": uuid4(),
                "expires_at": now + timedelta(minutes=10),
                "created_at": now,
                "updated_at": now,
            },
        )
        conn.execute(
            text(
                "UPDATE sales.seats SET status='HELD', reservation_id=:reservation_id "
                "WHERE zone_id=:zone_id AND code='1'"
            ),
            {"reservation_id": reservation_id, "zone_id": zone_id},
        )
        conn.execute(
            text(
                "UPDATE sales.seats SET status='SOLD' "
                "WHERE zone_id=:zone_id AND code='2'"
            ),
            {"zone_id": zone_id},
        )

    response = client.get(f"/v1/events/{event_id}/availability")

    assert response.status_code == 200
    assert response.json()["zones"] == [
        {
            "code": "N",
            "kind": "NUMBERED",
            "capacity": 3,
            "available": 1,
            "availableSeats": ["3"],
        }
    ]
