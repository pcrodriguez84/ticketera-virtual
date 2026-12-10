from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.application.ports.published_events import EventPublishedMessage
from app.application.use_cases.consume_event_published import (
    EventConsumptionResult,
    consume_event_published,
)
from app.infrastructure.db.models.event_inventory import EventInventoryModel
from app.infrastructure.db.models.inbox_message import InboxMessageModel
from app.infrastructure.db.models.published_event import PublishedEventModel
from app.infrastructure.db.repositories.published_event_repository import (
    SqlAlchemyPublishedEventRepository,
)


@pytest.fixture(autouse=True)
def clean_event_consumer_data(migrated_database):
    with migrated_database["engine"].begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE sales.inbox_messages, sales.published_events, "
                "sales.event_inventories CASCADE"
            )
        )
    yield


def session_factory(migrated_database):
    return sessionmaker(
        bind=migrated_database["engine"],
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def message(*, version: int = 2, event_id=None, title: str = "Evento actual"):
    now = datetime.now(UTC)
    message_id = uuid4()
    event_id = event_id or uuid4()
    payload = {
        "messageId": str(message_id),
        "eventId": str(event_id),
        "version": version,
        "occurredAt": now.isoformat(),
        "data": {
            "title": title,
            "startsAt": (now + timedelta(days=1)).isoformat(),
            "endsAt": (now + timedelta(days=1, hours=2)).isoformat(),
            "venue": {"name": "Teatro", "city": "La Plata"},
        },
    }
    return EventPublishedMessage(
        message_id=message_id,
        event_id=event_id,
        version=version,
        occurred_at=now,
        title=title,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        venue=payload["data"]["venue"],
        payload=payload,
    )


def consume(migrated_database, incoming, *, repo_class=None, received_at=None):
    repository_class = repo_class or SqlAlchemyPublishedEventRepository
    with session_factory(migrated_database)() as session:
        return consume_event_published(
            incoming,
            repo=repository_class(session),
            session=session,
            received_at=received_at,
        )


def projection(migrated_database, event_id):
    with session_factory(migrated_database)() as session:
        return session.get(PublishedEventModel, event_id)


def count(migrated_database, model) -> int:
    with session_factory(migrated_database)() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_first_delivery_commits_inbox_and_projection_without_inventory(
    migrated_database,
) -> None:
    incoming = message()
    received_at = datetime.now(UTC)

    result = consume(migrated_database, incoming, received_at=received_at)

    assert result is EventConsumptionResult.APPLIED
    stored = projection(migrated_database, incoming.event_id)
    assert stored.version == incoming.version
    assert stored.title == incoming.title
    assert stored.updated_at == received_at
    assert count(migrated_database, InboxMessageModel) == 1
    assert count(migrated_database, EventInventoryModel) == 0


def test_duplicate_has_no_additional_persistent_effects(migrated_database) -> None:
    incoming = message()
    first_received_at = datetime.now(UTC)
    consume(migrated_database, incoming, received_at=first_received_at)
    before = projection(migrated_database, incoming.event_id)

    result = consume(
        migrated_database,
        incoming,
        received_at=first_received_at + timedelta(minutes=1),
    )

    after = projection(migrated_database, incoming.event_id)
    assert result is EventConsumptionResult.DUPLICATE
    assert after.version == before.version
    assert after.updated_at == before.updated_at
    assert count(migrated_database, InboxMessageModel) == 1
    with session_factory(migrated_database)() as session:
        inbox = session.get(InboxMessageModel, incoming.message_id)
        assert inbox.received_at == first_received_at


@pytest.mark.parametrize("older_version", [1, 2])
def test_equal_or_older_version_does_not_overwrite_projection(
    migrated_database, older_version
) -> None:
    event_id = uuid4()
    current = message(version=2, event_id=event_id, title="Versión vigente")
    consume(migrated_database, current)
    before = projection(migrated_database, event_id)
    outdated = message(
        version=older_version,
        event_id=event_id,
        title="Versión desactualizada",
    )

    result = consume(migrated_database, outdated)

    after = projection(migrated_database, event_id)
    assert result is EventConsumptionResult.STALE
    assert after.version == 2
    assert after.title == "Versión vigente"
    assert after.updated_at == before.updated_at
    assert count(migrated_database, InboxMessageModel) == 2


def test_newer_version_updates_projection(migrated_database) -> None:
    event_id = uuid4()
    consume(migrated_database, message(version=2, event_id=event_id))

    result = consume(
        migrated_database,
        message(version=3, event_id=event_id, title="Versión nueva"),
    )

    assert result is EventConsumptionResult.APPLIED
    assert projection(migrated_database, event_id).title == "Versión nueva"


def test_projection_failure_rolls_back_inbox(migrated_database) -> None:
    incoming = message()

    class FailingRepository(SqlAlchemyPublishedEventRepository):
        def apply_projection(self, message, *, projected_at):
            super().apply_projection(message, projected_at=projected_at)
            raise RuntimeError("injected projection failure")

    with pytest.raises(RuntimeError):
        consume(migrated_database, incoming, repo_class=FailingRepository)

    assert count(migrated_database, InboxMessageModel) == 0
    assert count(migrated_database, PublishedEventModel) == 0

    assert consume(migrated_database, incoming) is EventConsumptionResult.APPLIED
    assert count(migrated_database, InboxMessageModel) == 1


def test_concurrent_duplicate_is_applied_only_once(migrated_database) -> None:
    incoming = message()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(lambda _: consume(migrated_database, incoming), range(2))
        )

    assert sorted(result.value for result in results) == ["APPLIED", "DUPLICATE"]
    assert count(migrated_database, InboxMessageModel) == 1
    assert count(migrated_database, PublishedEventModel) == 1
