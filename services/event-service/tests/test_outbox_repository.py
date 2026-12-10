from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from app.domain.outbox import OutboxStatus
from app.infrastructure.db.models.outbox_message import OutboxMessageModel
from app.infrastructure.db.repositories.outbox_repository import (
    SqlAlchemyOutboxRepository,
)


def _insert_outbox(
    session,
    *,
    status="PENDING",
    available_at=None,
    locked_at=None,
    locked_by=None,
    attempts=0,
):
    now = datetime.now(UTC)
    row = OutboxMessageModel(
        id=uuid4(),
        aggregate_type="event",
        aggregate_id=uuid4(),
        event_type="event.published.v1",
        aggregate_version=1,
        payload={
            "messageId": str(uuid4()),
            "eventId": str(uuid4()),
            "version": 1,
            "occurredAt": "2026-11-22T00:00:00Z",
            "data": {
                "title": "T",
                "startsAt": "2026-11-22T00:00:00Z",
                "endsAt": "2026-11-22T01:00:00Z",
                "venue": {"name": "V", "city": "C"},
            },
        },
        status=status,
        attempts=attempts,
        available_at=available_at or now - timedelta(seconds=1),
        locked_at=locked_at,
        locked_by=locked_by,
        last_error=None,
        correlation_id="corr",
        created_at=now,
        published_at=None,
    )
    session.add(row)
    session.commit()
    return row


def test_claim_batch_skips_locked_and_marks_processing(migrated_database):
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as s1, Session() as s2:
        _insert_outbox(s1)
        _insert_outbox(s1)
        repo1 = SqlAlchemyOutboxRepository(s1)
        repo2 = SqlAlchemyOutboxRepository(s2)
        now = datetime.now(UTC)

        s1.begin()
        s2.begin()
        batch1 = repo1.claim_batch(worker_id="w1", batch_size=10, now=now)
        batch2 = repo2.claim_batch(worker_id="w2", batch_size=10, now=now)

        assert len(batch1) == 2
        assert len(batch2) == 0
        assert all(m.status == OutboxStatus.PROCESSING for m in batch1)
        assert all(m.locked_by == "w1" for m in batch1)
        assert all(m.attempts == 1 for m in batch1)


def test_claim_batch_does_not_claim_failed_terminal(migrated_database):
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as session:
        _insert_outbox(session, status="FAILED")
        repo = SqlAlchemyOutboxRepository(session)
        batch = repo.claim_batch(worker_id="w1", batch_size=10, now=datetime.now(UTC))
        assert batch == []


def test_mark_sent_only_for_current_claim(migrated_database):
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as session:
        row = _insert_outbox(
            session,
            status="PROCESSING",
            locked_at=datetime.now(UTC),
            locked_by="w1",
            attempts=1,
        )
        repo = SqlAlchemyOutboxRepository(session)

        assert (
            repo.mark_sent(
                message_id=row.id,
                worker_id="old-worker",
                sent_at=datetime.now(UTC),
            )
            is False
        )
        assert (
            repo.mark_sent(message_id=row.id, worker_id="w1", sent_at=datetime.now(UTC))
            is True
        )
        session.refresh(row)
        assert row.status == "SENT"
        assert row.locked_by is None


def test_mark_retry_and_failed_guarded_by_worker(migrated_database):
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as session:
        row = _insert_outbox(
            session,
            status="PROCESSING",
            locked_at=datetime.now(UTC),
            locked_by="w1",
            attempts=1,
        )
        repo = SqlAlchemyOutboxRepository(session)
        now = datetime.now(UTC)

        assert (
            repo.mark_retry(
                message_id=row.id,
                worker_id="other",
                available_at=now,
                last_error="x",
            )
            is False
        )
        assert (
            repo.mark_retry(
                message_id=row.id,
                worker_id="w1",
                available_at=now,
                last_error="boom",
            )
            is True
        )
        session.refresh(row)
        assert row.status == "PENDING"
        assert row.last_error == "boom"

        row.status = "PROCESSING"
        row.locked_by = "w2"
        row.locked_at = now
        session.commit()

        assert (
            repo.mark_failed(
                message_id=row.id, worker_id="w1", last_error="no", failed_at=now
            )
            is False
        )
        assert (
            repo.mark_failed(
                message_id=row.id,
                worker_id="w2",
                last_error="terminal",
                failed_at=now,
            )
            is True
        )
        session.refresh(row)
        assert row.status == "FAILED"


def test_reclaim_stale_processing(migrated_database):
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as session:
        old = datetime.now(UTC) - timedelta(minutes=10)
        row = _insert_outbox(
            session,
            status="PROCESSING",
            locked_at=old,
            locked_by="dead",
            attempts=3,
        )
        repo = SqlAlchemyOutboxRepository(session)
        reclaimed = repo.reclaim_stale_processing(
            stale_before=datetime.now(UTC) - timedelta(minutes=1),
            now=datetime.now(UTC),
        )
        assert reclaimed == 1
        session.refresh(row)
        assert row.status == "PENDING"
        assert row.locked_by is None
        assert row.locked_at is None


def test_reclaimed_message_can_be_claimed_again_and_attempts_increment(
    migrated_database,
):
    engine = migrated_database["engine"]
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as session:
        old = datetime.now(UTC) - timedelta(minutes=10)
        row = _insert_outbox(
            session,
            status="PROCESSING",
            locked_at=old,
            locked_by="dead",
            attempts=2,
        )
        repo = SqlAlchemyOutboxRepository(session)
        repo.reclaim_stale_processing(
            stale_before=datetime.now(UTC) - timedelta(minutes=1),
            now=datetime.now(UTC),
        )
        claimed = repo.claim_batch(worker_id="w2", batch_size=10, now=datetime.now(UTC))
        claimed_ids = {m.id for m in claimed}
        assert row.id in claimed_ids
        reclaimed_msg = next(m for m in claimed if m.id == row.id)
        assert reclaimed_msg.attempts == 3
        assert reclaimed_msg.status == OutboxStatus.PROCESSING
