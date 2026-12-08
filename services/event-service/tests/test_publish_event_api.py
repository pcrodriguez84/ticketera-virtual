from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.api.deps import (
    AuthenticatedUser,
    get_current_user,
    get_db_session,
    get_sales_readiness_client,
    get_service_token_provider,
)
from app.application.ports.sales_readiness import InventoryReadiness
from app.core.errors import AppError
from app.main import app


class FakeSalesReadinessClient:
    def __init__(self, *, ready=True, exc: Exception | None = None):
        self.ready = ready
        self.exc = exc
        self.calls: list[tuple[UUID, str]] = []

    def get_inventory_readiness(self, event_id: UUID, *, correlation_id: str):
        self.calls.append((event_id, correlation_id))
        if self.exc:
            raise self.exc
        return InventoryReadiness(event_id=event_id, ready=self.ready)


class FakeTokenProvider:
    def get_token(self) -> str:
        return "test-service-token"


@pytest.fixture
def client(migrated_database):
    engine = migrated_database["engine"]
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db_session():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_service_token_provider] = lambda: FakeTokenProvider()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def clean_events(migrated_database):
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE events.outbox_messages CASCADE"))
        conn.execute(text("TRUNCATE TABLE events.events RESTART IDENTITY CASCADE"))
    yield


def auth(user_id: UUID | None = None, roles: set[str] | None = None):
    uid = user_id or uuid4()
    user_roles = roles or {"EVENT_OWNER"}

    def override_user():
        return AuthenticatedUser(user_id=uid, roles=user_roles)

    app.dependency_overrides[get_current_user] = override_user
    return uid


def event_payload(**overrides):
    base = {
        "title": "Concierto",
        "description": "Show",
        "startsAt": "2026-12-01T20:00:00Z",
        "endsAt": "2026-12-01T23:00:00Z",
        "venue": {"name": "Teatro", "city": "Bahía Blanca", "address": "Calle 1"},
    }
    base.update(overrides)
    return base


def _set_published(migrated_database, event_id: str, published_at=None):
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE events.events SET status='PUBLISHED', "
                "published_at=:p WHERE id=:id"
            ),
            {"p": published_at or datetime.now(UTC), "id": event_id},
        )


def test_publish_requires_auth(client):
    resp = client.post(f"/v1/events/{uuid4()}/publish")
    assert resp.status_code == 401


def test_publish_forbidden_role(client):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    auth(roles={"CUSTOMER"})
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient()
    )
    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 403


def test_publish_forbidden_other_owner(client):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    auth(user_id=uuid4(), roles={"EVENT_OWNER"})
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient()
    )
    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 403
    assert owner is not None


def test_publish_not_found(client):
    auth(roles={"EVENT_OWNER"})
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient()
    )
    resp = client.post(f"/v1/events/{uuid4()}/publish")
    assert resp.status_code == 404


def test_publish_ready_true(client):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    sales = FakeSalesReadinessClient(ready=True)
    app.dependency_overrides[get_sales_readiness_client] = lambda: sales

    resp = client.post(
        f"/v1/events/{created['id']}/publish",
        headers={"X-Correlation-ID": "corr-pub"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PUBLISHED"
    assert body["version"] == 2
    assert body["publishedAt"] is not None
    assert sales.calls == [(UUID(created["id"]), "corr-pub")]


def test_publish_ready_false_returns_409_and_keeps_draft(client, migrated_database):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient(ready=False)
    )

    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 409
    assert resp.json()["code"] == "EVENT_NOT_READY"

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        row = (
            conn.execute(
                text(
                    "SELECT status, version, published_at "
                    "FROM events.events WHERE id=:id"
                ),
                {"id": created["id"]},
            )
            .mappings()
            .one()
        )
    assert row["status"] == "DRAFT"
    assert row["version"] == 1
    assert row["published_at"] is None


def test_publish_sales_unavailable_returns_503_and_keeps_draft(
    client, migrated_database
):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient(
            exc=AppError(503, "SALES_UNAVAILABLE", "Sales service unavailable")
        )
    )

    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 503
    assert resp.json()["code"] == "SALES_UNAVAILABLE"

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        row = (
            conn.execute(
                text("SELECT status, version FROM events.events WHERE id=:id"),
                {"id": created["id"]},
            )
            .mappings()
            .one()
        )
    assert row["status"] == "DRAFT"
    assert row["version"] == 1


def test_publish_already_published_is_idempotent_no_sales_call(
    client, migrated_database
):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    published_at = datetime(2026, 12, 1, tzinfo=UTC)
    _set_published(migrated_database, created["id"], published_at=published_at)
    sales = FakeSalesReadinessClient(ready=True)
    app.dependency_overrides[get_sales_readiness_client] = lambda: sales

    auth(user_id=owner, roles={"EVENT_OWNER"})
    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PUBLISHED"
    assert body["version"] == 1
    assert sales.calls == []


def test_publish_auth_unavailable_no_mutation(client, migrated_database):
    auth()
    draft = client.post("/v1/events", json=event_payload()).json()
    # Exercise real dependency wiring with no provisioned Identity credential.
    del app.dependency_overrides[get_service_token_provider]
    response = client.post(
        f"/v1/events/{draft['id']}/publish", headers={"X-Correlation-ID": "p2"}
    )
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_AUTH_UNAVAILABLE"
    assert response.json()["correlationId"] == "p2"
    with migrated_database["engine"].connect() as conn:
        assert tuple(
            conn.execute(
                text(
                    "SELECT status, version, published_at FROM events.events "
                    "WHERE id=:id"
                ),
                {"id": draft["id"]},
            ).one()
        ) == ("DRAFT", 1, None)
        assert conn.scalar(text("SELECT count(*) FROM events.outbox_messages")) == 0


def test_publish_already_published_forbidden_for_other_user(client, migrated_database):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    _set_published(migrated_database, created["id"])
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient()
    )

    auth(user_id=uuid4(), roles={"EVENT_OWNER"})
    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 403


def test_publish_admin_can_publish_other_owner_event(client):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    auth(user_id=uuid4(), roles={"ADMIN"})
    sales = FakeSalesReadinessClient(ready=True)
    app.dependency_overrides[get_sales_readiness_client] = lambda: sales

    resp = client.post(f"/v1/events/{created['id']}/publish")
    assert resp.status_code == 200
    assert resp.json()["status"] == "PUBLISHED"
    assert resp.json()["ownerId"] == str(owner)


def test_publish_conflict_when_event_modified_during_sales_check(
    client, migrated_database
):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    event_id = created["id"]

    class MutatingSalesReadinessClient:
        def __init__(self):
            self.calls = 0

        def get_inventory_readiness(self, _event_id: UUID, *, correlation_id: str):
            self.calls += 1
            engine = migrated_database["engine"]
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE events.events "
                        "SET title='Modificado', version=version+1, "
                        "updated_at=:u WHERE id=:id"
                    ),
                    {"u": datetime.now(UTC), "id": event_id},
                )
            return InventoryReadiness(event_id=UUID(event_id), ready=True)

    sales = MutatingSalesReadinessClient()
    app.dependency_overrides[get_sales_readiness_client] = lambda: sales
    auth(user_id=owner, roles={"EVENT_OWNER"})
    resp = client.post(f"/v1/events/{event_id}/publish")

    assert resp.status_code == 409
    assert resp.json()["code"] == "EVENT_CONFLICT"
    assert sales.calls == 1

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        row = (
            conn.execute(
                text("SELECT status, version, title FROM events.events WHERE id=:id"),
                {"id": event_id},
            )
            .mappings()
            .one()
        )
    assert row["status"] == "DRAFT"
    assert row["version"] == 2
    assert row["title"] == "Modificado"


def test_publish_concurrent_request_returns_idempotent_success(client):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    event_id = UUID(created["id"])

    calls = {"n": 0}

    class ConcurrentSalesReadinessClient:
        def get_inventory_readiness(
            self, checked_event_id: UUID, *, correlation_id: str
        ):
            calls["n"] += 1
            # Simulate concurrent publish while Sales is checking.
            if calls["n"] == 1:
                with TestClient(app) as other_client:
                    app.dependency_overrides[get_sales_readiness_client] = lambda: (
                        FakeSalesReadinessClient(ready=True)
                    )
                    other = other_client.post(
                        f"/v1/events/{event_id}/publish",
                        headers={"X-Correlation-ID": "other"},
                    )
                    assert other.status_code == 200
                    assert other.json()["status"] == "PUBLISHED"
            return InventoryReadiness(event_id=checked_event_id, ready=True)

    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        ConcurrentSalesReadinessClient()
    )
    auth(user_id=owner, roles={"EVENT_OWNER"})
    resp = client.post(f"/v1/events/{event_id}/publish")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PUBLISHED"
    assert body["version"] == 2
