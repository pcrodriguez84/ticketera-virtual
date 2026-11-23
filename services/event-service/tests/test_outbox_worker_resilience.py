from datetime import UTC, datetime
from uuid import uuid4

from app.application.ports.event_publisher import PublishOutcome, PublishResult
from app.core.config import Settings
from app.domain.outbox import OutboxMessageRecord, OutboxStatus
from app.workers.outbox_worker import OutboxWorker


class FakeRepo:
    def __init__(self, messages=None, fail_mark_sent=False, fail_mark_retry=False):
        self.messages = list(messages or [])
        self.sent = []
        self.retried = []
        self.failed = []
        self.fail_mark_sent = fail_mark_sent
        self.fail_mark_retry = fail_mark_retry
        self.counts = {"PENDING": 0, "PROCESSING": 0, "FAILED": 0, "SENT": 0}

    def claim_batch(self, *, worker_id, batch_size, now):
        return list(self.messages)

    def mark_sent(self, *, message_id, worker_id, sent_at):
        if self.fail_mark_sent:
            raise RuntimeError("db down")
        self.sent.append((message_id, worker_id, sent_at))
        return True

    def mark_retry(self, *, message_id, worker_id, available_at, last_error):
        if self.fail_mark_retry:
            raise RuntimeError("db down")
        self.retried.append((message_id, worker_id, available_at, last_error))
        return True

    def mark_failed(self, *, message_id, worker_id, last_error, failed_at):
        self.failed.append((message_id, worker_id, last_error, failed_at))
        return True

    def reclaim_stale_processing(self, *, stale_before, now):
        return 0

    def count_by_status(self):
        return dict(self.counts)


class FakePublisher:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def publish(self, message):
        self.calls += 1
        return self.result

    def close(self):
        pass


class DummySession:
    def __init__(self, repo):
        self.repo = repo

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _msg(attempts=1):
    now = datetime.now(UTC)
    return OutboxMessageRecord(
        id=uuid4(),
        aggregate_type="event",
        aggregate_id=uuid4(),
        event_type="event.published.v1",
        aggregate_version=1,
        payload={"messageId": str(uuid4())},
        status=OutboxStatus.PROCESSING,
        attempts=attempts,
        available_at=now,
        locked_at=now,
        locked_by="w1",
        last_error=None,
        correlation_id="c1",
        created_at=now,
        published_at=None,
    )


def _worker(repo, publisher, **overrides):
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost:5432/db",
        outbox_max_attempts=overrides.get("outbox_max_attempts", 3),
        outbox_backoff_base_seconds=1,
        outbox_backoff_max_seconds=10,
        outbox_backoff_jitter_seconds=0,
    )
    worker = OutboxWorker(
        settings=settings,
        session_factory=lambda: DummySession(repo),
        publisher=publisher,
        worker_id="w1",
    )
    return worker


def test_ack_then_mark_sent_db_failure_does_not_mark_sent(monkeypatch):
    msg = _msg(attempts=1)
    repo = FakeRepo([msg], fail_mark_sent=True)
    pub = FakePublisher(PublishResult(PublishOutcome.ACKED))
    worker = _worker(repo, pub)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )

    stats = worker.run_once()

    assert pub.calls == 1
    assert stats.sent == 0
    assert repo.sent == []
    # No false SENT; message remains recoverable by stale reclaim policy.


def test_publish_failure_mark_retry_db_failure_does_not_crash_worker(monkeypatch):
    msg = _msg(attempts=1)
    repo = FakeRepo([msg], fail_mark_retry=True)
    pub = FakePublisher(PublishResult(PublishOutcome.FAILED, "broker down"))
    worker = _worker(repo, pub, outbox_max_attempts=3)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )

    stats = worker.run_once()

    assert stats.retried == 0
    assert stats.failed_terminal == 0
    assert repo.retried == []
