from datetime import UTC, datetime
from uuid import uuid4

from app.core.idempotency import (
    canonical_request_hash,
    canonical_request_json,
    canonical_request_payload,
    rehydrate_idempotent_response,
    terminal_error_body,
)
from app.domain.idempotency import (
    PURCHASE_TERMINAL_RESULTS,
    RESERVATION_TERMINAL_RESULTS,
    RESULT_RESPONSE_STATUS,
    IdempotencyOperation,
    IdempotencyRecord,
    IdempotencyResult,
)
from app.schemas.reservation import ReservationCreate


def reservation_payload() -> dict:
    return {
        "eventId": uuid4(),
        "selections": [{"zoneCode": "G", "quantity": 2}],
    }


def test_hash_is_sha256_hexadecimal() -> None:
    digest = canonical_request_hash(reservation_payload())

    assert len(digest) == 64
    assert set(digest) <= set("0123456789abcdef")


def test_hash_is_stable_across_key_order() -> None:
    event_id = uuid4()
    first = {
        "eventId": event_id,
        "selections": [{"zoneCode": "G", "quantity": 2}],
    }
    second = {
        "selections": [{"quantity": 2, "zoneCode": "G"}],
        "eventId": event_id,
    }

    assert canonical_request_hash(first) == canonical_request_hash(second)


def test_hash_is_stable_between_model_and_mapping() -> None:
    event_id = uuid4()
    model = ReservationCreate.model_validate(
        {
            "eventId": event_id,
            "selections": [{"zoneCode": "N", "seatCodes": ["N-1", "N-2"]}],
        }
    )
    mapping = {
        "eventId": event_id,
        "selections": [{"seatCodes": ["N-1", "N-2"], "zoneCode": "N"}],
    }

    assert canonical_request_hash(model) == canonical_request_hash(mapping)


def test_hash_treats_missing_and_null_optional_fields_as_equivalent() -> None:
    event_id = uuid4()
    without_null = {
        "eventId": event_id,
        "selections": [{"zoneCode": "N", "seatCodes": ["N-1"]}],
    }
    with_null = {
        "eventId": event_id,
        "selections": [{"zoneCode": "N", "seatCodes": ["N-1"], "quantity": None}],
    }

    assert canonical_request_hash(without_null) == canonical_request_hash(with_null)


def test_correlation_id_is_excluded_from_hash() -> None:
    event_id = uuid4()
    without_correlation = {
        "eventId": event_id,
        "selections": [{"zoneCode": "G", "quantity": 1}],
    }
    with_correlation = {
        **without_correlation,
        "correlationId": "current-correlation",
        "correlation_id": "current-correlation",
    }

    assert canonical_request_hash(without_correlation) == canonical_request_hash(
        with_correlation
    )
    assert "correlationId" not in canonical_request_payload(with_correlation)


def test_hash_changes_with_request_content() -> None:
    event_id = uuid4()
    first = {
        "eventId": event_id,
        "selections": [{"zoneCode": "G", "quantity": 1}],
    }
    second = {
        "eventId": event_id,
        "selections": [{"zoneCode": "G", "quantity": 2}],
    }
    third = {
        "eventId": uuid4(),
        "selections": [{"zoneCode": "G", "quantity": 1}],
    }

    assert canonical_request_hash(first) != canonical_request_hash(second)
    assert canonical_request_hash(first) != canonical_request_hash(third)


def test_canonical_json_uses_aliases_and_compact_serialization() -> None:
    event_id = uuid4()
    canonical = canonical_request_json(
        {
            "eventId": event_id,
            "selections": [{"zoneCode": "N", "seatCodes": ["N-1"]}],
        }
    )

    assert " " not in canonical
    assert '"eventId"' in canonical
    assert '"seatCodes"' in canonical


def test_result_status_mapping_matches_contract() -> None:
    assert RESULT_RESPONSE_STATUS[IdempotencyResult.RESERVATION_CREATED] == 201
    assert RESULT_RESPONSE_STATUS[IdempotencyResult.PURCHASE_CONFIRMED] == 201
    assert RESULT_RESPONSE_STATUS[IdempotencyResult.PAYMENT_DECLINED] == 409
    assert RESULT_RESPONSE_STATUS[IdempotencyResult.RESERVATION_EXPIRED] == 409
    assert RESULT_RESPONSE_STATUS[IdempotencyResult.RESERVATION_NOT_HELD] == 409


def test_terminal_result_sets_are_separated() -> None:
    assert RESERVATION_TERMINAL_RESULTS == {IdempotencyResult.RESERVATION_CREATED}
    assert PURCHASE_TERMINAL_RESULTS == {
        IdempotencyResult.PURCHASE_CONFIRMED,
        IdempotencyResult.PAYMENT_DECLINED,
        IdempotencyResult.RESERVATION_EXPIRED,
        IdempotencyResult.RESERVATION_NOT_HELD,
    }


def test_terminal_error_body_contains_current_correlation_id() -> None:
    body = terminal_error_body(
        code="PAYMENT_DECLINED",
        message="Payment declined",
        correlation_id="current-correlation",
        details={"reason": "simulated"},
    )

    assert body == {
        "code": "PAYMENT_DECLINED",
        "message": "Payment declined",
        "correlationId": "current-correlation",
        "details": {"reason": "simulated"},
    }


def test_replays_terminal_error_with_current_correlation_id() -> None:
    record = IdempotencyRecord(
        id=uuid4(),
        operation=IdempotencyOperation.PURCHASE_CREATE,
        customer_id=uuid4(),
        key="purchase-key",
        request_hash="a" * 64,
        result=IdempotencyResult.PAYMENT_DECLINED,
        response_status=409,
        response_body={
            "code": "PAYMENT_DECLINED",
            "message": "Payment declined",
            "correlationId": "old-correlation",
        },
        created_at=datetime.now(UTC),
    )

    response = rehydrate_idempotent_response(
        record, correlation_id="current-correlation"
    )

    assert response.status_code == 409
    assert response.body["correlationId"] == "current-correlation"
    assert record.response_body["correlationId"] == "old-correlation"


def test_replays_success_without_adding_correlation_id() -> None:
    reservation_id = uuid4()
    record = IdempotencyRecord(
        id=uuid4(),
        operation=IdempotencyOperation.RESERVATION_CREATE,
        customer_id=uuid4(),
        key="reservation-key",
        request_hash="b" * 64,
        result=IdempotencyResult.RESERVATION_CREATED,
        response_status=201,
        response_body={"id": str(reservation_id), "status": "HELD"},
        created_at=datetime.now(UTC),
    )

    response = rehydrate_idempotent_response(
        record, correlation_id="current-correlation"
    )

    assert response.status_code == 201
    assert response.body == {"id": str(reservation_id), "status": "HELD"}
    assert "correlationId" not in response.body
