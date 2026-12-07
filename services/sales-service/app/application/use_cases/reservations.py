from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedUser
from app.application.ports.event_catalog import EventCatalogClient
from app.core.errors import AppError
from app.core.idempotency import canonical_request_hash
from app.domain.idempotency import (
    IdempotencyOperation,
    IdempotencyRecord,
    IdempotencyResult,
)
from app.domain.inventory import SeatStatus, ZoneKind
from app.domain.reservation import (
    InsufficientCapacityError,
    InvalidSelectionError,
    ReservationDraft,
    ReservationSelectionDraft,
    ReservationStatus,
    SeatUnavailableError,
)
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.reservation_item import ReservationItemModel
from app.infrastructure.db.models.zone import ZoneModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.infrastructure.db.repositories.reservation_repository import (
    SqlAlchemyReservationRepository,
)
from app.schemas.reservation import Reservation, ReservationCreate

RESERVATION_OPERATION = IdempotencyOperation.RESERVATION_CREATE


def _can_reserve(actor: AuthenticatedUser) -> bool:
    return bool({"CUSTOMER", "ADMIN"} & actor.roles)


def _to_draft(payload: ReservationCreate, customer_id: UUID) -> ReservationDraft:
    return ReservationDraft(
        event_id=payload.event_id,
        customer_id=customer_id,
        selections=tuple(
            ReservationSelectionDraft(
                zone_code=selection.zone_code,
                quantity=selection.quantity,
                seat_codes=tuple(selection.seat_codes or ()),
            )
            for selection in payload.selections
        ),
    )


def _replay_existing(
    record: IdempotencyRecord,
    request_hash: str,
) -> Reservation:
    if record.request_hash != request_hash:
        raise AppError(
            status_code=409,
            code="IDEMPOTENCY_KEY_REUSED",
            message="Idempotency key was reused with a different request",
        )
    return Reservation.model_validate(record.response_body)


def _find_existing(
    repo: SqlAlchemyReservationRepository,
    session: Session,
    *,
    customer_id: UUID,
    idempotency_key: str,
    request_hash: str,
) -> Reservation | None:
    record = repo.get_idempotency_record(
        RESERVATION_OPERATION, customer_id, idempotency_key
    )
    session.rollback()
    if record is None:
        return None
    return _replay_existing(record, request_hash)


def _build_response(
    reservation_id: UUID,
    payload: ReservationCreate,
    customer_id: UUID,
    expires_at: datetime,
) -> Reservation:
    return Reservation(
        id=reservation_id,
        event_id=payload.event_id,
        customer_id=customer_id,
        status=ReservationStatus.HELD,
        expires_at=expires_at,
        selections=payload.selections,
    )


def _create_in_transaction(
    draft: ReservationDraft,
    payload: ReservationCreate,
    *,
    now: datetime,
    expires_at: datetime,
    repo: SqlAlchemyReservationRepository,
    inventory_repo: SqlAlchemyInventoryRepository,
    session: Session,
    idempotency_key: str,
    request_hash: str,
) -> Reservation:
    inventory = inventory_repo.lock_inventory_for_reservation(draft.event_id)
    if inventory is None:
        raise InvalidSelectionError("event inventory is not configured")

    zones = repo.find_zones(
        draft.event_id, (selection.zone_code for selection in draft.selections)
    )
    general_selections: list[tuple[ZoneModel, int]] = []
    numbered_selections: list[tuple[ZoneModel, tuple[str, ...]]] = []

    for selection in draft.selections:
        zone = zones.get(selection.zone_code)
        if zone is None:
            raise InvalidSelectionError(f"unknown zone: {selection.zone_code}")

        if zone.kind == ZoneKind.GENERAL.value:
            if selection.quantity is None or selection.seat_codes:
                raise InvalidSelectionError(
                    f"zone {selection.zone_code} requires quantity"
                )
            general_selections.append((zone, selection.quantity))
        elif zone.kind == ZoneKind.NUMBERED.value:
            if selection.quantity is not None or not selection.seat_codes:
                raise InvalidSelectionError(
                    f"zone {selection.zone_code} requires seatCodes"
                )
            numbered_selections.append((zone, selection.seat_codes))
        else:
            raise InvalidSelectionError(f"invalid zone kind: {zone.kind}")

    for zone, quantity in sorted(general_selections, key=lambda item: str(item[0].id)):
        if not repo.decrement_general_availability(zone.id, quantity, now):
            raise InsufficientCapacityError(
                f"insufficient capacity for zone {zone.code}"
            )

    requested_seats = [
        (zone.code, seat_code)
        for zone, seat_codes in numbered_selections
        for seat_code in seat_codes
    ]
    locked_rows = repo.lock_numbered_seats(draft.event_id, requested_seats)
    rows_by_key = {(zone.code, seat.code): (zone, seat) for zone, seat in locked_rows}

    if any(seat_key not in rows_by_key for seat_key in requested_seats):
        raise InvalidSelectionError("one or more seats do not exist")

    if any(
        rows_by_key[seat_key][1].status != SeatStatus.AVAILABLE.value
        for seat_key in requested_seats
    ):
        raise SeatUnavailableError("one or more seats are unavailable")

    reservation_id = uuid4()
    repo.add_reservation(
        ReservationModel(
            id=reservation_id,
            event_id=draft.event_id,
            customer_id=draft.customer_id,
            status=ReservationStatus.HELD.value,
            expires_at=expires_at,
            created_at=now,
            updated_at=now,
        )
    )
    session.flush()

    seats_to_hold = [rows_by_key[seat_key][1] for seat_key in requested_seats]
    repo.hold_seats(seats_to_hold, reservation_id, now)

    items: list[ReservationItemModel] = []
    for zone, quantity in general_selections:
        items.append(
            ReservationItemModel(
                id=uuid4(),
                reservation_id=reservation_id,
                event_id=draft.event_id,
                zone_id=zone.id,
                seat_id=None,
                quantity=quantity,
                created_at=now,
            )
        )
    for zone, seat in (rows_by_key[seat_key] for seat_key in requested_seats):
        items.append(
            ReservationItemModel(
                id=uuid4(),
                reservation_id=reservation_id,
                event_id=draft.event_id,
                zone_id=zone.id,
                seat_id=seat.id,
                quantity=None,
                created_at=now,
            )
        )
    repo.add_reservation_items(items)

    response = _build_response(reservation_id, payload, draft.customer_id, expires_at)
    repo.add_idempotency_record(
        IdempotencyRecord(
            id=uuid4(),
            operation=RESERVATION_OPERATION,
            customer_id=draft.customer_id,
            key=idempotency_key,
            request_hash=request_hash,
            result=IdempotencyResult.RESERVATION_CREATED,
            response_status=201,
            response_body=response.model_dump(
                mode="json", by_alias=True, exclude_none=True
            ),
            created_at=now,
        )
    )
    session.flush()
    return response


def create_reservation(
    payload: ReservationCreate,
    actor: AuthenticatedUser,
    *,
    idempotency_key: str,
    correlation_id: str,
    repo: SqlAlchemyReservationRepository,
    inventory_repo: SqlAlchemyInventoryRepository,
    session: Session,
    event_catalog: EventCatalogClient,
    reservation_ttl_seconds: int,
) -> Reservation:
    if not _can_reserve(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")

    request_hash = canonical_request_hash(payload)
    existing = _find_existing(
        repo,
        session,
        customer_id=actor.user_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
    )
    if existing is not None:
        return existing

    event = event_catalog.get_event(payload.event_id, correlation_id=correlation_id)
    if event.status != "PUBLISHED":
        raise AppError(
            status_code=409,
            code="EVENT_NOT_PUBLISHED",
            message="Event is not published",
        )

    draft = _to_draft(payload, actor.user_id)
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=reservation_ttl_seconds)

    try:
        with session.begin():
            return _create_in_transaction(
                draft,
                payload,
                now=now,
                expires_at=expires_at,
                repo=repo,
                inventory_repo=inventory_repo,
                session=session,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
    except InsufficientCapacityError as exc:
        existing = _find_existing(
            repo,
            session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return existing
        raise AppError(
            status_code=409,
            code="INSUFFICIENT_CAPACITY",
            message="Insufficient inventory capacity",
        ) from exc
    except SeatUnavailableError as exc:
        existing = _find_existing(
            repo,
            session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return existing
        raise AppError(
            status_code=409,
            code="SEAT_UNAVAILABLE",
            message="One or more seats are unavailable",
        ) from exc
    except InvalidSelectionError as exc:
        existing = _find_existing(
            repo,
            session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return existing
        raise AppError(
            status_code=422,
            code="INVALID_SELECTION",
            message="Selection does not match the event inventory",
        ) from exc
    except IntegrityError as exc:
        existing = _find_existing(
            repo,
            session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return existing
        raise exc
