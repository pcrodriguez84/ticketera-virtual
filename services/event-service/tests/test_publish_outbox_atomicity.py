from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.api.deps import (
    AuthenticatedUser,
    get_current_user,
    get_db_session,
    get_sales_readiness_client,
    get_service_token_provider,
)
from app.application.ports.sales_readiness import InventoryReadiness
from app.infrastructure.db.models.outbox_message import OutboxMessageModel
from app.main import app


class FakeSalesReadinessClient:
    def get_inventory_readiness(self, event_id: UUID, *, correlation_id: str):
        return InventoryReadiness(event_id=event_id, ready=True)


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
    app.dependency_overrides[get_sales_readiness_client] = lambda: (
        FakeSalesReadinessClient()
    )
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def clean_events(migrated_database):
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE events.events RESTART IDENTITY CASCADE"))
        conn.execute(text("TRUNCATE TABLE events.outbox_messages CASCADE"))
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
        "venue": {"name": "Teatro", "city": "Bahia Blanca", "address": "Calle 1"},
    }
    base.update(overrides)
    return base


def test_publish_creates_outbox_atomically(client, migrated_database):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()

    resp = client.post(
        f"/v1/events/{created['id']}/publish",
        headers={"X-Correlation-ID": "corr-outbox"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PUBLISHED"
    assert body["version"] == 2

    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine)
    with Session() as session:
        outbox = session.scalars(select(OutboxMessageModel)).one()
        assert str(outbox.aggregate_id) == created["id"]
        assert outbox.aggregate_type == "event"
        assert outbox.event_type == "event.published.v1"
        assert outbox.aggregate_version == 2
        assert outbox.status == "PENDING"
        assert outbox.attempts == 0
        assert outbox.correlation_id == "corr-outbox"
        assert outbox.payload["eventId"] == created["id"]
        assert outbox.payload["messageId"] == str(outbox.id)
        assert outbox.payload["version"] == 2
        assert outbox.payload["data"]["title"] == "Concierto"
        assert outbox.payload["data"]["venue"]["name"] == "Teatro"


def test_publish_rollback_when_outbox_insert_fails(
    client, migrated_database, monkeypatch
):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()

    from app.infrastructure.db.repositories import event_repository as repo_module

    original = repo_module.SqlAlchemyEventRepository._to_outbox_model_dict

    def boom(self, outbox):
        raise RuntimeError("outbox insert failed")

    monkeypatch.setattr(
        repo_module.SqlAlchemyEventRepository, "_to_outbox_model_dict", boom
    )

    with pytest.raises(RuntimeError, match="outbox insert failed"):
        client.post(f"/v1/events/{created['id']}/publish")

    monkeypatch.setattr(
        repo_module.SqlAlchemyEventRepository, "_to_outbox_model_dict", original
    )

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        event_row = (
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
        outbox_count = conn.execute(
            text("SELECT COUNT(*) FROM events.outbox_messages")
        ).scalar_one()

    assert event_row["status"] == "DRAFT"
    assert event_row["version"] == 1
    assert event_row["published_at"] is None
    assert outbox_count == 0


def test_publish_idempotent_does_not_create_second_outbox(client, migrated_database):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()

    first = client.post(f"/v1/events/{created['id']}/publish")
    assert first.status_code == 200

    auth(user_id=owner, roles={"EVENT_OWNER"})
    second = client.post(f"/v1/events/{created['id']}/publish")
    assert second.status_code == 200
    assert second.json()["version"] == 2

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        outbox_count = conn.execute(
            text("SELECT COUNT(*) FROM events.outbox_messages WHERE aggregate_id=:id"),
            {"id": created["id"]},
        ).scalar_one()
    assert outbox_count == 1


def test_publish_outbox_payload_invalid_returns_safe_error_no_mutation(
    client, migrated_database, monkeypatch
):
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()

    from app.application.use_cases import events as use_cases

    def boom(**_kwargs):
        raise ValueError("bad payload")

    monkeypatch.setattr(use_cases, "build_event_published_payload", boom)
    resp = client.post(f"/v1/events/{created['id']}/publish")

    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "OUTBOX_PAYLOAD_INVALID"
    assert "correlationId" in body
    assert "bad payload" not in body["message"]
    assert body["message"] == "Could not build event publication message"

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        event_row = (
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
        outbox_count = conn.execute(
            text("SELECT COUNT(*) FROM events.outbox_messages")
        ).scalar_one()
    assert event_row["status"] == "DRAFT"
    assert event_row["version"] == 1
    assert event_row["published_at"] is None
    assert outbox_count == 0


def test_publish_concurrent_requests_single_outbox_row(client, migrated_database):
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    event_id = UUID(created["id"])

    calls = {"n": 0}

    class ConcurrentSalesReadinessClient:
        def get_inventory_readiness(
            self, checked_event_id: UUID, *, correlation_id: str
        ):
            calls["n"] += 1
            if calls["n"] == 1:
                with TestClient(app) as other_client:
                    app.dependency_overrides[get_sales_readiness_client] = lambda: (
                        FakeSalesReadinessClient()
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
    assert resp.json()["status"] == "PUBLISHED"
    assert resp.json()["version"] == 2

    engine = migrated_database["engine"]
    with engine.connect() as conn:
        event_row = (
            conn.execute(
                text("SELECT status, version FROM events.events WHERE id=:id"),
                {"id": str(event_id)},
            )
            .mappings()
            .one()
        )
        outbox_rows = (
            conn.execute(
                text(
                    "SELECT aggregate_id, event_type, aggregate_version, status "
                    "FROM events.outbox_messages WHERE aggregate_id=:id"
                ),
                {"id": str(event_id)},
            )
            .mappings()
            .all()
        )

    assert event_row["status"] == "PUBLISHED"
    assert event_row["version"] == 2
    assert len(outbox_rows) == 1
    assert str(outbox_rows[0]["aggregate_id"]) == str(event_id)
    assert outbox_rows[0]["event_type"] == "event.published.v1"
    assert outbox_rows[0]["aggregate_version"] == 2
    assert outbox_rows[0]["status"] == "PENDING"
