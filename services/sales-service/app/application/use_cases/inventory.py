from collections import defaultdict
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedUser
from app.application.ports.event_catalog import EventCatalogClient
from app.core.errors import AppError
from app.domain.inventory import (
    InventoryConflictError,
    InventoryValidationError,
    ZoneDraft,
    ZoneKind,
)
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.schemas.inventory import (
    Availability,
    Inventory,
    InventoryPut,
    InventoryReadiness,
    ZoneAvailability,
    ZoneInput,
)

REASON_INVENTORY_NOT_CONFIGURED = "inventory_not_configured"
REASON_INVENTORY_HAS_NO_ZONES = "inventory_has_no_zones"
REASON_GENERAL_ZONE_HAS_SEATS = "general_zone_has_seats"
REASON_GENERAL_ZONE_AVAILABILITY_INVALID = "general_zone_availability_invalid"
REASON_NUMBERED_ZONE_AVAILABILITY_INVALID = "numbered_zone_availability_invalid"
REASON_NUMBERED_ZONE_SEAT_COUNT_MISMATCH = "numbered_zone_seat_count_mismatch"
REASON_ZONE_CAPACITY_INVALID = "zone_capacity_invalid"
REASON_ZONE_KIND_INVALID = "zone_kind_invalid"


def _is_admin(actor: AuthenticatedUser) -> bool:
    return "ADMIN" in actor.roles


def _can_manage(actor: AuthenticatedUser) -> bool:
    return bool({"ADMIN", "EVENT_OWNER"} & actor.roles)


def _to_zone_drafts(payload: InventoryPut) -> list[ZoneDraft]:
    return [
        ZoneDraft(
            code=zone.code,
            name=zone.name,
            kind=ZoneKind(zone.kind),
            capacity=zone.capacity,
            seats=tuple(zone.seats or ()),
        )
        for zone in payload.zones
    ]


def _build_inventory(event_id: UUID, repo: SqlAlchemyInventoryRepository) -> Inventory:
    seats_by_zone: dict[UUID, list[str]] = defaultdict(list)
    for seat in repo.list_seats(event_id):
        seats_by_zone[seat.zone_id].append(seat.code)

    zones = []
    for zone in repo.list_zones(event_id):
        zones.append(
            ZoneInput(
                code=zone.code,
                name=zone.name,
                kind=zone.kind,
                capacity=zone.capacity,
                seats=(
                    seats_by_zone.get(zone.id, [])
                    if zone.kind == ZoneKind.NUMBERED.value
                    else None
                ),
            )
        )
    return Inventory(event_id=event_id, ready=True, zones=zones)


def put_inventory(
    event_id: UUID,
    payload: InventoryPut,
    actor: AuthenticatedUser,
    *,
    repo: SqlAlchemyInventoryRepository,
    session: Session,
    event_catalog: EventCatalogClient,
    correlation_id: str,
    seat_batch_size: int,
) -> Inventory:
    if not _can_manage(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")

    event = event_catalog.get_event(event_id, correlation_id=correlation_id)
    if event.owner_id != actor.user_id and not _is_admin(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Access denied")
    if event.status != "DRAFT":
        raise AppError(
            status_code=409,
            code="EVENT_NOT_EDITABLE",
            message="Inventory can only be configured for draft events",
        )

    zones = _to_zone_drafts(payload)
    try:
        with session.begin():
            repo.replace_inventory(
                event_id,
                zones,
                seat_batch_size=seat_batch_size,
            )
    except InventoryConflictError as exc:
        raise AppError(
            status_code=409,
            code="INVENTORY_HAS_RESERVATIONS",
            message="Inventory cannot be replaced after reservations exist",
        ) from exc
    except InventoryValidationError as exc:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=str(exc),
        ) from exc

    return _build_inventory(event_id, repo)


def get_availability(
    event_id: UUID,
    *,
    repo: SqlAlchemyInventoryRepository,
) -> Availability:
    if repo.get_inventory(event_id) is None:
        raise AppError(
            status_code=404,
            code="INVENTORY_NOT_FOUND",
            message="Inventory not found",
        )

    seats_by_zone: dict[UUID, list[str]] = defaultdict(list)
    for seat in repo.list_available_seats(event_id):
        seats_by_zone[seat.zone_id].append(seat.code)

    zones = []
    for zone in repo.list_zones(event_id):
        if zone.kind == ZoneKind.GENERAL.value:
            zones.append(
                ZoneAvailability(
                    code=zone.code,
                    kind=zone.kind,
                    capacity=zone.capacity,
                    available=zone.available or 0,
                )
            )
            continue

        available_seats = seats_by_zone.get(zone.id, [])
        zones.append(
            ZoneAvailability(
                code=zone.code,
                kind=zone.kind,
                capacity=zone.capacity,
                available=len(available_seats),
                available_seats=available_seats,
            )
        )

    return Availability(event_id=event_id, zones=zones)


def get_inventory_readiness(
    event_id: UUID,
    *,
    repo: SqlAlchemyInventoryRepository,
) -> InventoryReadiness:
    try:
        if repo.get_inventory(event_id) is None:
            return InventoryReadiness(
                event_id=event_id,
                ready=False,
                reasons=[REASON_INVENTORY_NOT_CONFIGURED],
            )
        zone_rows = repo.list_zones_with_seat_counts(event_id)
    except SQLAlchemyError as exc:
        raise AppError(
            status_code=503,
            code="SERVICE_UNAVAILABLE",
            message="Inventory readiness unavailable",
        ) from exc

    if not zone_rows:
        return InventoryReadiness(
            event_id=event_id,
            ready=False,
            reasons=[REASON_INVENTORY_HAS_NO_ZONES],
        )

    reasons: set[str] = set()
    for zone, seat_count in zone_rows:
        if zone.capacity < 1:
            reasons.add(REASON_ZONE_CAPACITY_INVALID)

        if zone.kind == ZoneKind.GENERAL.value:
            if (
                zone.available is None
                or zone.available < 0
                or zone.available > zone.capacity
            ):
                reasons.add(REASON_GENERAL_ZONE_AVAILABILITY_INVALID)
            if seat_count != 0:
                reasons.add(REASON_GENERAL_ZONE_HAS_SEATS)
        elif zone.kind == ZoneKind.NUMBERED.value:
            if zone.available is not None:
                reasons.add(REASON_NUMBERED_ZONE_AVAILABILITY_INVALID)
            if seat_count != zone.capacity:
                reasons.add(REASON_NUMBERED_ZONE_SEAT_COUNT_MISMATCH)
        else:
            reasons.add(REASON_ZONE_KIND_INVALID)

    ordered_reasons = sorted(reasons)
    return InventoryReadiness(
        event_id=event_id,
        ready=not ordered_reasons,
        reasons=ordered_reasons,
    )
