from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedUser
from app.core.errors import AppError
from app.core.idempotency import (
    IdempotentResponse,
    canonical_request_hash,
    rehydrate_idempotent_response,
    terminal_error_body,
)
from app.core.purchase_cursor import decode_cursor, encode_cursor
from app.domain.idempotency import (
    IdempotencyOperation,
    IdempotencyRecord,
    IdempotencyResult,
)
from app.domain.purchase import PurchaseStateError, PurchaseStatus
from app.domain.reservation import ReservationStatus
from app.infrastructure.db.models.purchase import PurchaseModel
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.models.ticket import TicketModel
from app.infrastructure.db.repositories.purchase_repository import (
    ReservationItemDetail,
    SqlAlchemyPurchaseRepository,
)
from app.schemas.purchase import Purchase, PurchaseCreate, PurchasePage, Ticket

PURCHASE_OPERATION = IdempotencyOperation.PURCHASE_CREATE


def list_my_purchases(
    actor: AuthenticatedUser,
    *,
    repo: SqlAlchemyPurchaseRepository,
    cursor: str | None = None,
    limit: int = 20,
) -> PurchasePage:
    if "CUSTOMER" not in actor.roles:
        raise AppError(status_code=403, code="FORBIDDEN", message="CUSTOMER required")
    after = decode_cursor(cursor, actor.user_id) if cursor else None
    if after:
        anchor = repo.get_purchase(after[1])
        if (
            anchor is None
            or anchor.customer_id != actor.user_id
            or anchor.created_at != after[0]
        ):
            raise AppError(
                status_code=422, code="INVALID_CURSOR", message="Invalid cursor"
            )
    rows = repo.list_owned(actor.user_id, limit + 1, after)
    selected = rows[:limit]
    tickets = repo.page_tickets([row.id for row in selected])
    return PurchasePage(
        items=[
            Purchase(
                id=row.id,
                reservation_id=row.reservation_id,
                customer_id=row.customer_id,
                status=PurchaseStatus(row.status),
                created_at=row.created_at,
                tickets=[
                    Ticket(
                        id=t.id,
                        event_id=t.event_id,
                        zone_code=code,
                        seat_code=t.seat_code,
                    )
                    for t, code in tickets[row.id]
                ],
            )
            for row in selected
        ],
        next_cursor=(
            encode_cursor(actor.user_id, selected[-1].created_at, selected[-1].id)
            if len(rows) > limit
            else None
        ),
    )


def _can_purchase(actor: AuthenticatedUser) -> bool:
    return bool({"CUSTOMER", "ADMIN"} & actor.roles)


def _can_view_purchase(actor: AuthenticatedUser, customer_id: UUID) -> bool:
    if "ADMIN" in actor.roles:
        return True
    return "CUSTOMER" in actor.roles and actor.user_id == customer_id


def _replay_existing(
    record: IdempotencyRecord,
    request_hash: str,
    correlation_id: str,
) -> IdempotentResponse:
    if record.request_hash != request_hash:
        raise AppError(
            status_code=409,
            code="IDEMPOTENCY_KEY_REUSED",
            message="Idempotency key was reused with a different request",
        )
    return rehydrate_idempotent_response(record, correlation_id=correlation_id)


def _find_existing(
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
    *,
    customer_id: UUID,
    idempotency_key: str,
    request_hash: str,
    correlation_id: str,
) -> IdempotentResponse | None:
    record = repo.get_idempotency_record(
        PURCHASE_OPERATION, customer_id, idempotency_key
    )
    session.rollback()
    if record is None:
        return None
    return _replay_existing(record, request_hash, correlation_id)


def _terminal_reason(
    reservation: ReservationModel,
    expired: bool,
) -> IdempotencyResult:
    if reservation.status == ReservationStatus.EXPIRED.value or (
        reservation.status == ReservationStatus.HELD.value and expired
    ):
        return IdempotencyResult.RESERVATION_EXPIRED
    if reservation.status in (
        ReservationStatus.CONSUMED.value,
        ReservationStatus.CANCELLED.value,
    ):
        return IdempotencyResult.RESERVATION_NOT_HELD
    if reservation.status == ReservationStatus.HELD.value:
        return IdempotencyResult.RESERVATION_NOT_HELD
    raise PurchaseStateError(f"unexpected reservation status: {reservation.status}")


def _persist_terminal(
    result: IdempotencyResult,
    *,
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
    customer_id: UUID,
    idempotency_key: str,
    request_hash: str,
    correlation_id: str,
    now: datetime,
) -> IdempotentResponse:
    messages = {
        IdempotencyResult.PAYMENT_DECLINED: "Payment was declined",
        IdempotencyResult.RESERVATION_EXPIRED: "Reservation has expired",
        IdempotencyResult.RESERVATION_NOT_HELD: "Reservation is not held",
    }
    body = terminal_error_body(
        code=result.value,
        message=messages[result],
        correlation_id=correlation_id,
    )
    repo.add_idempotency_record(
        IdempotencyRecord(
            id=uuid4(),
            operation=PURCHASE_OPERATION,
            customer_id=customer_id,
            key=idempotency_key,
            request_hash=request_hash,
            result=result,
            response_status=409,
            response_body=body,
            created_at=now,
        )
    )
    session.flush()
    return IdempotentResponse(status_code=409, body=body)


def _tickets_for_items(
    items: list[ReservationItemDetail],
    *,
    purchase_id: UUID,
    event_id: UUID,
    now: datetime,
) -> tuple[list[TicketModel], list[Ticket]]:
    models: list[TicketModel] = []
    schemas: list[Ticket] = []

    for item in items:
        if item.seat_id is None:
            if item.quantity is None or item.quantity < 1:
                raise PurchaseStateError(
                    "general reservation item has invalid quantity"
                )
            for _ in range(item.quantity):
                ticket_id = uuid4()
                models.append(
                    TicketModel(
                        id=ticket_id,
                        purchase_id=purchase_id,
                        event_id=event_id,
                        zone_id=item.zone_id,
                        seat_id=None,
                        seat_code=None,
                        created_at=now,
                    )
                )
                schemas.append(
                    Ticket(
                        id=ticket_id,
                        event_id=event_id,
                        zone_code=item.zone_code,
                        seat_code=None,
                    )
                )
            continue

        if item.seat_code is None:
            raise PurchaseStateError("numbered reservation item has no seat code")
        ticket_id = uuid4()
        models.append(
            TicketModel(
                id=ticket_id,
                purchase_id=purchase_id,
                event_id=event_id,
                zone_id=item.zone_id,
                seat_id=item.seat_id,
                seat_code=item.seat_code,
                created_at=now,
            )
        )
        schemas.append(
            Ticket(
                id=ticket_id,
                event_id=event_id,
                zone_code=item.zone_code,
                seat_code=item.seat_code,
            )
        )

    return models, schemas


def _confirm_purchase(
    reservation: ReservationModel,
    *,
    items: list[ReservationItemDetail],
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
    customer_id: UUID,
    idempotency_key: str,
    request_hash: str,
    now: datetime,
) -> IdempotentResponse:
    numbered_items = sum(1 for item in items if item.seat_id is not None)
    sold_seats = repo.mark_held_seats_sold(reservation.id, now)
    if sold_seats != numbered_items:
        raise PurchaseStateError("reservation seats do not match held inventory")

    purchase_id = uuid4()
    repo.add_purchase(
        PurchaseModel(
            id=purchase_id,
            reservation_id=reservation.id,
            event_id=reservation.event_id,
            customer_id=customer_id,
            status=PurchaseStatus.CONFIRMED.value,
            created_at=now,
        )
    )
    session.flush()

    ticket_models, ticket_schemas = _tickets_for_items(
        items,
        purchase_id=purchase_id,
        event_id=reservation.event_id,
        now=now,
    )
    repo.add_tickets(ticket_models)
    session.flush()

    response = Purchase(
        id=purchase_id,
        reservation_id=reservation.id,
        customer_id=customer_id,
        status=PurchaseStatus.CONFIRMED,
        created_at=now,
        tickets=ticket_schemas,
    )
    body = response.model_dump(mode="json", by_alias=True, exclude_none=True)
    repo.add_idempotency_record(
        IdempotencyRecord(
            id=uuid4(),
            operation=PURCHASE_OPERATION,
            customer_id=customer_id,
            key=idempotency_key,
            request_hash=request_hash,
            result=IdempotencyResult.PURCHASE_CONFIRMED,
            response_status=201,
            response_body=body,
            created_at=now,
        )
    )
    session.flush()
    return IdempotentResponse(status_code=201, body=body)


def _decline_purchase(
    reservation: ReservationModel,
    *,
    items: list[ReservationItemDetail],
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
    customer_id: UUID,
    idempotency_key: str,
    request_hash: str,
    correlation_id: str,
    now: datetime,
) -> IdempotentResponse:
    numbered_items = sum(1 for item in items if item.seat_id is not None)

    for item in items:
        if item.seat_id is not None:
            continue
        if item.quantity is None or item.quantity < 1:
            raise PurchaseStateError("general reservation item has invalid quantity")
        if not repo.release_general_availability(item.zone_id, item.quantity, now):
            raise PurchaseStateError("general inventory could not be released")

    released_seats = repo.release_held_seats(reservation.id, now)
    if released_seats != numbered_items:
        raise PurchaseStateError("reservation seats do not match held inventory")

    return _persist_terminal(
        IdempotencyResult.PAYMENT_DECLINED,
        repo=repo,
        session=session,
        customer_id=customer_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        correlation_id=correlation_id,
        now=now,
    )


def _purchase_in_transaction(
    payload: PurchaseCreate,
    actor: AuthenticatedUser,
    *,
    idempotency_key: str,
    request_hash: str,
    correlation_id: str,
    payment_approved: bool,
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
    now: datetime,
) -> IdempotentResponse:
    state = repo.get_reservation_state(payload.reservation_id)
    if state is None:
        raise AppError(
            status_code=404,
            code="RESERVATION_NOT_FOUND",
            message="Reservation not found",
        )

    reservation, expired = state
    if reservation.customer_id != actor.user_id:
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")

    if reservation.status != ReservationStatus.HELD.value or expired:
        return _persist_terminal(
            _terminal_reason(reservation, expired),
            repo=repo,
            session=session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            correlation_id=correlation_id,
            now=now,
        )

    items = repo.list_reservation_item_details(reservation.id)
    target_status = (
        ReservationStatus.CONSUMED if payment_approved else ReservationStatus.CANCELLED
    )
    if not repo.transition_held_reservation(
        reservation.id, actor.user_id, target_status.value
    ):
        refreshed = repo.get_reservation_state(reservation.id)
        if refreshed is None:
            raise AppError(
                status_code=404,
                code="RESERVATION_NOT_FOUND",
                message="Reservation not found",
            )
        current, current_expired = refreshed
        return _persist_terminal(
            _terminal_reason(current, current_expired),
            repo=repo,
            session=session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            correlation_id=correlation_id,
            now=now,
        )

    if payment_approved:
        return _confirm_purchase(
            reservation,
            items=items,
            repo=repo,
            session=session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )

    return _decline_purchase(
        reservation,
        items=items,
        repo=repo,
        session=session,
        customer_id=actor.user_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        correlation_id=correlation_id,
        now=now,
    )


def create_purchase(
    payload: PurchaseCreate,
    actor: AuthenticatedUser,
    *,
    idempotency_key: str,
    correlation_id: str,
    payment_approved: bool,
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
) -> IdempotentResponse:
    if not _can_purchase(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")

    request_hash = canonical_request_hash(payload)
    existing = _find_existing(
        repo,
        session,
        customer_id=actor.user_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        correlation_id=correlation_id,
    )
    if existing is not None:
        return existing

    now = datetime.now(UTC)
    try:
        with session.begin():
            return _purchase_in_transaction(
                payload,
                actor,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                correlation_id=correlation_id,
                payment_approved=payment_approved,
                repo=repo,
                session=session,
                now=now,
            )
    except IntegrityError:
        existing = _find_existing(
            repo,
            session,
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            correlation_id=correlation_id,
        )
        if existing is not None:
            return existing
        raise


def get_purchase(
    purchase_id: UUID,
    actor: AuthenticatedUser,
    *,
    repo: SqlAlchemyPurchaseRepository,
) -> Purchase:
    purchase = repo.get_purchase(purchase_id)
    if purchase is None:
        raise AppError(
            status_code=404,
            code="PURCHASE_NOT_FOUND",
            message="Purchase not found",
        )
    if not _can_view_purchase(actor, purchase.customer_id):
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")

    tickets = [
        Ticket(
            id=ticket.id,
            event_id=ticket.event_id,
            zone_code=zone_code,
            seat_code=ticket.seat_code,
        )
        for ticket, zone_code in repo.get_tickets_with_zone_codes(purchase.id)
    ]
    return Purchase(
        id=purchase.id,
        reservation_id=purchase.reservation_id,
        customer_id=purchase.customer_id,
        status=PurchaseStatus(purchase.status),
        created_at=purchase.created_at,
        tickets=tickets,
    )
