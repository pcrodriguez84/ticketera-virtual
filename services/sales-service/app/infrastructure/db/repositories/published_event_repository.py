from datetime import datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.application.ports.published_events import EventPublishedMessage
from app.infrastructure.db.models.inbox_message import InboxMessageModel
from app.infrastructure.db.models.published_event import PublishedEventModel


class SqlAlchemyPublishedEventRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def register_inbox(
        self, message: EventPublishedMessage, *, received_at: datetime
    ) -> bool:
        statement = (
            pg_insert(InboxMessageModel)
            .values(
                message_id=message.message_id,
                event_id=message.event_id,
                version=message.version,
                payload=message.payload,
                received_at=received_at,
            )
            .on_conflict_do_nothing(index_elements=["message_id"])
            .returning(InboxMessageModel.message_id)
        )
        return self.session.scalar(statement) is not None

    def apply_projection(
        self, message: EventPublishedMessage, *, projected_at: datetime
    ) -> bool:
        statement = pg_insert(PublishedEventModel).values(
            event_id=message.event_id,
            version=message.version,
            occurred_at=message.occurred_at,
            title=message.title,
            starts_at=message.starts_at,
            ends_at=message.ends_at,
            venue=message.venue,
            created_at=projected_at,
            updated_at=projected_at,
        )
        statement = statement.on_conflict_do_update(
            index_elements=["event_id"],
            set_={
                "version": statement.excluded.version,
                "occurred_at": statement.excluded.occurred_at,
                "title": statement.excluded.title,
                "starts_at": statement.excluded.starts_at,
                "ends_at": statement.excluded.ends_at,
                "venue": statement.excluded.venue,
                "updated_at": statement.excluded.updated_at,
            },
            where=PublishedEventModel.version < statement.excluded.version,
        ).returning(PublishedEventModel.event_id)
        return self.session.scalar(statement) is not None
