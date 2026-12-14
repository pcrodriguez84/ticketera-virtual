from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.ports.event_repository import EventRecord, EventRepository
from app.domain.event import EventStatus
from app.domain.outbox import OutboxMessageRecord
from app.infrastructure.db.models.event import EventModel
from app.infrastructure.db.models.outbox_message import OutboxMessageModel


class SqlAlchemyEventRepository(EventRepository):
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, event: EventRecord) -> EventRecord:
        model = EventModel(**self._to_model_dict(event))
        self.session.add(model)
        self.session.commit()
        self.session.refresh(model)
        return self._to_record(model)

    def get_by_id(self, event_id: UUID) -> EventRecord | None:
        model = self.session.get(EventModel, event_id)
        return self._to_record(model) if model else None

    def list_published(
        self, page: int, page_size: int
    ) -> tuple[list[EventRecord], int]:
        self._validate_pagination(page, page_size)
        filters = (EventModel.status == EventStatus.PUBLISHED.value,)
        total = self._count(filters)
        stmt = (
            select(EventModel)
            .where(*filters)
            .order_by(EventModel.starts_at.asc(), EventModel.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        models = self.session.scalars(stmt).all()
        return [self._to_record(model) for model in models], total

    def list_by_owner(
        self, owner_id: UUID, page: int, page_size: int
    ) -> tuple[list[EventRecord], int]:
        self._validate_pagination(page, page_size)
        filters = (EventModel.owner_id == owner_id,)
        total = self._count(filters)
        stmt = (
            select(EventModel)
            .where(*filters)
            .order_by(EventModel.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        models = self.session.scalars(stmt).all()
        return [self._to_record(model) for model in models], total

    def update(self, event: EventRecord) -> EventRecord:
        model = self.session.get(EventModel, event.id)
        if model is None:
            raise LookupError(f"Event {event.id} not found")
        for key, value in self._to_model_dict(event).items():
            setattr(model, key, value)
        self.session.commit()
        self.session.refresh(model)
        return self._to_record(model)

    def publish_draft_with_outbox(
        self,
        event_id: UUID,
        *,
        expected_version: int,
        published_at,
        updated_at,
        outbox_message: OutboxMessageRecord,
    ) -> EventRecord | None:
        try:
            stmt = (
                select(EventModel)
                .where(
                    EventModel.id == event_id,
                    EventModel.status == EventStatus.DRAFT.value,
                    EventModel.version == expected_version,
                )
                .with_for_update()
            )
            model = self.session.scalars(stmt).first()
            if model is None:
                self.session.rollback()
                return None

            model.status = EventStatus.PUBLISHED.value
            model.published_at = published_at
            model.updated_at = updated_at
            model.version = model.version + 1

            self.session.add(
                OutboxMessageModel(**self._to_outbox_model_dict(outbox_message))
            )
            # All fields are assigned here. Avoid a fallible refresh between the
            # successful commit and notification of the catalog invalidator.
            published = self._to_record(model)
            self.session.commit()
            return published
        except Exception:
            self.session.rollback()
            raise

    def _count(self, filters: tuple) -> int:
        stmt = select(func.count()).select_from(EventModel).where(*filters)
        return int(self.session.scalar(stmt) or 0)

    @staticmethod
    def _validate_pagination(page: int, page_size: int) -> None:
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be >= 1")

    @staticmethod
    def _to_model_dict(event: EventRecord) -> dict:
        return {
            "id": event.id,
            "owner_id": event.owner_id,
            "title": event.title,
            "description": event.description,
            "starts_at": event.starts_at,
            "ends_at": event.ends_at,
            "venue": event.venue,
            "status": event.status.value,
            "version": event.version,
            "created_at": event.created_at,
            "updated_at": event.updated_at,
            "published_at": event.published_at,
        }

    @staticmethod
    def _to_outbox_model_dict(outbox: OutboxMessageRecord) -> dict:
        return {
            "id": outbox.id,
            "aggregate_type": outbox.aggregate_type,
            "aggregate_id": outbox.aggregate_id,
            "event_type": outbox.event_type,
            "aggregate_version": outbox.aggregate_version,
            "payload": outbox.payload,
            "status": outbox.status.value,
            "attempts": outbox.attempts,
            "available_at": outbox.available_at,
            "locked_at": outbox.locked_at,
            "locked_by": outbox.locked_by,
            "last_error": outbox.last_error,
            "correlation_id": outbox.correlation_id,
            "created_at": outbox.created_at,
            "published_at": outbox.published_at,
        }

    @staticmethod
    def _to_record(model: EventModel) -> EventRecord:
        return EventRecord(
            id=model.id,
            owner_id=model.owner_id,
            title=model.title,
            description=model.description,
            starts_at=model.starts_at,
            ends_at=model.ends_at,
            venue=model.venue,
            status=EventStatus(model.status),
            version=model.version,
            created_at=model.created_at,
            updated_at=model.updated_at,
            published_at=model.published_at,
        )
