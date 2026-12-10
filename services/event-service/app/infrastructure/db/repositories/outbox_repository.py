from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.application.ports.outbox_repository import OutboxRepository
from app.domain.outbox import OutboxMessageRecord, OutboxStatus
from app.infrastructure.db.models.outbox_message import OutboxMessageModel
from app.infrastructure.messaging.rabbitmq_publisher import sanitize_error_message

_CLAIMABLE_STATUSES = (OutboxStatus.PENDING.value,)


class SqlAlchemyOutboxRepository(OutboxRepository):
    def __init__(self, session: Session) -> None:
        self.session = session

    def claim_batch(
        self, *, worker_id: str, batch_size: int, now: datetime
    ) -> list[OutboxMessageRecord]:
        if batch_size < 1:
            return []
        try:
            stmt = (
                select(OutboxMessageModel)
                .where(
                    OutboxMessageModel.status.in_(_CLAIMABLE_STATUSES),
                    OutboxMessageModel.available_at <= now,
                )
                .order_by(
                    OutboxMessageModel.available_at.asc(),
                    OutboxMessageModel.created_at.asc(),
                )
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
            models = self.session.scalars(stmt).all()
            if not models:
                self.session.rollback()
                return []

            for model in models:
                model.status = OutboxStatus.PROCESSING.value
                model.locked_at = now
                model.locked_by = worker_id
                model.attempts = int(model.attempts) + 1

            self.session.commit()
            for model in models:
                self.session.refresh(model)
            return [self._to_record(model) for model in models]
        except Exception:
            self.session.rollback()
            raise

    def mark_sent(self, *, message_id: UUID, worker_id: str, sent_at: datetime) -> bool:
        try:
            stmt = (
                update(OutboxMessageModel)
                .where(
                    OutboxMessageModel.id == message_id,
                    OutboxMessageModel.status == OutboxStatus.PROCESSING.value,
                    OutboxMessageModel.locked_by == worker_id,
                )
                .values(
                    status=OutboxStatus.SENT.value,
                    published_at=sent_at,
                    locked_at=None,
                    locked_by=None,
                    last_error=None,
                )
            )
            result = self.session.execute(stmt)
            self.session.commit()
            return bool(result.rowcount)
        except Exception:
            self.session.rollback()
            raise

    def mark_retry(
        self,
        *,
        message_id: UUID,
        worker_id: str,
        available_at: datetime,
        last_error: str,
    ) -> bool:
        return self._mark_terminal_or_retry(
            message_id=message_id,
            worker_id=worker_id,
            status=OutboxStatus.PENDING,
            available_at=available_at,
            last_error=last_error,
            published_at=None,
        )

    def mark_failed(
        self,
        *,
        message_id: UUID,
        worker_id: str,
        last_error: str,
        failed_at: datetime,
    ) -> bool:
        return self._mark_terminal_or_retry(
            message_id=message_id,
            worker_id=worker_id,
            status=OutboxStatus.FAILED,
            available_at=failed_at,
            last_error=last_error,
            published_at=None,
        )

    def reclaim_stale_processing(self, *, stale_before: datetime, now: datetime) -> int:
        try:
            stmt = (
                update(OutboxMessageModel)
                .where(
                    OutboxMessageModel.status == OutboxStatus.PROCESSING.value,
                    OutboxMessageModel.locked_at.is_not(None),
                    OutboxMessageModel.locked_at < stale_before,
                )
                .values(
                    status=OutboxStatus.PENDING.value,
                    available_at=now,
                    locked_at=None,
                    locked_by=None,
                    last_error="stale processing lock reclaimed",
                )
            )
            result = self.session.execute(stmt)
            self.session.commit()
            return int(result.rowcount or 0)
        except Exception:
            self.session.rollback()
            raise

    def count_by_status(self) -> dict[str, int]:
        stmt = (
            select(OutboxMessageModel.status, func.count())
            .select_from(OutboxMessageModel)
            .group_by(OutboxMessageModel.status)
        )
        rows = self.session.execute(stmt).all()
        counts = {status.value: 0 for status in OutboxStatus}
        for status, count in rows:
            counts[str(status)] = int(count)
        return counts

    def _mark_terminal_or_retry(
        self,
        *,
        message_id: UUID,
        worker_id: str,
        status: OutboxStatus,
        available_at: datetime,
        last_error: str,
        published_at: datetime | None,
    ) -> bool:
        try:
            stmt = (
                update(OutboxMessageModel)
                .where(
                    OutboxMessageModel.id == message_id,
                    OutboxMessageModel.status == OutboxStatus.PROCESSING.value,
                    OutboxMessageModel.locked_by == worker_id,
                )
                .values(
                    status=status.value,
                    available_at=available_at,
                    locked_at=None,
                    locked_by=None,
                    last_error=_sanitize_last_error(last_error),
                    published_at=published_at,
                )
            )
            result = self.session.execute(stmt)
            self.session.commit()
            return bool(result.rowcount)
        except Exception:
            self.session.rollback()
            raise

    @staticmethod
    def _to_record(model: OutboxMessageModel) -> OutboxMessageRecord:
        return OutboxMessageRecord(
            id=model.id,
            aggregate_type=model.aggregate_type,
            aggregate_id=model.aggregate_id,
            event_type=model.event_type,
            aggregate_version=model.aggregate_version,
            payload=model.payload,
            status=OutboxStatus(model.status),
            attempts=int(model.attempts),
            available_at=model.available_at,
            locked_at=model.locked_at,
            locked_by=model.locked_by,
            last_error=model.last_error,
            correlation_id=model.correlation_id,
            created_at=model.created_at,
            published_at=model.published_at,
        )


def _sanitize_last_error(last_error: str | None) -> str | None:
    if last_error is None:
        return None
    return sanitize_error_message(last_error)[:1000]
