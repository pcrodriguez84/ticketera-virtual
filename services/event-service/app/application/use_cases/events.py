from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.api.deps import AuthenticatedUser
from app.application.ports.catalog_cache import CatalogCache, CatalogCacheError
from app.application.ports.event_repository import EventRecord, EventRepository
from app.application.ports.sales_readiness import SalesReadinessClient
from app.core.catalog_metrics import CatalogMetrics
from app.core.errors import AppError
from app.domain.event import EventStatus, validate_event_window
from app.domain.outbox import OutboxMessageRecord, OutboxStatus
from app.infrastructure.messaging.outbox_payload import (
    EVENT_PUBLISHED_EVENT_TYPE,
    build_event_published_payload,
)
from app.schemas.event import Event, EventCreate, EventList, EventPatch, Venue


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _is_admin(user: AuthenticatedUser) -> bool:
    return "ADMIN" in user.roles


def _can_manage(user: AuthenticatedUser) -> bool:
    return bool({"ADMIN", "EVENT_OWNER"} & user.roles)


def _to_schema(record: EventRecord) -> Event:
    return Event(
        id=record.id,
        ownerId=record.owner_id,
        title=record.title,
        description=record.description,
        startsAt=record.starts_at,
        endsAt=record.ends_at,
        venue=Venue.model_validate(record.venue),
        status=record.status,
        version=record.version,
        createdAt=record.created_at,
        updatedAt=record.updated_at,
        publishedAt=record.published_at,
    )


def _to_internal_schema(record: EventRecord):
    from app.schemas.event import InternalEvent

    return InternalEvent(
        id=record.id,
        ownerId=record.owner_id,
        status=record.status,
        version=record.version,
        startsAt=record.starts_at,
        endsAt=record.ends_at,
    )


def create_event(
    payload: EventCreate, actor: AuthenticatedUser, repo: EventRepository
) -> Event:
    if not _can_manage(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")

    try:
        validate_event_window(payload.starts_at, payload.ends_at)
    except ValueError as exc:
        raise AppError(
            status_code=422, code="VALIDATION_ERROR", message=str(exc)
        ) from exc
    now = _now_utc()
    record = EventRecord(
        id=uuid4(),
        owner_id=actor.user_id,
        title=payload.title,
        description=payload.description,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        venue=payload.venue.model_dump(exclude_none=True),
        status=EventStatus.DRAFT,
        version=1,
        created_at=now,
        updated_at=now,
        published_at=None,
    )
    return _to_schema(repo.create(record))


def list_events(
    *,
    page: int,
    page_size: int,
    mine: bool,
    actor: AuthenticatedUser | None,
    repo: EventRepository,
    cache: CatalogCache | None = None,
    metrics: CatalogMetrics | None = None,
) -> EventList:
    metrics = metrics or CatalogMetrics()
    generation = None
    if cache is not None and not mine and actor is None:
        try:
            generation = cache.current_generation()
            cached = cache.get(generation, page, page_size)
            if cached is not None:
                metrics.hits += 1
                return cached
            metrics.misses += 1
        except CatalogCacheError:
            # Avoid another Redis call in this request after a failed lookup.
            generation = None
            metrics.errors += 1
    else:
        metrics.bypass += 1

    if mine:
        if actor is None:
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Authentication required"
            )
        metrics.origin_reads += 1
        records, total = repo.list_by_owner(actor.user_id, page, page_size)
    else:
        metrics.origin_reads += 1
        records, total = repo.list_published(page, page_size)

    listing = EventList(
        items=[_to_schema(r) for r in records],
        page=page,
        pageSize=page_size,
        total=total,
    )
    if cache is not None and generation is not None:
        try:
            cache.put(generation, listing)
        except CatalogCacheError:
            metrics.errors += 1  # The authoritative read already succeeded.
    return listing


def get_event(
    event_id: UUID, actor: AuthenticatedUser | None, repo: EventRepository
) -> Event:
    record = repo.get_by_id(event_id)
    if record is None:
        raise AppError(
            status_code=404, code="EVENT_NOT_FOUND", message="Event not found"
        )

    if record.status == EventStatus.PUBLISHED:
        return _to_schema(record)

    if actor is None:
        raise AppError(status_code=403, code="FORBIDDEN", message="Access denied")
    if record.owner_id != actor.user_id and not _is_admin(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Access denied")
    return _to_schema(record)


def update_event(
    event_id: UUID,
    payload: EventPatch,
    actor: AuthenticatedUser,
    repo: EventRepository,
) -> Event:
    record = repo.get_by_id(event_id)
    if record is None:
        raise AppError(
            status_code=404, code="EVENT_NOT_FOUND", message="Event not found"
        )
    if record.owner_id != actor.user_id and not _is_admin(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Access denied")
    if record.status != EventStatus.DRAFT:
        raise AppError(
            status_code=409,
            code="EVENT_NOT_EDITABLE",
            message="Published events cannot be edited",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates:
        record.title = updates["title"]
    if "description" in updates:
        record.description = updates["description"]
    if "starts_at" in updates:
        record.starts_at = updates["starts_at"]
    if "ends_at" in updates:
        record.ends_at = updates["ends_at"]
    if "venue" in updates and updates["venue"] is not None:
        record.venue = updates["venue"].model_dump(exclude_none=True)

    try:
        validate_event_window(record.starts_at, record.ends_at)
    except ValueError as exc:
        raise AppError(
            status_code=422, code="VALIDATION_ERROR", message=str(exc)
        ) from exc
    record.version += 1
    record.updated_at = _now_utc()
    return _to_schema(repo.update(record))


def get_internal_event(event_id: UUID, repo: EventRepository):
    record = repo.get_by_id(event_id)
    if record is None:
        raise AppError(
            status_code=404, code="EVENT_NOT_FOUND", message="Event not found"
        )
    return _to_internal_schema(record)


def publish_event(
    event_id: UUID,
    actor: AuthenticatedUser,
    repo: EventRepository,
    sales_readiness: SalesReadinessClient,
    *,
    correlation_id: str,
    cache: CatalogCache | None = None,
    metrics: CatalogMetrics | None = None,
) -> Event:
    record = repo.get_by_id(event_id)
    if record is None:
        raise AppError(
            status_code=404, code="EVENT_NOT_FOUND", message="Event not found"
        )

    # Authorization before revealing publish state/idempotent result.
    if not _can_manage(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Insufficient role")
    if record.owner_id != actor.user_id and not _is_admin(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Access denied")

    if record.status == EventStatus.PUBLISHED:
        return _to_schema(record)

    if record.status != EventStatus.DRAFT:
        raise AppError(
            status_code=409,
            code="EVENT_NOT_EDITABLE",
            message="Event cannot be published in its current state",
        )

    expected_version = record.version
    readiness = sales_readiness.get_inventory_readiness(
        event_id, correlation_id=correlation_id
    )
    if not readiness.ready:
        raise AppError(
            status_code=409,
            code="EVENT_NOT_READY",
            message="Event inventory is not ready for publication",
        )

    now = _now_utc()
    new_version = expected_version + 1
    try:
        payload = build_event_published_payload(
            message_id=uuid4(),
            event=record,
            occurred_at=now,
            aggregate_version=new_version,
        )
    except ValueError as exc:
        raise AppError(
            status_code=500,
            code="OUTBOX_PAYLOAD_INVALID",
            message="Could not build event publication message",
        ) from exc

    outbox_message = OutboxMessageRecord(
        id=UUID(payload["messageId"]),
        aggregate_type="event",
        aggregate_id=record.id,
        event_type=EVENT_PUBLISHED_EVENT_TYPE,
        aggregate_version=new_version,
        payload=payload,
        status=OutboxStatus.PENDING,
        attempts=0,
        available_at=now,
        locked_at=None,
        locked_by=None,
        last_error=None,
        correlation_id=correlation_id,
        created_at=now,
        published_at=None,
    )
    published = repo.publish_draft_with_outbox(
        event_id,
        expected_version=expected_version,
        published_at=now,
        updated_at=now,
        outbox_message=outbox_message,
    )
    if published is not None:
        if cache is not None:
            metrics = metrics or CatalogMetrics()
            try:
                cache.invalidate()
                metrics.invalidations += 1
            except CatalogCacheError:
                metrics.errors += 1  # PostgreSQL already committed.
        return _to_schema(published)

    current = repo.get_by_id(event_id)
    if current is None:
        raise AppError(
            status_code=404, code="EVENT_NOT_FOUND", message="Event not found"
        )
    if current.owner_id != actor.user_id and not _is_admin(actor):
        raise AppError(status_code=403, code="FORBIDDEN", message="Access denied")
    if current.status == EventStatus.PUBLISHED:
        return _to_schema(current)
    if current.status == EventStatus.DRAFT and current.version != expected_version:
        raise AppError(
            status_code=409,
            code="EVENT_CONFLICT",
            message="Event was modified during publication; retry required",
        )
    raise AppError(
        status_code=409,
        code="EVENT_NOT_EDITABLE",
        message="Event cannot be published in its current state",
    )
