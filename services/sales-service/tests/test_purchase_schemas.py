from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.purchase import PurchaseStatus
from app.schemas.purchase import Purchase, PurchaseCreate, Ticket


def test_accepts_purchase_create_with_contract_alias() -> None:
    reservation_id = uuid4()

    purchase = PurchaseCreate.model_validate({"reservationId": reservation_id})

    assert purchase.reservation_id == reservation_id


def test_purchase_create_requires_reservation_id() -> None:
    with pytest.raises(ValidationError):
        PurchaseCreate.model_validate({})


def test_purchase_create_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        PurchaseCreate.model_validate(
            {"reservationId": uuid4(), "paymentApproved": True}
        )


def test_ticket_seat_code_is_optional() -> None:
    ticket = Ticket.model_validate({"id": uuid4(), "eventId": uuid4(), "zoneCode": "G"})

    assert ticket.seat_code is None
    assert ticket.model_dump(mode="json", by_alias=True, exclude_none=True) == {
        "id": str(ticket.id),
        "eventId": str(ticket.event_id),
        "zoneCode": "G",
    }


def test_purchase_response_uses_contract_aliases() -> None:
    purchase = Purchase.model_validate(
        {
            "id": uuid4(),
            "reservationId": uuid4(),
            "customerId": uuid4(),
            "status": PurchaseStatus.CONFIRMED,
            "createdAt": "2026-12-06T12:00:00Z",
            "tickets": [
                {
                    "id": uuid4(),
                    "eventId": uuid4(),
                    "zoneCode": "N",
                    "seatCode": "N-1",
                }
            ],
        }
    )

    body = purchase.model_dump(mode="json", by_alias=True)

    assert body["status"] == "CONFIRMED"
    assert set(body) == {
        "id",
        "reservationId",
        "customerId",
        "status",
        "createdAt",
        "tickets",
    }
    assert body["tickets"][0]["seatCode"] == "N-1"


def test_purchase_response_rejects_non_confirmed_status() -> None:
    with pytest.raises(ValidationError):
        Purchase.model_validate(
            {
                "id": uuid4(),
                "reservationId": uuid4(),
                "customerId": uuid4(),
                "status": "DECLINED",
                "createdAt": "2026-12-06T12:00:00Z",
                "tickets": [],
            }
        )
