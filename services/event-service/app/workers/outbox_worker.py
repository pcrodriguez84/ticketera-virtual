from __future__ import annotations

import logging
import signal
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.application.ports.event_publisher import PublishOutcome
from app.application.ports.outbox_repository import OutboxRepository
from app.core.config import Settings
from app.domain.outbox import OutboxMessageRecord
from app.infrastructure.db.repositories.outbox_repository import (
    SqlAlchemyOutboxRepository,
)
from app.infrastructure.db.session import get_engine, get_session_factory
from app.infrastructure.messaging.rabbitmq_publisher import (
    RabbitMQPublisher,
    RabbitMQPublisherConfig,
    sanitize_error_message,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class WorkerStats:
    claimed: int = 0
    sent: int = 0
    retried: int = 0
    failed_terminal: int = 0
    unroutable: int = 0
    reclaimed: int = 0


class OutboxWorker:
    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: sessionmaker[Session],
        publisher: RabbitMQPublisher,
        worker_id: str | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.publisher = publisher
        self.worker_id = worker_id or settings.outbox_worker_id or _default_worker_id()
        self._stop_requested = False

    def request_stop(self, *_args) -> None:
        self._stop_requested = True

    def run_forever(self) -> None:
        logger.info(
            "outbox_worker_started",
            extra={"worker_id": self.worker_id, "service": self.settings.service_name},
        )
        while not self._stop_requested:
            try:
                stats = self.run_once()
                self._log_cycle(stats)
                if stats.claimed == 0 and not self._stop_requested:
                    time.sleep(self.settings.outbox_poll_interval_seconds)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "outbox_worker_cycle_failed",
                    extra={"worker_id": self.worker_id},
                )
                if not self._stop_requested:
                    time.sleep(self.settings.outbox_poll_interval_seconds)
        self.publisher.close()
        logger.info("outbox_worker_stopped", extra={"worker_id": self.worker_id})

    def run_once(self) -> WorkerStats:
        stats = WorkerStats()
        now = _now_utc()
        with self.session_factory() as session:
            repo = SqlAlchemyOutboxRepository(session)
            stale_before = now - timedelta(
                seconds=self.settings.outbox_lock_timeout_seconds
            )
            stats.reclaimed = repo.reclaim_stale_processing(
                stale_before=stale_before, now=now
            )
            messages = repo.claim_batch(
                worker_id=self.worker_id,
                batch_size=self.settings.outbox_batch_size,
                now=now,
            )
        stats.claimed = len(messages)

        for message in messages:
            if self._stop_requested:
                break
            self._process_message(message, stats)
        return stats

    def _process_message(
        self, message: OutboxMessageRecord, stats: WorkerStats
    ) -> None:
        try:
            result = self.publisher.publish(message)
        except Exception:  # noqa: BLE001
            logger.exception(
                "outbox_publish_unexpected_error",
                extra=self._msg_extra(message, "publish_unexpected_error"),
            )
            self._mark_publish_failure(
                message,
                stats,
                "unexpected_publish_error",
            )
            return

        if result.outcome == PublishOutcome.ACKED:
            self._mark_sent_or_leave_recoverable(message, stats)
            return

        error = sanitize_error_message(result.error or result.outcome.value)
        if result.outcome == PublishOutcome.RETURNED_UNROUTABLE:
            stats.unroutable += 1
        self._mark_publish_failure(message, stats, error)

    def _mark_sent_or_leave_recoverable(
        self, message: OutboxMessageRecord, stats: WorkerStats
    ) -> None:
        now = _now_utc()
        try:
            with self.session_factory() as session:
                repo: OutboxRepository = SqlAlchemyOutboxRepository(session)
                updated = repo.mark_sent(
                    message_id=message.id, worker_id=self.worker_id, sent_at=now
                )
        except Exception:  # noqa: BLE001
            # RabbitMQ already confirmed the publish; do not mark SENT falsely.
            # Keep PROCESSING row recoverable by stale-lock reclaim. This is
            # at-least-once: duplicate publish may happen after reclaim.
            logger.exception(
                "outbox_mark_sent_failed_after_ack",
                extra=self._msg_extra(message, "mark_sent_failed_after_ack"),
            )
            return

        if updated:
            stats.sent += 1
        else:
            logger.warning(
                "outbox_mark_sent_skipped",
                extra=self._msg_extra(message, "mark_sent_rowcount_zero"),
            )

    def _mark_publish_failure(
        self, message: OutboxMessageRecord, stats: WorkerStats, error: str
    ) -> None:
        now = _now_utc()
        should_fail = message.attempts >= self.settings.outbox_max_attempts
        try:
            with self.session_factory() as session:
                repo: OutboxRepository = SqlAlchemyOutboxRepository(session)
                if should_fail:
                    updated = repo.mark_failed(
                        message_id=message.id,
                        worker_id=self.worker_id,
                        last_error=sanitize_error_message(error),
                        failed_at=now,
                    )
                    if updated:
                        stats.failed_terminal += 1
                    return

                backoff = _compute_backoff_seconds(
                    attempts=message.attempts,
                    base=self.settings.outbox_backoff_base_seconds,
                    max_seconds=self.settings.outbox_backoff_max_seconds,
                    jitter=self.settings.outbox_backoff_jitter_seconds,
                )
                updated = repo.mark_retry(
                    message_id=message.id,
                    worker_id=self.worker_id,
                    available_at=now + timedelta(seconds=backoff),
                    last_error=sanitize_error_message(error),
                )
        except Exception:  # noqa: BLE001
            logger.exception(
                "outbox_mark_failure_state_failed",
                extra=self._msg_extra(message, "mark_failure_state_failed"),
            )
            return

        if should_fail:
            return
        if updated:
            stats.retried += 1
        else:
            logger.warning(
                "outbox_mark_retry_skipped",
                extra=self._msg_extra(message, "mark_retry_rowcount_zero"),
            )

    def _log_cycle(self, stats: WorkerStats) -> None:
        try:
            with self.session_factory() as session:
                repo = SqlAlchemyOutboxRepository(session)
                counts = repo.count_by_status()
        except Exception:  # noqa: BLE001
            logger.exception(
                "outbox_worker_cycle_log_failed",
                extra={"worker_id": self.worker_id},
            )
            return
        logger.info(
            "outbox_worker_cycle",
            extra={
                "worker_id": self.worker_id,
                "claimed": stats.claimed,
                "sent": stats.sent,
                "retried": stats.retried,
                "failed_terminal": stats.failed_terminal,
                "unroutable": stats.unroutable,
                "reclaimed": stats.reclaimed,
                "pending": counts.get("PENDING", 0),
                "processing": counts.get("PROCESSING", 0),
                "failed": counts.get("FAILED", 0),
                "sent_total": counts.get("SENT", 0),
            },
        )

    @staticmethod
    def _msg_extra(message: OutboxMessageRecord, event: str) -> dict:
        return {
            "event": event,
            "outbox_id": str(message.id),
            "aggregate_id": str(message.aggregate_id),
            "event_type": message.event_type,
            "aggregate_version": message.aggregate_version,
            "attempts": message.attempts,
            "correlation_id": message.correlation_id,
        }


def _compute_backoff_seconds(
    *, attempts: int, base: float, max_seconds: float, jitter: float
) -> float:
    exp = max(0, attempts - 1)
    value = min(max_seconds, base * (2**exp))
    if jitter > 0:
        frac = (time.time() * 1000) % 1000 / 1000.0
        value = min(max_seconds, value + (frac * jitter))
    return float(value)


def _default_worker_id() -> str:
    import socket

    return f"{socket.gethostname()}-{uuid4().hex[:12]}"


def _now_utc() -> datetime:
    return datetime.now(UTC)


def build_worker_from_settings(settings: Settings) -> OutboxWorker:
    engine = get_engine(settings.database_url)
    session_factory = get_session_factory(engine)
    publisher = RabbitMQPublisher(
        RabbitMQPublisherConfig(
            url=settings.rabbitmq_url,
            exchange=settings.rabbitmq_exchange,
            exchange_type=settings.rabbitmq_exchange_type,
            routing_key=settings.rabbitmq_routing_key,
            publish_timeout_seconds=settings.rabbitmq_publish_timeout_seconds,
            confirm_timeout_seconds=settings.rabbitmq_confirm_timeout_seconds,
            mandatory=settings.rabbitmq_mandatory,
        )
    )
    return OutboxWorker(
        settings=settings,
        session_factory=session_factory,
        publisher=publisher,
    )


def main() -> None:
    from app.core.config import get_settings

    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(message)s",
    )
    worker = build_worker_from_settings(settings)
    signal.signal(signal.SIGINT, worker.request_stop)
    signal.signal(signal.SIGTERM, worker.request_stop)
    try:
        worker.run_forever()
    finally:
        worker.publisher.close()


if __name__ == "__main__":
    main()
