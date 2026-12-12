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
    get_jwt_verifier,
)
from app.application.ports.event_catalog import EventSnapshot
from app.application.use_cases.purchases import create_purchase
from app.application.use_cases.reservations import create_reservation
from app.core.config import get_settings
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.auth.jwt import JWTVerifier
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
from app.main import app
from app.schemas.purchase import PurchaseCreate
from app.schemas.reservation import Reservation, ReservationCreate
from tests.test_auth_jwt import StaticJWKSClient, _rsa_pair, _settings, _token


class FakeEventCatalogClient:
    def __init__(self) -> None:
        self.event: EventSnapshot | None = None

    def get_event(self, event_id: UUID, *, correlation_id: str) -> EventSnapshot:
        assert self.event is not None
        assert event_id == self.event.id
        return self.event


@pytest.fixture
def client(migrated_database):
    engine = migrated_database["engine"]
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db_session():
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db_session, None)
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture(autouse=True)
def clean_purchases(migrated_database):
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE sales.event_inventories, sales.idempotency_keys CASCADE"
            )
        )
    yield


@pytest.fixture
def payment_rejected():
    previous = app.dependency_overrides.get(get_settings)
    settings = get_settings().model_copy(update={"payment_simulation_approve": False})
    app.dependency_overrides[get_settings] = lambda: settings
    yield
    if previous is None:
        app.dependency_overrides.pop(get_settings, None)
    else:
        app.dependency_overrides[get_settings] = previous


def auth(user_id: UUID | None = None, roles: set[str] | None = None) -> UUID:
    user_id = user_id or uuid4()
    user_roles = roles or {"CUSTOMER"}

    def override_user():
        return AuthenticatedUser(user_id=user_id, roles=user_roles)

    app.dependency_overrides[get_current_user] = override_user
    return user_id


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
    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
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


def reserve(
    migrated_database,
    *,
    event_id: UUID,
    customer_id: UUID,
    selection: dict,
) -> Reservation:
    event_client = FakeEventCatalogClient()
    event_client.event = event_snapshot(event_id)
    payload = ReservationCreate.model_validate(
        {"eventId": str(event_id), "selections": [selection]}
    )
    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    with session_factory() as session:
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


def headers(key: str = "purchase-key-0001", correlation: str = "corr") -> dict:
    return {
        "Idempotency-Key": key,
        "X-Correlation-ID": correlation,
    }


def purchase_payload(reservation_id: UUID) -> dict:
    return {"reservationId": str(reservation_id)}


def count_rows(migrated_database, model) -> int:
    session_factory = sessionmaker(bind=migrated_database["engine"])
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def idempotency_row(migrated_database, customer_id: UUID, key: str):
    with migrated_database["engine"].connect() as connection:
        return connection.execute(
            text(
                "SELECT result, response_status, response_body "
                "FROM sales.idempotency_keys "
                "WHERE customer_id=:customer_id AND key=:key"
            ),
            {"customer_id": customer_id, "key": key},
        ).one_or_none()


def count_purchase_keys(migrated_database) -> int:
    session_factory = sessionmaker(bind=migrated_database["engine"])
    with session_factory() as session:
        return (
            session.scalar(
                select(func.count())
                .select_from(IdempotencyKeyModel)
                .where(IdempotencyKeyModel.operation == "PURCHASE_CREATE")
            )
            or 0
        )


def reservation_row(migrated_database, reservation_id: UUID):
    with migrated_database["engine"].connect() as connection:
        return connection.execute(
            text("SELECT status FROM sales.reservations WHERE id=:reservation_id"),
            {"reservation_id": reservation_id},
        ).one()


def zone_available(migrated_database, event_id: UUID, code: str = "G") -> int | None:
    with migrated_database["engine"].connect() as connection:
        return connection.scalar(
            text(
                "SELECT available FROM sales.zones "
                "WHERE event_id=:event_id AND code=:code"
            ),
            {"event_id": event_id, "code": code},
        )


def test_purchase_requires_authentication(client, migrated_database) -> None:
    response = client.post(
        "/v1/purchases",
        json=purchase_payload(uuid4()),
        headers=headers(),
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert count_rows(migrated_database, PurchaseModel) == 0


def test_purchase_forbidden_for_event_owner(client, migrated_database) -> None:
    auth(roles={"EVENT_OWNER"})

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(uuid4()),
        headers=headers(),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert count_rows(migrated_database, PurchaseModel) == 0


def test_creates_general_purchase_with_tickets(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=3)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 2},
    )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="general-purchase-1", correlation="corr-purchase"),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["reservationId"] == str(reservation.id)
    assert body["customerId"] == str(customer_id)
    assert body["status"] == "CONFIRMED"
    assert len(body["tickets"]) == 2
    assert {ticket["zoneCode"] for ticket in body["tickets"]} == {"G"}
    assert all("seatCode" not in ticket for ticket in body["tickets"])
    assert {ticket["eventId"] for ticket in body["tickets"]} == {str(event_id)}
    assert reservation_row(migrated_database, reservation.id).status == "CONSUMED"
    assert zone_available(migrated_database, event_id) == 1
    assert count_rows(migrated_database, PurchaseModel) == 1
    assert count_rows(migrated_database, TicketModel) == 2

    stored = idempotency_row(migrated_database, customer_id, "general-purchase-1")
    assert stored.result == "PURCHASE_CONFIRMED"
    assert stored.response_status == 201


def test_creates_numbered_purchase_with_tickets(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [numbered_zone("1", "2")])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "N", "seatCodes": ["2", "1"]},
    )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="numbered-purchase-1"),
    )

    assert response.status_code == 201
    body = response.json()
    assert len(body["tickets"]) == 2
    assert {ticket["zoneCode"] for ticket in body["tickets"]} == {"N"}
    assert {ticket["seatCode"] for ticket in body["tickets"]} == {"1", "2"}
    assert reservation_row(migrated_database, reservation.id).status == "CONSUMED"
    assert count_rows(migrated_database, PurchaseModel) == 1
    assert count_rows(migrated_database, TicketModel) == 2

    with migrated_database["engine"].connect() as connection:
        seats = connection.execute(
            text(
                "SELECT status, reservation_id FROM sales.seats "
                "WHERE event_id=:event_id"
            ),
            {"event_id": event_id},
        ).all()
    assert [(seat.status, seat.reservation_id) for seat in seats] == [
        ("SOLD", None),
        ("SOLD", None),
    ]


def test_admin_purchases_own_reservation(client, migrated_database) -> None:
    event_id = uuid4()
    admin_id = auth(roles={"ADMIN"})
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=admin_id,
        selection={"zoneCode": "G", "quantity": 1},
    )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="admin-purchase-1"),
    )

    assert response.status_code == 201
    assert response.json()["customerId"] == str(admin_id)


def test_rejected_purchase_releases_general_inventory(
    client, migrated_database, payment_rejected
) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=3)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 2},
    )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="declined-general-1", correlation="corr-declined"),
    )

    assert response.status_code == 409
    assert response.json() == {
        "code": "PAYMENT_DECLINED",
        "message": "Payment was declined",
        "correlationId": "corr-declined",
    }
    assert reservation_row(migrated_database, reservation.id).status == "CANCELLED"
    assert zone_available(migrated_database, event_id) == 3
    assert count_rows(migrated_database, PurchaseModel) == 0
    assert count_rows(migrated_database, TicketModel) == 0
    stored = idempotency_row(migrated_database, customer_id, "declined-general-1")
    assert stored.result == "PAYMENT_DECLINED"
    assert stored.response_status == 409


def test_rejected_purchase_releases_numbered_inventory(
    client, migrated_database, payment_rejected
) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [numbered_zone("1", "2")])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "N", "seatCodes": ["1", "2"]},
    )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="declined-numbered-1"),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "PAYMENT_DECLINED"
    assert reservation_row(migrated_database, reservation.id).status == "CANCELLED"
    assert count_rows(migrated_database, PurchaseModel) == 0
    assert count_rows(migrated_database, TicketModel) == 0

    with migrated_database["engine"].connect() as connection:
        seats = connection.execute(
            text(
                "SELECT status, reservation_id FROM sales.seats "
                "WHERE event_id=:event_id"
            ),
            {"event_id": event_id},
        ).all()
    assert [(seat.status, seat.reservation_id) for seat in seats] == [
        ("AVAILABLE", None),
        ("AVAILABLE", None),
    ]


def test_missing_reservation_returns_404(client, migrated_database) -> None:
    auth()

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(uuid4()),
        headers=headers(key="missing-reservation-1"),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "RESERVATION_NOT_FOUND"
    assert count_purchase_keys(migrated_database) == 0


@pytest.mark.parametrize("roles", [{"CUSTOMER"}, {"ADMIN"}])
def test_cannot_purchase_another_customers_reservation(
    client, migrated_database, roles
) -> None:
    event_id = uuid4()
    owner_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=owner_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    auth(roles=roles)

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="foreign-reservation-1"),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert reservation_row(migrated_database, reservation.id).status == "HELD"
    assert zone_available(migrated_database, event_id) == 0
    assert count_rows(migrated_database, PurchaseModel) == 0
    assert count_purchase_keys(migrated_database) == 0


def test_expired_reservation_returns_terminal(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations "
                "SET expires_at = clock_timestamp() - interval '1 second' "
                "WHERE id=:reservation_id"
            ),
            {"reservation_id": reservation.id},
        )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="expired-purchase-1"),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "RESERVATION_EXPIRED"
    assert reservation_row(migrated_database, reservation.id).status == "HELD"
    assert zone_available(migrated_database, event_id) == 1
    assert count_rows(migrated_database, PurchaseModel) == 0
    stored = idempotency_row(migrated_database, customer_id, "expired-purchase-1")
    assert stored.result == "RESERVATION_EXPIRED"


def test_already_expired_status_returns_terminal(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations SET status='EXPIRED' "
                "WHERE id=:reservation_id"
            ),
            {"reservation_id": reservation.id},
        )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="expired-status-1"),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "RESERVATION_EXPIRED"
    assert count_rows(migrated_database, PurchaseModel) == 0


@pytest.mark.parametrize("status", ["CONSUMED", "CANCELLED"])
def test_reservation_not_held_returns_terminal(
    client, migrated_database, status
) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations SET status=:status WHERE id=:reservation_id"
            ),
            {"status": status, "reservation_id": reservation.id},
        )

    response = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key=f"not-held-{status.lower()}"),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "RESERVATION_NOT_HELD"
    assert count_rows(migrated_database, PurchaseModel) == 0
    stored = idempotency_row(
        migrated_database, customer_id, f"not-held-{status.lower()}"
    )
    assert stored.result == "RESERVATION_NOT_HELD"


def test_replays_confirmed_purchase(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )

    first = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-confirmed-1", correlation="corr-first"),
    )
    second = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-confirmed-1", correlation="corr-second"),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json() == first.json()
    assert count_rows(migrated_database, PurchaseModel) == 1
    assert count_rows(migrated_database, TicketModel) == 1
    assert count_purchase_keys(migrated_database) == 1


def test_replays_declined_with_current_correlation(
    client, migrated_database, payment_rejected
) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )

    first = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-declined-1", correlation="corr-old"),
    )
    second = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-declined-1", correlation="corr-new"),
    )

    assert first.status_code == 409
    assert second.status_code == 409
    assert second.json()["code"] == "PAYMENT_DECLINED"
    assert first.json()["correlationId"] == "corr-old"
    assert second.json()["correlationId"] == "corr-new"
    assert zone_available(migrated_database, event_id) == 2
    assert count_rows(migrated_database, PurchaseModel) == 0
    assert count_purchase_keys(migrated_database) == 1


def test_replays_expired_with_current_correlation(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations "
                "SET expires_at = clock_timestamp() - interval '1 second' "
                "WHERE id=:reservation_id"
            ),
            {"reservation_id": reservation.id},
        )

    first = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-expired-1", correlation="corr-old"),
    )
    second = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-expired-1", correlation="corr-new"),
    )

    assert first.status_code == 409
    assert second.status_code == 409
    assert second.json()["code"] == "RESERVATION_EXPIRED"
    assert second.json()["correlationId"] == "corr-new"
    assert zone_available(migrated_database, event_id) == 0
    assert count_purchase_keys(migrated_database) == 1


def test_replays_not_held_with_current_correlation(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE sales.reservations SET status='CANCELLED' "
                "WHERE id=:reservation_id"
            ),
            {"reservation_id": reservation.id},
        )

    first = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-not-held-1", correlation="corr-old"),
    )
    second = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="replay-not-held-1", correlation="corr-new"),
    )

    assert first.status_code == 409
    assert second.status_code == 409
    assert second.json()["code"] == "RESERVATION_NOT_HELD"
    assert second.json()["correlationId"] == "corr-new"
    assert count_purchase_keys(migrated_database) == 1


def test_rejects_reused_key_with_different_body(client, migrated_database) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [general_zone(capacity=2)])
    first_reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    second_reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )

    first = client.post(
        "/v1/purchases",
        json=purchase_payload(first_reservation.id),
        headers=headers(key="reused-purchase-key", correlation="corr-first"),
    )
    second = client.post(
        "/v1/purchases",
        json=purchase_payload(second_reservation.id),
        headers=headers(key="reused-purchase-key", correlation="corr-second"),
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert reservation_row(migrated_database, second_reservation.id).status == "HELD"
    assert count_rows(migrated_database, PurchaseModel) == 1
    assert count_purchase_keys(migrated_database) == 1


def _run_purchase(
    migrated_database,
    reservation: Reservation,
    customer_id: UUID,
    key: str,
    barrier: Barrier,
):
    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    actor = AuthenticatedUser(user_id=customer_id, roles={"CUSTOMER"})
    payload = PurchaseCreate.model_validate(purchase_payload(reservation.id))
    barrier.wait()
    with session_factory() as session:
        return create_purchase(
            payload,
            actor,
            idempotency_key=key,
            correlation_id=f"corr-{key}",
            payment_approved=True,
            repo=SqlAlchemyPurchaseRepository(session),
            session=session,
        )


def _run_expiration(
    migrated_database,
    reservation_id: UUID,
    barrier: Barrier,
) -> bool:
    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
    )
    barrier.wait()
    with session_factory() as session:
        repo = SqlAlchemyPurchaseRepository(session)
        with session.begin():
            expired_id = session.execute(
                text(
                    "UPDATE sales.reservations "
                    "SET status='EXPIRED', updated_at=clock_timestamp() "
                    "WHERE id=:reservation_id AND status='HELD' RETURNING id"
                ),
                {"reservation_id": reservation_id},
            ).scalar_one_or_none()
            if expired_id is None:
                return False

            now = datetime.now(UTC)
            for item in repo.list_reservation_item_details(reservation_id):
                if item.seat_id is not None:
                    continue
                if item.quantity is None or not repo.release_general_availability(
                    item.zone_id, item.quantity, now
                ):
                    raise RuntimeError("expiration could not release inventory")
    return True


def test_concurrent_purchases_consume_reservation_once(
    migrated_database,
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _run_purchase,
                migrated_database,
                reservation,
                customer_id,
                key,
                barrier,
            )
            for key in ("concurrent-purchase-a", "concurrent-purchase-b")
        ]
        results = [future.result(timeout=10) for future in futures]

    assert sorted(result.status_code for result in results) == [201, 409]
    terminal = next(result for result in results if result.status_code == 409)
    assert terminal.body["code"] == "RESERVATION_NOT_HELD"
    assert reservation_row(migrated_database, reservation.id).status == "CONSUMED"
    assert count_rows(migrated_database, PurchaseModel) == 1
    assert count_rows(migrated_database, TicketModel) == 1
    assert count_purchase_keys(migrated_database) == 2


def test_concurrent_same_key_replays_single_purchase(migrated_database) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _run_purchase,
                migrated_database,
                reservation,
                customer_id,
                "concurrent-same-purchase",
                barrier,
            )
            for _ in range(2)
        ]
        results = [future.result(timeout=10) for future in futures]

    assert [result.status_code for result in results] == [201, 201]
    assert results[0].body == results[1].body
    assert reservation_row(migrated_database, reservation.id).status == "CONSUMED"
    assert count_rows(migrated_database, PurchaseModel) == 1
    assert count_rows(migrated_database, TicketModel) == 1
    assert count_purchase_keys(migrated_database) == 1


def test_concurrent_purchase_and_expiration_keep_inventory_consistent(
    migrated_database,
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        purchase_future = executor.submit(
            _run_purchase,
            migrated_database,
            reservation,
            customer_id,
            "purchase-vs-expiration",
            barrier,
        )
        expiration_future = executor.submit(
            _run_expiration,
            migrated_database,
            reservation.id,
            barrier,
        )
        purchase_result = purchase_future.result(timeout=10)
        expiration_won = expiration_future.result(timeout=10)

    current_status = reservation_row(migrated_database, reservation.id).status
    if expiration_won:
        assert current_status == "EXPIRED"
        assert purchase_result.status_code == 409
        assert purchase_result.body["code"] == "RESERVATION_EXPIRED"
        assert zone_available(migrated_database, event_id) == 1
        assert count_rows(migrated_database, PurchaseModel) == 0
        assert count_rows(migrated_database, TicketModel) == 0
    else:
        assert current_status == "CONSUMED"
        assert purchase_result.status_code == 201
        assert zone_available(migrated_database, event_id) == 0
        assert count_rows(migrated_database, PurchaseModel) == 1
        assert count_rows(migrated_database, TicketModel) == 1

    assert count_purchase_keys(migrated_database) == 1


def test_rollback_after_transition_when_ticket_creation_fails(
    migrated_database, monkeypatch
) -> None:
    event_id = uuid4()
    customer_id = uuid4()
    write_inventory(migrated_database, event_id, [general_zone(capacity=1)])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "G", "quantity": 1},
    )

    def fail_add_tickets(self, tickets):
        raise RuntimeError("ticket creation failed")

    monkeypatch.setattr(
        SqlAlchemyPurchaseRepository,
        "add_tickets",
        fail_add_tickets,
    )

    session_factory = sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
    )
    with session_factory() as session:
        with pytest.raises(RuntimeError, match="ticket creation failed"):
            create_purchase(
                PurchaseCreate.model_validate(purchase_payload(reservation.id)),
                AuthenticatedUser(user_id=customer_id, roles={"CUSTOMER"}),
                idempotency_key="rollback-ticket-failure",
                correlation_id="corr-rollback",
                payment_approved=True,
                repo=SqlAlchemyPurchaseRepository(session),
                session=session,
            )

    assert reservation_row(migrated_database, reservation.id).status == "HELD"
    assert zone_available(migrated_database, event_id) == 0
    assert count_rows(migrated_database, PurchaseModel) == 0
    assert count_rows(migrated_database, TicketModel) == 0
    assert count_purchase_keys(migrated_database) == 0


def test_get_purchase_for_owner_admin_and_forbidden_for_others(
    client, migrated_database
) -> None:
    event_id = uuid4()
    customer_id = auth()
    write_inventory(migrated_database, event_id, [numbered_zone("1")])
    reservation = reserve(
        migrated_database,
        event_id=event_id,
        customer_id=customer_id,
        selection={"zoneCode": "N", "seatCodes": ["1"]},
    )
    created = client.post(
        "/v1/purchases",
        json=purchase_payload(reservation.id),
        headers=headers(key="get-purchase-setup"),
    )
    assert created.status_code == 201
    purchase_id = created.json()["id"]

    owner_response = client.get(f"/v1/purchases/{purchase_id}")
    assert owner_response.status_code == 200
    assert owner_response.json() == created.json()
    assert owner_response.json()["tickets"][0]["zoneCode"] == "N"
    assert owner_response.json()["tickets"][0]["seatCode"] == "1"

    auth()
    other_response = client.get(f"/v1/purchases/{purchase_id}")
    assert other_response.status_code == 403
    assert other_response.json()["code"] == "FORBIDDEN"

    auth(roles={"ADMIN"})
    admin_response = client.get(f"/v1/purchases/{purchase_id}")
    assert admin_response.status_code == 200
    assert admin_response.json() == created.json()

    auth(roles={"EVENT_OWNER"})
    owner_role_response = client.get(f"/v1/purchases/{purchase_id}")
    assert owner_role_response.status_code == 403


def test_get_missing_purchase_returns_404(client) -> None:
    auth()

    response = client.get(f"/v1/purchases/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["code"] == "PURCHASE_NOT_FOUND"


@pytest.fixture
def signed_headers(monkeypatch):
    private, public = _rsa_pair()
    verifier = JWTVerifier(_settings(), jwks_client=StaticJWKSClient(public))
    monkeypatch.setitem(app.dependency_overrides, get_jwt_verifier, lambda: verifier)

    def issue(subject, role="CUSTOMER"):
        token = _token(private, sub=subject, roles=[role])
        return {"Authorization": f"Bearer {token}"}

    return issue


def test_history_access_and_validation(client, signed_headers):
    path = "/v1/purchases"
    assert client.get(path).status_code == 401
    assert (
        client.get(path, headers={"Authorization": "Bearer invalid"}).status_code == 401
    )
    for role in ("ADMIN", "EVENT_OWNER"):
        assert (
            client.get(path, headers=signed_headers(uuid4(), role)).status_code == 403
        )
    bearer = signed_headers(uuid4())
    for params in (
        {"limit": 0},
        {"limit": 101},
        {"cursor": ""},
        {"cursor": "!"},
        {"cursor": "x" * 1025},
        {"customerId": str(uuid4())},
    ):
        assert client.get(path, params=params, headers=bearer).status_code == 422


def test_history_pages_from_fresh_client(client, migrated_database, signed_headers):
    path = "/v1/purchases"
    a, b, event = uuid4(), uuid4(), uuid4()
    write_inventory(migrated_database, event, [general_zone(capacity=10)])
    expected = {a: [], b: []}
    for subject in (a, b, a, b, a):
        reservation = reserve(
            migrated_database,
            event_id=event,
            customer_id=subject,
            selection={"zoneCode": "G", "quantity": 1},
        )
        response = client.post(
            path,
            json=purchase_payload(reservation.id),
            headers=headers(str(uuid4())) | signed_headers(subject),
        )
        assert response.status_code == 201
        expected[subject].append(response.json())
    with migrated_database["engine"].begin() as conn:
        conn.execute(
            text("UPDATE sales.purchases SET created_at='2026-01-01T00:00:00Z'")
        )
    with TestClient(app) as fresh:
        empty = fresh.get(path, headers=signed_headers(uuid4()))
        assert empty.status_code == 200
        assert empty.json() == {"items": [], "nextCursor": None}
        for subject, other in ((a, b), (b, a)):
            params = {"limit": 1}
            for index, purchase in enumerate(
                sorted(expected[subject], key=lambda p: p["id"], reverse=True)
            ):
                response = fresh.get(
                    path, params=params, headers=signed_headers(subject)
                )
                assert response.status_code == 200
                page = response.json()
                assert page["items"] == [
                    purchase | {"createdAt": "2026-01-01T00:00:00Z"}
                ]
                cursor = page["nextCursor"]
                if index == len(expected[subject]) - 1:
                    assert cursor is None
                else:
                    assert cursor
                    params["cursor"] = cursor
                    foreign = fresh.get(
                        path, params=params, headers=signed_headers(other)
                    )
                    assert foreign.status_code == 422
                    assert foreign.json()["code"] == "VALIDATION_ERROR"
