from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.domain.inventory import InventoryValidationError, ZoneDraft, ZoneKind
from app.infrastructure.db.models.event_inventory import EventInventoryModel
from app.infrastructure.db.models.zone import ZoneModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)


def _session_for(database_url: str):
    engine = create_engine(database_url)
    session_factory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    return engine, session_factory()


def test_replace_inventory_does_not_commit_until_caller_commits(
    migrated_database,
):
    event_id = uuid4()
    database_url = migrated_database["database_url"]

    writer_engine, writer = _session_for(database_url)
    reader_engine, reader = _session_for(database_url)
    try:
        SqlAlchemyInventoryRepository(writer).replace_inventory(
            event_id,
            [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=2)],
        )

        assert reader.get(EventInventoryModel, event_id) is None
        reader.rollback()

        writer.commit()

        assert reader.get(EventInventoryModel, event_id) is not None
        assert (
            reader.scalar(
                select(func.count())
                .select_from(ZoneModel)
                .where(ZoneModel.event_id == event_id)
            )
            == 1
        )
    finally:
        writer.close()
        reader.close()
        writer_engine.dispose()
        reader_engine.dispose()


def test_invalid_inventory_does_not_create_inventory_row(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)

    with pytest.raises(InventoryValidationError):
        repository.replace_inventory(event_id, [])

    db_session.rollback()
    assert db_session.get(EventInventoryModel, event_id) is None


def test_caller_rollback_removes_all_inventory_writes_after_flush_error(
    db_session, monkeypatch
):
    event_id = uuid4()
    duplicate_zone_id = uuid4()
    zone_ids = iter([duplicate_zone_id, duplicate_zone_id])
    monkeypatch.setattr(
        "app.infrastructure.db.repositories.inventory_repository.uuid4",
        lambda: next(zone_ids),
    )
    repository = SqlAlchemyInventoryRepository(db_session)

    with pytest.raises(IntegrityError):
        repository.replace_inventory(
            event_id,
            [
                ZoneDraft(code="A", name="A", kind=ZoneKind.GENERAL, capacity=1),
                ZoneDraft(code="B", name="B", kind=ZoneKind.GENERAL, capacity=1),
            ],
        )

    db_session.rollback()
    assert db_session.get(EventInventoryModel, event_id) is None
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(ZoneModel)
            .where(ZoneModel.event_id == event_id)
        )
        == 0
    )
