import threading
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from app.infrastructure.db.models.outbox_message import OutboxMessageModel
from app.infrastructure.db.repositories.outbox_repository import (
    SqlAlchemyOutboxRepository,
)


def _insert_outbox(
    session, *, status="PENDING", attempts=0, locked_by=None, locked_at=None
):
    now = datetime.now(UTC)
    row = OutboxMessageModel(
        id=uuid4(),
        aggregate_type="event",
        aggregate_id=uuid4(),
        event_type="event.published.v1",
        aggregate_version=1,
        payload={"messageId": str(uuid4())},
        status=status,
        attempts=attempts,
        available_at=now - timedelta(seconds=1),
        locked_at=locked_at,
        locked_by=locked_by,
        last_error=None,
        correlation_id="corr",
        created_at=now,
        published_at=None,
    )
    session.add(row)
    session.commit()
    return row.id


def test_concurrent_claims_do_not_double_claim(migrated_database):
    engine = migrated_database["engine"]
    maker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    ids = []
    with maker() as session:
        for _ in range(6):
            ids.append(_insert_outbox(session))

    barrier = threading.Barrier(2)
    results = {}

    def claim(name):
        session = maker()
        repo = SqlAlchemyOutboxRepository(session)
        try:
            barrier.wait(timeout=10)
            claimed = repo.claim_batch(
                worker_id=name,
                batch_size=10,
                now=datetime.now(UTC),
            )
            results[name] = [str(m.id) for m in claimed]
        finally:
            session.close()

    t1 = threading.Thread(target=claim, args=("w1",))
    t2 = threading.Thread(target=claim, args=("w2",))
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)

    assert not t1.is_alive()
    assert not t2.is_alive()
    all_claimed = results["w1"] + results["w2"]
    assert len(all_claimed) == 6
    assert len(set(all_claimed)) == 6

    with maker() as session:
        rows = (
            session.query(OutboxMessageModel)
            .filter(OutboxMessageModel.id.in_(ids))
            .all()
        )
        assert len(rows) == 6
        assert all(r.status == "PROCESSING" for r in rows)
        assert {r.locked_by for r in rows} <= {"w1", "w2"}


def test_old_worker_cannot_overwrite_new_claim(migrated_database):
    engine = migrated_database["engine"]
    maker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with maker() as session:
        msg_id = _insert_outbox(
            session,
            status="PROCESSING",
            attempts=1,
            locked_by="worker-a",
            locked_at=datetime.now(UTC) - timedelta(minutes=10),
        )

    # reclaim as done by worker b
    with maker() as session:
        repo = SqlAlchemyOutboxRepository(session)
        reclaimed = repo.reclaim_stale_processing(
            stale_before=datetime.now(UTC) - timedelta(minutes=1),
            now=datetime.now(UTC),
        )
        assert reclaimed == 1

    with maker() as session:
        repo = SqlAlchemyOutboxRepository(session)
        batch = repo.claim_batch(
            worker_id="worker-b", batch_size=10, now=datetime.now(UTC)
        )
        assert len(batch) == 1
        assert batch[0].locked_by == "worker-b"

    # old worker tries to mark sent/retry/failed
    with maker() as session:
        repo = SqlAlchemyOutboxRepository(session)
        assert (
            repo.mark_sent(
                message_id=msg_id, worker_id="worker-a", sent_at=datetime.now(UTC)
            )
            is False
        )
        assert (
            repo.mark_retry(
                message_id=msg_id,
                worker_id="worker-a",
                available_at=datetime.now(UTC),
                last_error="x",
            )
            is False
        )
        assert (
            repo.mark_failed(
                message_id=msg_id,
                worker_id="worker-a",
                last_error="x",
                failed_at=datetime.now(UTC),
            )
            is False
        )

    with maker() as session:
        row = session.get(OutboxMessageModel, msg_id)
        assert row.status == "PROCESSING"
        assert row.locked_by == "worker-b"
