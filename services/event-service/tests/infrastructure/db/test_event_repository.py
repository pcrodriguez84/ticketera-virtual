from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.application.ports.event_repository import EventRecord
from app.domain.event import EventStatus
from app.infrastructure.db.repositories.event_repository import (
    SqlAlchemyEventRepository,
)


def sample_event(**overrides):
    now = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
    data = dict(
        id=uuid4(),
        owner_id=uuid4(),
        title="Recital",
        description="Prueba",
        starts_at=datetime(2026, 12, 1, 20, 0, tzinfo=UTC),
        ends_at=datetime(2026, 12, 1, 23, 0, tzinfo=UTC),
        venue={"name": "Teatro", "city": "Bahía Blanca"},
        status=EventStatus.DRAFT,
        version=1,
        created_at=now,
        updated_at=now,
        published_at=None,
    )
    data.update(overrides)
    return EventRecord(**data)


def test_create_and_get_by_id(db_session) -> None:
    repo = SqlAlchemyEventRepository(db_session)
    event = sample_event()

    created = repo.create(event)
    found = repo.get_by_id(event.id)

    assert created.id == event.id
    assert found is not None
    assert found.title == "Recital"
    assert found.status == EventStatus.DRAFT


def test_update_persists_changes_and_version(db_session) -> None:
    repo = SqlAlchemyEventRepository(db_session)
    event = repo.create(sample_event())

    event.title = "Recital actualizado"
    event.version = 2
    event.updated_at = datetime(2026, 11, 22, 13, 0, tzinfo=UTC)
    updated = repo.update(event)

    assert updated.title == "Recital actualizado"
    assert updated.version == 2


def test_list_by_owner_is_paginated_and_ordered(db_session) -> None:
    repo = SqlAlchemyEventRepository(db_session)
    owner_id = uuid4()
    other_owner = uuid4()
    for idx in range(3):
        repo.create(
            sample_event(
                owner_id=owner_id,
                title=f"Evento {idx}",
                created_at=datetime(2026, 11, 22, 10 + idx, 0, tzinfo=UTC),
                updated_at=datetime(2026, 11, 22, 10 + idx, 0, tzinfo=UTC),
            )
        )
    repo.create(sample_event(owner_id=other_owner, title="Otro"))

    page1, total1 = repo.list_by_owner(owner_id, page=1, page_size=2)
    page2, total2 = repo.list_by_owner(owner_id, page=2, page_size=2)

    assert total1 == 3
    assert total2 == 3
    assert [e.title for e in page1] == ["Evento 2", "Evento 1"]
    assert [e.title for e in page2] == ["Evento 0"]


def test_update_missing_event_raises(db_session) -> None:
    repo = SqlAlchemyEventRepository(db_session)

    with pytest.raises(LookupError):
        repo.update(sample_event())


def test_date_constraint_rejects_invalid_window(db_session) -> None:
    repo = SqlAlchemyEventRepository(db_session)
    event = sample_event(
        starts_at=datetime(2026, 12, 2, 20, 0, tzinfo=UTC),
        ends_at=datetime(2026, 12, 2, 19, 0, tzinfo=UTC),
    )

    with pytest.raises(IntegrityError):
        repo.create(event)
    db_session.rollback()


def test_indexes_exist_in_events_schema(db_session) -> None:
    rows = db_session.execute(
        text(
            """
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname = 'events' AND tablename = 'events'
            """
        )
    ).scalars()
    index_names = set(rows)

    assert "ix_events_status_starts_at" in index_names
    assert "ix_events_owner_id_created_at" in index_names
