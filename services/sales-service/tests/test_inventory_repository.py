from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.domain.inventory import (
    InventoryValidationError,
    SeatStatus,
    ZoneDraft,
    ZoneKind,
)
from app.infrastructure.db.models.reservation import ReservationModel
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)


def test_replace_inventory_supports_multiple_general_zones_without_seats(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)

    repository.replace_inventory(
        event_id,
        [
            ZoneDraft(code="VIP", name="VIP", kind=ZoneKind.GENERAL, capacity=10),
            ZoneDraft(
                code="GENERAL", name="General", kind=ZoneKind.GENERAL, capacity=5
            ),
        ],
    )

    zones = repository.list_zones(event_id)
    assert [
        (zone.code, zone.kind, zone.capacity, zone.available) for zone in zones
    ] == [
        ("GENERAL", "GENERAL", 5, 5),
        ("VIP", "GENERAL", 10, 10),
    ]
    assert repository.list_seats(event_id) == []


def test_replace_inventory_supports_multiple_numbered_zones_with_null_available(
    db_session,
):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)

    repository.replace_inventory(
        event_id,
        [
            ZoneDraft(
                code="A",
                name="Platea A",
                kind=ZoneKind.NUMBERED,
                capacity=2,
                seats=("A-1", "A-2"),
            ),
            ZoneDraft(
                code="B",
                name="Platea B",
                kind=ZoneKind.NUMBERED,
                capacity=1,
                seats=("B-1",),
            ),
        ],
    )

    zones = repository.list_zones(event_id)
    assert [(zone.code, zone.capacity, zone.available) for zone in zones] == [
        ("A", 2, None),
        ("B", 1, None),
    ]
    seats = repository.list_seats(event_id)
    assert len(seats) == 3
    assert {seat.status for seat in seats} == {SeatStatus.AVAILABLE.value}
    assert {seat.code for seat in seats} == {"A-1", "A-2", "B-1"}


def test_replace_inventory_supports_mixed_zone_kinds(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)

    repository.replace_inventory(
        event_id,
        [
            ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=3),
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=2,
                seats=("1", "2"),
            ),
        ],
    )

    zones = repository.list_zones(event_id)
    assert [(zone.kind, zone.available) for zone in zones] == [
        ("GENERAL", 3),
        ("NUMBERED", None),
    ]


@pytest.mark.parametrize(
    ("zones", "message"),
    [
        ([], "at least one zone"),
        (
            [
                ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=2),
                ZoneDraft(code="G", name="Otra", kind=ZoneKind.GENERAL, capacity=2),
            ],
            "duplicate zone code",
        ),
        (
            [
                ZoneDraft(
                    code="G",
                    name="General",
                    kind=ZoneKind.GENERAL,
                    capacity=2,
                    seats=("1",),
                )
            ],
            "must not define seats",
        ),
        (
            [
                ZoneDraft(
                    code="N",
                    name="Numerada",
                    kind=ZoneKind.NUMBERED,
                    capacity=2,
                    seats=("1",),
                )
            ],
            "must have exactly 2 seats",
        ),
        (
            [
                ZoneDraft(
                    code="N",
                    name="Numerada",
                    kind=ZoneKind.NUMBERED,
                    capacity=2,
                    seats=("1", "1"),
                )
            ],
            "duplicate seat code",
        ),
        (
            [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=0)],
            "capacity must be >= 1",
        ),
    ],
)
def test_replace_inventory_rejects_invalid_inventory(db_session, zones, message):
    repository = SqlAlchemyInventoryRepository(db_session)

    with pytest.raises(InventoryValidationError, match=message):
        repository.replace_inventory(uuid4(), zones)


def test_replace_inventory_can_replace_without_reservations(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)
    repository.replace_inventory(
        event_id,
        [ZoneDraft(code="OLD", name="Old", kind=ZoneKind.GENERAL, capacity=1)],
    )

    repository.replace_inventory(
        event_id,
        [ZoneDraft(code="NEW", name="New", kind=ZoneKind.GENERAL, capacity=2)],
    )

    zones = repository.list_zones(event_id)
    assert [(zone.code, zone.available) for zone in zones] == [("NEW", 2)]


def test_replace_inventory_is_rejected_after_reservations_exist(db_session):
    event_id = uuid4()
    customer_id = uuid4()
    now = datetime.now(UTC)
    repository = SqlAlchemyInventoryRepository(db_session)
    repository.replace_inventory(
        event_id,
        [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=2)],
    )
    db_session.add(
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
    db_session.commit()

    with pytest.raises(InventoryValidationError, match="after reservations"):
        repository.replace_inventory(
            event_id,
            [ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=3)],
        )


def test_replace_inventory_inserts_numbered_seats_in_batches(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)

    repository.replace_inventory(
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=5,
                seats=("5", "4", "3", "2", "1"),
            )
        ],
        seat_batch_size=2,
    )

    seats = repository.list_seats(event_id)
    assert [seat.code for seat in seats] == ["1", "2", "3", "4", "5"]
    assert {seat.status for seat in seats} == {SeatStatus.AVAILABLE.value}


def test_list_zones_with_seat_counts_includes_general_with_zero_seats(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)
    repository.replace_inventory(
        event_id,
        [
            ZoneDraft(code="G", name="General", kind=ZoneKind.GENERAL, capacity=3),
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=2,
                seats=("1", "2"),
            ),
        ],
    )

    rows = repository.list_zones_with_seat_counts(event_id)

    assert [(zone.code, seat_count) for zone, seat_count in rows] == [
        ("G", 0),
        ("N", 2),
    ]


def test_list_available_seats_filters_by_status(db_session):
    event_id = uuid4()
    repository = SqlAlchemyInventoryRepository(db_session)
    repository.replace_inventory(
        event_id,
        [
            ZoneDraft(
                code="N",
                name="Numerada",
                kind=ZoneKind.NUMBERED,
                capacity=3,
                seats=("1", "2", "3"),
            )
        ],
    )
    seats = {seat.code: seat for seat in repository.list_seats(event_id)}
    seats["2"].status = SeatStatus.SOLD.value
    db_session.commit()

    available = repository.list_available_seats(event_id)

    assert [seat.code for seat in available] == ["1", "3"]
