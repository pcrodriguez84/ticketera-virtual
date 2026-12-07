from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_event_catalog_client
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.main import app


def _write_inventory(migrated_database, event_id: UUID, zones: list[ZoneDraft]) -> None:
    engine = migrated_database["engine"]
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSession() as session:
        SqlAlchemyInventoryRepository(session).replace_inventory(event_id, zones)
        session.commit()


def _insert_empty_inventory(migrated_database, event_id: UUID) -> None:
    now = datetime.now(UTC)
    with migrated_database["engine"].begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sales.event_inventories "
                "(event_id, created_at, updated_at) "
                "VALUES (:event_id, :now, :now)"
            ),
            {"event_id": event_id, "now": now},
        )


def _add_general_seat(
    migrated_database, event_id: UUID, zone_code: str, seat_code: str
) -> None:
    now = datetime.now(UTC)
    with migrated_database["engine"].begin() as conn:
        zone_id = conn.scalar(
            text("SELECT id FROM sales.zones WHERE event_id=:event_id AND code=:code"),
            {"event_id": event_id, "code": zone_code},
        )
        conn.execute(
            text(
                "INSERT INTO sales.seats "
                "(id, event_id, zone_id, code, status, reservation_id, "
                "created_at, updated_at) "
                "VALUES (:id, :event_id, :zone_id, :code, 'AVAILABLE', NULL, "
                ":now, :now)"
            ),
            {
                "id": uuid4(),
                "event_id": event_id,
                "zone_id": zone_id,
                "code": seat_code,
                "now": now,
            },
        )


def _set_numbered_capacity(
    migrated_database, event_id: UUID, zone_code: str, capacity: int
) -> None:
    with migrated_database["engine"].begin() as conn:
        conn.execute(
            text(
                "UPDATE sales.zones SET capacity=:capacity "
                "WHERE event_id=:event_id AND code=:code"
            ),
            {
                "capacity": capacity,
                "event_id": event_id,
                "code": zone_code,
            },
        )


def _snapshot(migrated_database, event_id: UUID) -> tuple:
    with migrated_database["engine"].connect() as conn:
        inventory = tuple(
            conn.execute(
                text(
                    "SELECT event_id, created_at, updated_at "
                    "FROM sales.event_inventories WHERE event_id=:event_id"
                ),
                {"event_id": event_id},
            ).all()
        )
        zones = tuple(
            conn.execute(
                text(
                    "SELECT id, code, kind, capacity, available, created_at, "
                    "updated_at FROM sales.zones "
                    "WHERE event_id=:event_id ORDER BY code"
                ),
                {"event_id": event_id},
            ).all()
        )
        seats = tuple(
            conn.execute(
                text(
                    "SELECT id, zone_id, code, status, reservation_id, "
                    "created_at, updated_at FROM sales.seats "
                    "WHERE event_id=:event_id ORDER BY zone_id, code"
                ),
                {"event_id": event_id},
            ).all()
        )
    return inventory, zones, seats


def test_readiness_requires_authentication(db_client) -> None:
    response = db_client.get(f"/internal/v1/events/{uuid4()}/inventory-readiness")

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_without_inventory_returns_200_and_reason(
    db_client, service_auth
) -> None:
    event_id = uuid4()
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": False,
        "reasons": ["inventory_not_configured"],
    }


def test_readiness_with_inventory_without_zones(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _insert_empty_inventory(migrated_database, event_id)
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": False,
        "reasons": ["inventory_has_no_zones"],
    }


def test_readiness_general_zone_without_seats_is_ready(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=3)],
    )
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": True,
        "reasons": [],
    }


def test_readiness_numbered_zone_with_correct_seats_is_ready(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=2,
                seats=("1", "2"),
            )
        ],
    )
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": True,
        "reasons": [],
    }


def test_readiness_numbered_zone_with_incorrect_seat_count(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=2,
                seats=("1", "2"),
            )
        ],
    )
    _set_numbered_capacity(migrated_database, event_id, "N", 3)
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": False,
        "reasons": ["numbered_zone_seat_count_mismatch"],
    }


def test_readiness_general_zone_with_seats_is_not_ready(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=2)],
    )
    _add_general_seat(migrated_database, event_id, "G", "S1")
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": False,
        "reasons": ["general_zone_has_seats"],
    }


def test_readiness_mixed_inventory_is_ready(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [
            ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=3),
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=2,
                seats=("1", "2"),
            ),
        ],
    )
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": True,
        "reasons": [],
    }


def test_readiness_reasons_are_deduplicated_and_sorted(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [
            ZoneDraft(code="G1", name="General 1", kind=ZoneKind.GENERAL, capacity=2),
            ZoneDraft(code="G2", name="General 2", kind=ZoneKind.GENERAL, capacity=2),
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            ),
        ],
    )
    _add_general_seat(migrated_database, event_id, "G1", "G1-1")
    _add_general_seat(migrated_database, event_id, "G2", "G2-1")
    _set_numbered_capacity(migrated_database, event_id, "N", 2)
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 200
    assert response.json() == {
        "eventId": str(event_id),
        "ready": False,
        "reasons": [
            "general_zone_has_seats",
            "numbered_zone_seat_count_mismatch",
        ],
    }


def test_readiness_database_failure_returns_503(
    db_client, service_auth, monkeypatch
) -> None:
    event_id = uuid4()
    service_auth()

    def fail_get_inventory(self, checked_event_id):
        raise OperationalError("SELECT 1", {}, Exception("database down"))

    monkeypatch.setattr(
        SqlAlchemyInventoryRepository,
        "get_inventory",
        fail_get_inventory,
    )

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert response.json()["correlationId"]


def test_readiness_database_failure_during_zone_query_returns_503(
    db_client, migrated_database, service_auth, monkeypatch
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=1)],
    )
    service_auth()

    def fail_zone_query(self, checked_event_id):
        raise OperationalError("SELECT 1", {}, Exception("database down"))

    monkeypatch.setattr(
        SqlAlchemyInventoryRepository,
        "list_zones_with_seat_counts",
        fail_zone_query,
    )

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


def test_readiness_does_not_call_event_service(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=1)],
    )
    service_auth()

    class EventServiceMustNotBeCalled:
        def get_event(self, event_id, *, correlation_id):
            raise AssertionError("Event Service must not be called")

    app.dependency_overrides[get_event_catalog_client] = lambda: (
        EventServiceMustNotBeCalled()
    )
    try:
        response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")
    finally:
        app.dependency_overrides.pop(get_event_catalog_client, None)

    assert response.status_code == 200
    assert response.json()["ready"] is True


def test_readiness_does_not_modify_database(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [
            ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=2),
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("1",),
            ),
        ],
    )
    before = _snapshot(migrated_database, event_id)
    service_auth()

    response = db_client.get(f"/internal/v1/events/{event_id}/inventory-readiness")

    after = _snapshot(migrated_database, event_id)
    assert response.status_code == 200
    assert response.json()["ready"] is True
    assert after == before


def test_readiness_response_matches_event_client_contract(
    db_client, migrated_database, service_auth
) -> None:
    event_id = uuid4()
    _write_inventory(
        migrated_database,
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=1)],
    )
    service_auth()

    response = db_client.get(
        f"/internal/v1/events/{event_id}/inventory-readiness",
        headers={"X-Correlation-ID": "corr-readiness"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"eventId", "ready", "reasons"}
    assert isinstance(payload["ready"], bool)
    assert isinstance(payload["reasons"], list)
    assert all(isinstance(reason, str) for reason in payload["reasons"])
    assert UUID(payload["eventId"]) == event_id
