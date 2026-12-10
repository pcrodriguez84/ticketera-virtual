from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from time import sleep
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.domain.inventory import InventoryValidationError, ZoneDraft, ZoneKind
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)


def _session_factory(database_url: str):
    engine = create_engine(database_url)
    factory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    return engine, factory


def test_concurrent_replacements_are_serialized(migrated_database):
    event_id = uuid4()
    database_url = migrated_database["database_url"]
    first_locked = Event()
    release_first = Event()

    def replace_first():
        engine, factory = _session_factory(database_url)
        try:
            with factory() as session:
                SqlAlchemyInventoryRepository(session).replace_inventory(
                    event_id,
                    [
                        ZoneDraft(
                            code="A",
                            name="A",
                            kind=ZoneKind.GENERAL,
                            capacity=1,
                        )
                    ],
                )
                first_locked.set()
                assert release_first.wait(5)
                session.commit()
        finally:
            engine.dispose()

    def replace_second():
        assert first_locked.wait(5)
        engine, factory = _session_factory(database_url)
        try:
            with factory() as session:
                SqlAlchemyInventoryRepository(session).replace_inventory(
                    event_id,
                    [
                        ZoneDraft(
                            code="B",
                            name="B",
                            kind=ZoneKind.GENERAL,
                            capacity=2,
                        )
                    ],
                )
                session.commit()
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(replace_first)
        assert first_locked.wait(5)
        second = executor.submit(replace_second)

        sleep(0.3)
        assert not second.done()

        release_first.set()
        first.result(timeout=5)
        second.result(timeout=5)

    engine, factory = _session_factory(database_url)
    try:
        with factory() as session:
            zones = SqlAlchemyInventoryRepository(session).list_zones(event_id)
            assert [(zone.code, zone.capacity) for zone in zones] == [("B", 2)]
    finally:
        engine.dispose()


def test_reservation_lock_blocks_inventory_replacement(migrated_database):
    event_id = uuid4()
    customer_id = uuid4()
    database_url = migrated_database["database_url"]

    engine, factory = _session_factory(database_url)
    try:
        with factory() as session:
            SqlAlchemyInventoryRepository(session).replace_inventory(
                event_id,
                [
                    ZoneDraft(
                        code="A",
                        name="A",
                        kind=ZoneKind.GENERAL,
                        capacity=1,
                    )
                ],
            )
            session.commit()
    finally:
        engine.dispose()

    reservation_locked = Event()
    release_reservation = Event()
    replacement_started = Event()

    def hold_reservation():
        engine, factory = _session_factory(database_url)
        try:
            with factory() as session:
                repository = SqlAlchemyInventoryRepository(session)
                assert repository.lock_inventory_for_update(event_id) is not None
                now = datetime.now(UTC)
                session.add(
                    ReservationModel(
                        id=uuid4(),
                        event_id=event_id,
                        customer_id=customer_id,
                        status="HELD",
                        expires_at=now + timedelta(seconds=600),
                        created_at=now,
                        updated_at=now,
                    )
                )
                session.flush()
                reservation_locked.set()
                assert release_reservation.wait(5)
                session.commit()
        finally:
            engine.dispose()

    def replace_inventory() -> str:
        assert reservation_locked.wait(5)
        replacement_started.set()
        engine, factory = _session_factory(database_url)
        try:
            with factory() as session:
                repository = SqlAlchemyInventoryRepository(session)
                try:
                    repository.replace_inventory(
                        event_id,
                        [
                            ZoneDraft(
                                code="B",
                                name="B",
                                kind=ZoneKind.GENERAL,
                                capacity=2,
                            )
                        ],
                    )
                    session.commit()
                    return "replaced"
                except InventoryValidationError as exc:
                    session.rollback()
                    return str(exc)
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as executor:
        holder = executor.submit(hold_reservation)
        assert reservation_locked.wait(5)
        replacer = executor.submit(replace_inventory)
        assert replacement_started.wait(5)

        sleep(0.3)
        assert not replacer.done()

        release_reservation.set()
        holder.result(timeout=5)
        outcome = replacer.result(timeout=5)

    assert "after reservations exist" in outcome

    engine, factory = _session_factory(database_url)
    try:
        with factory() as session:
            zones = SqlAlchemyInventoryRepository(session).list_zones(event_id)
            assert [zone.code for zone in zones] == ["A"]
    finally:
        engine.dispose()
