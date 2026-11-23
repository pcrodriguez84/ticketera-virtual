from datetime import UTC, datetime
from uuid import uuid4

from app.application.ports.event_publisher import PublishOutcome, PublishResult
from app.core.config import Settings
from app.domain.outbox import OutboxMessageRecord, OutboxStatus
from app.workers.outbox_worker import OutboxWorker, _compute_backoff_seconds


class FakeRepo:
    def __init__(self, messages=None):
        self.messages = list(messages or [])
        self.sent = []
        self.retried = []
        self.failed = []
        self.reclaimed = 0
        self.counts = {"PENDING": 0, "PROCESSING": 0, "FAILED": 0, "SENT": 0}

    def claim_batch(self, *, worker_id, batch_size, now):
        return list(self.messages)

    def mark_sent(self, *, message_id, worker_id, sent_at):
        self.sent.append((message_id, worker_id, sent_at))
        return True

    def mark_retry(self, *, message_id, worker_id, available_at, last_error):
        self.retried.append((message_id, worker_id, available_at, last_error))
        return True

    def mark_failed(self, *, message_id, worker_id, last_error, failed_at):
        self.failed.append((message_id, worker_id, last_error, failed_at))
        return True

    def reclaim_stale_processing(self, *, stale_before, now):
        return self.reclaimed

    def count_by_status(self):
        return dict(self.counts)


class FakePublisher:
    def __init__(self, results):
        self.results = list(results)
        self.published = []

    def publish(self, message):
        self.published.append(message)
        return self.results.pop(0)

    def close(self):
        pass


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
        outbox_lock_timeout_seconds=60,
    )
    worker = OutboxWorker(
        settings=settings,
        session_factory=lambda: None,
        publisher=publisher,
        worker_id="w1",
    )
    worker.session_factory = lambda: _DummySession(repo)
    return worker


class _DummySession:
    def __init__(self, repo):
        self.repo = repo

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_worker_marks_sent_on_ack(monkeypatch):
    msg = _msg()
    repo = FakeRepo([msg])
    pub = FakePublisher([PublishResult(PublishOutcome.ACKED)])
    worker = _worker(repo, pub)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )
    stats = worker.run_once()
    assert stats.sent == 1
    assert repo.sent and repo.sent[0][0] == msg.id


def test_worker_retries_on_nack(monkeypatch):
    msg = _msg(attempts=1)
    repo = FakeRepo([msg])
    pub = FakePublisher([PublishResult(PublishOutcome.NACKED, "nack")])
    worker = _worker(repo, pub, outbox_max_attempts=3)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )
    stats = worker.run_once()
    assert stats.retried == 1
    assert repo.retried[0][3] == "nack"


def test_worker_marks_failed_on_max_attempts(monkeypatch):
    msg = _msg(attempts=3)
    repo = FakeRepo([msg])
    pub = FakePublisher([PublishResult(PublishOutcome.FAILED, "broker down")])
    worker = _worker(repo, pub, outbox_max_attempts=3)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )
    stats = worker.run_once()
    assert stats.failed_terminal == 1
    assert repo.failed[0][2] == "broker down"


def test_worker_handles_unroutable_as_retry_then_failed(monkeypatch):
    msg = _msg(attempts=3)
    repo = FakeRepo([msg])
    pub = FakePublisher(
        [PublishResult(PublishOutcome.RETURNED_UNROUTABLE, "unroutable:312:NO_ROUTE")]
    )
    worker = _worker(repo, pub, outbox_max_attempts=3)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )
    stats = worker.run_once()
    assert stats.unroutable == 1
    assert stats.failed_terminal == 1


def test_backoff_is_exponential_and_capped():
    assert _compute_backoff_seconds(attempts=1, base=5, max_seconds=300, jitter=0) == 5
    assert _compute_backoff_seconds(attempts=2, base=5, max_seconds=300, jitter=0) == 10
    assert _compute_backoff_seconds(attempts=3, base=5, max_seconds=300, jitter=0) == 20
    assert _compute_backoff_seconds(attempts=10, base=5, max_seconds=30, jitter=0) == 30


def test_worker_handles_db_failure_after_ack_without_false_sent(monkeypatch):
    msg = _msg(attempts=1)
    repo = FakeRepo([msg])
    repo.mark_sent = lambda **kwargs: (_ for _ in ()).throw(RuntimeError("db down"))
    pub = FakePublisher([PublishResult(PublishOutcome.ACKED)])
    worker = _worker(repo, pub)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )

    stats = worker.run_once()
    assert stats.sent == 0
    assert repo.sent == []


def test_reclaim_then_claim_increments_attempts_and_can_fail_terminal(monkeypatch):
    # Simulates abandoned PROCESSING after crash/reclaim: next claim increments
    # attempts and then fails terminal on publish error.
    msg = _msg(attempts=3)
    repo = FakeRepo([msg])
    pub = FakePublisher([PublishResult(PublishOutcome.FAILED, "still down")])
    worker = _worker(repo, pub, outbox_max_attempts=3)
    monkeypatch.setattr(
        "app.workers.outbox_worker.SqlAlchemyOutboxRepository",
        lambda session: session.repo,
    )

    stats = worker.run_once()
    assert stats.failed_terminal == 1
    assert repo.failed
