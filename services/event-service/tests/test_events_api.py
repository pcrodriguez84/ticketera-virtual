from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.api.deps import AuthenticatedUser, get_current_user, get_db_session
from app.main import app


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


def clear_auth():
    app.dependency_overrides.pop(get_current_user, None)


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


def test_create_event_requires_auth(client) -> None:
    response = client.post("/v1/events", json=event_payload())

    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "UNAUTHORIZED"
    assert UUID(body["correlationId"])


def test_create_event_forbidden_for_customer(client) -> None:
    auth(roles={"CUSTOMER"})
    response = client.post("/v1/events", json=event_payload())

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_create_event_success(client) -> None:
    owner_id = auth(roles={"EVENT_OWNER"})
    response = client.post(
        "/v1/events", json=event_payload(), headers={"X-Correlation-ID": "corr-1"}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["ownerId"] == str(owner_id)
    assert body["status"] == "DRAFT"
    assert body["version"] == 1
    assert UUID(body["id"])


def test_create_event_rejects_owner_id_in_body(client) -> None:
    auth(roles={"EVENT_OWNER"})
    payload = event_payload()
    payload["ownerId"] = str(uuid4())
    response = client.post("/v1/events", json=payload)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_create_event_rejects_invalid_dates(client) -> None:
    auth(roles={"EVENT_OWNER"})
    payload = event_payload(
        startsAt="2026-12-01T23:00:00Z", endsAt="2026-12-01T20:00:00Z"
    )
    response = client.post("/v1/events", json=payload)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_list_public_excludes_drafts(client) -> None:
    owner = auth(roles={"EVENT_OWNER"})
    draft = client.post("/v1/events", json=event_payload(title="Draft")).json()
    clear_auth()
    response = client.get("/v1/events")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 0
    assert body["items"] == []
    assert draft["ownerId"] == str(owner)


def test_list_mine_requires_auth(client) -> None:
    response = client.get("/v1/events", params={"mine": "true"})
    assert response.status_code == 401


def test_list_mine_returns_own_drafts(client) -> None:
    owner = auth(roles={"EVENT_OWNER"})
    client.post("/v1/events", json=event_payload(title="Mio"))
    other = uuid4()
    auth(user_id=other, roles={"EVENT_OWNER"})
    client.post("/v1/events", json=event_payload(title="Otro"))
    auth(user_id=owner, roles={"EVENT_OWNER"})

    response = client.get("/v1/events", params={"mine": "true"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Mio"


def test_get_published_event_is_public(client, migrated_database) -> None:
    owner = auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    event_id = created["id"]
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE events.events SET status='PUBLISHED', "
                "published_at=:p WHERE id=:id"
            ),
            {"p": datetime.now(UTC), "id": event_id},
        )
    clear_auth()

    response = client.get(f"/v1/events/{event_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "PUBLISHED"
    assert response.json()["ownerId"] == str(owner)


def test_get_draft_forbidden_for_other_user(client) -> None:
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    auth(roles={"EVENT_OWNER"})
    response = client.get(f"/v1/events/{created['id']}")
    assert response.status_code == 403


def test_get_missing_event_returns_404(client) -> None:
    response = client.get(f"/v1/events/{uuid4()}")
    assert response.status_code == 404
    assert response.json()["code"] == "EVENT_NOT_FOUND"


def test_patch_draft_by_owner(client) -> None:
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    response = client.patch(
        f"/v1/events/{created['id']}", json={"title": "Nuevo título"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Nuevo título"
    assert body["version"] == 2


def test_patch_rejects_other_owner(client) -> None:
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    auth(roles={"EVENT_OWNER"})
    response = client.patch(
        f"/v1/events/{created['id']}", json={"title": "Título ajeno"}
    )
    assert response.status_code == 403


def test_patch_published_returns_409(client, migrated_database) -> None:
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    engine = migrated_database["engine"]
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE events.events SET status='PUBLISHED' WHERE id=:id"),
            {"id": created["id"]},
        )

    response = client.patch(
        f"/v1/events/{created['id']}", json={"title": "Nuevo título"}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "EVENT_NOT_EDITABLE"


def test_patch_invalid_dates_returns_422(client) -> None:
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    response = client.patch(
        f"/v1/events/{created['id']}",
        json={"startsAt": "2026-12-02T20:00:00Z", "endsAt": "2026-12-01T20:00:00Z"},
    )
    assert response.status_code == 422


def test_patch_empty_body_returns_422(client) -> None:
    auth(roles={"EVENT_OWNER"})
    created = client.post("/v1/events", json=event_payload()).json()
    response = client.patch(f"/v1/events/{created['id']}", json={})
    assert response.status_code == 422


def test_pagination_bounds(client) -> None:
    response = client.get("/v1/events", params={"page": 0})
    assert response.status_code == 422
    response = client.get("/v1/events", params={"pageSize": 101})
    assert response.status_code == 422
