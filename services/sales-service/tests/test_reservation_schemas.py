from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.reservation import ReservationStatus
from app.schemas.reservation import Reservation, ReservationCreate


def payload(*selections: dict) -> dict:
    return {"eventId": uuid4(), "selections": list(selections)}


def test_accepts_general_selection() -> None:
    event_id = uuid4()

    reservation = ReservationCreate.model_validate(
        {
            "eventId": event_id,
            "selections": [{"zoneCode": "G", "quantity": 2}],
        }
    )

    assert reservation.event_id == event_id
    assert reservation.selections[0].zone_code == "G"
    assert reservation.selections[0].quantity == 2
    assert reservation.selections[0].seat_codes is None


def test_accepts_numbered_selection() -> None:
    reservation = ReservationCreate.model_validate(
        payload({"zoneCode": "N", "seatCodes": ["N-1", "N-2"]})
    )

    selection = reservation.selections[0]
    assert selection.zone_code == "N"
    assert selection.quantity is None
    assert selection.seat_codes == ["N-1", "N-2"]


def test_accepts_mixed_general_and_numbered_selections() -> None:
    reservation = ReservationCreate.model_validate(
        payload(
            {"zoneCode": "G", "quantity": 2},
            {"zoneCode": "N", "seatCodes": ["N-1"]},
        )
    )

    assert [selection.zone_code for selection in reservation.selections] == ["G", "N"]


def test_requires_event_id() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(
            {"selections": [{"zoneCode": "G", "quantity": 1}]}
        )


def test_requires_at_least_one_selection() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate({"eventId": uuid4(), "selections": []})


def test_rejects_selection_with_quantity_and_seat_codes() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(
            payload({"zoneCode": "G", "quantity": 1, "seatCodes": ["1"]})
        )


def test_rejects_selection_without_quantity_or_seat_codes() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(payload({"zoneCode": "G"}))


def test_rejects_non_positive_quantity() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(payload({"zoneCode": "G", "quantity": 0}))


def test_rejects_empty_seat_codes() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(payload({"zoneCode": "N", "seatCodes": []}))


def test_rejects_duplicate_seat_codes_within_selection() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(
            payload({"zoneCode": "N", "seatCodes": ["N-1", "N-1"]})
        )


def test_rejects_duplicate_zone_codes() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(
            payload(
                {"zoneCode": "G", "quantity": 1},
                {"zoneCode": "G", "quantity": 2},
            )
        )


def test_rejects_duplicate_seat_codes_across_selections() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(
            payload(
                {"zoneCode": "A", "seatCodes": ["1"]},
                {"zoneCode": "B", "seatCodes": ["1"]},
            )
        )


def test_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ReservationCreate.model_validate(
            {
                "eventId": uuid4(),
                "selections": [{"zoneCode": "G", "quantity": 1}],
                "correlationId": "ignored",
            }
        )


def test_response_uses_contract_aliases() -> None:
    selection = {"zoneCode": "G", "quantity": 1}
    reservation = Reservation.model_validate(
        {
            "id": uuid4(),
            "eventId": uuid4(),
            "customerId": uuid4(),
            "status": ReservationStatus.HELD,
            "expiresAt": "2026-12-06T12:00:00Z",
            "selections": [selection],
        }
    )

    body = reservation.model_dump(mode="json", by_alias=True)

    assert set(body) == {
        "id",
        "eventId",
        "customerId",
        "status",
        "expiresAt",
        "selections",
    }
    assert body["status"] == "HELD"
    assert body["selections"][0]["zoneCode"] == "G"
