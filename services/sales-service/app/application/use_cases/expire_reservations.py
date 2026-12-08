from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.repositories.purchase_repository import (
    ReservationItemDetail,
    SqlAlchemyPurchaseRepository,
)


class ReservationExpirationError(RuntimeError):
    pass


def _release_general_inventory(
    items: list[ReservationItemDetail],
    *,
    repo: SqlAlchemyPurchaseRepository,
    now: datetime,
) -> None:
    general_items = sorted(
        (item for item in items if item.seat_id is None),
        key=lambda item: str(item.zone_id),
    )
    for item in general_items:
        if item.quantity is None or item.quantity < 1:
            raise ReservationExpirationError(
                "general reservation item has invalid quantity"
            )
        if not repo.release_general_availability(item.zone_id, item.quantity, now):
            raise ReservationExpirationError("general inventory could not be released")


def _release_numbered_inventory(
    items: list[ReservationItemDetail],
    *,
    reservation_id: UUID,
    repo: SqlAlchemyPurchaseRepository,
    now: datetime,
) -> None:
    numbered_items = sum(1 for item in items if item.seat_id is not None)
    released_seats = repo.release_held_seats(reservation_id, now)
    if released_seats != numbered_items:
        raise ReservationExpirationError(
            "reservation seats do not match held inventory"
        )


def _expire_in_transaction(
    reservations: list[ReservationModel],
    *,
    repo: SqlAlchemyPurchaseRepository,
    now: datetime,
) -> int:
    expired = 0
    for reservation in reservations:
        if not repo.mark_reservation_expired(reservation.id):
            continue

        items = repo.list_reservation_item_details(reservation.id)
        _release_general_inventory(items, repo=repo, now=now)
        _release_numbered_inventory(
            items,
            reservation_id=reservation.id,
            repo=repo,
            now=now,
        )
        expired += 1
    return expired


def expire_reservations_once(
    *,
    repo: SqlAlchemyPurchaseRepository,
    session: Session,
    batch_size: int,
    now: datetime | None = None,
) -> int:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")

    timestamp = now or datetime.now(UTC)
    with session.begin():
        reservations = repo.lock_expired_reservations(batch_size)
        return _expire_in_transaction(
            reservations,
            repo=repo,
            now=timestamp,
        )
