import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event, Lock
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from app.actions.models import actions
from app.actions.preparations import Preparations
from app.actions.repository import ActionRepository
from app.actions.router import create_router
from app.actions.sales_client import SalesWriter
from app.actions.service import Confirmations
from app.tools.errors import ToolError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update


def setup(repository, fixtures):
    event = deepcopy(fixtures["tools"][1]["result"])
    event["startsAt"] = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    availability = deepcopy(fixtures["tools"][2]["result"])
    prep = Preparations(
        repository,
        SimpleNamespace(detail=lambda *a: event),
        SimpleNamespace(availability=lambda *a: availability),
    )
    return prep, event, availability


def test_prepare_no_writes_and_selection_validation(repository, fixtures, ctx):
    prep, _event, availability = setup(repository, fixtures)
    args = deepcopy(fixtures["tools"][5]["call"]["args"])
    draft = prep.reservation(args, ctx)
    stored = repository.get(draft["actionId"], ctx.subject)
    assert stored["state"] == "PREPARED" and stored["receipt"] is None
    assert stored["sales_key"] and stored["body"]
    assert prep.reservation(args, ctx)["actionId"] != draft["actionId"]
    args["selections"][0]["quantity"] = 500
    with pytest.raises(ToolError):
        prep.reservation(args, ctx)
    availability["zones"] = [
        {
            "code": "N",
            "kind": "NUMBERED",
            "available": 2,
            "capacity": 2,
            "availableSeats": ["A1", "A2"],
        }
    ]
    args["selections"] = [{"zoneCode": "N", "seatCodes": ["A1"]}]
    assert prep.reservation(args, ctx)["selections"] == args["selections"]
    args["selections"][0]["seatCodes"] = ["A1", "A1"]
    with pytest.raises(ToolError):
        prep.reservation(args, ctx)


def test_lost_response_restart_and_expired_replay(repository, fixtures, contracts, ctx):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    calls = []
    receipt = fixtures["bodies"][4]["value"]

    def respond(request):
        calls.append((request.content, request.headers["Idempotency-Key"]))
        if len(calls) == 1:
            raise httpx.ReadTimeout("commit completed, response lost")
        return httpx.Response(201, json=receipt)

    with httpx.Client(
        base_url="https://sales.test", transport=httpx.MockTransport(respond)
    ) as client:
        writer = SalesWriter(client, contracts)
        service = Confirmations(repository, prep, writer)
        with pytest.raises(ToolError) as error:
            service.confirm(draft["actionId"], ctx)
        assert error.value.code == "RESULT_UNKNOWN"
        with repository.engine.begin() as conn:
            conn.execute(
                update(actions).values(expires_at=datetime.now(UTC) - timedelta(days=1))
            )
        restarted = Confirmations(ActionRepository(repository.engine), prep, writer)
        assert restarted.confirm(draft["actionId"], ctx) == receipt
        assert restarted.confirm(draft["actionId"], ctx) == receipt
        assert len(calls) == 2 and calls[0] == calls[1]


def test_subject_expiry_conditions_and_concurrent_claim(repository, fixtures, ctx):
    prep, event, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    writer = SimpleNamespace(send=lambda *a: pytest.fail("must not dispatch"))
    service = Confirmations(repository, prep, writer)
    stranger = SimpleNamespace(**{**vars(ctx), "subject": str(uuid4())})
    with pytest.raises(ToolError) as error:
        service.confirm(draft["actionId"], stranger)
    assert error.value.status == 404
    barrier = Barrier(2)

    def claim():
        barrier.wait()
        try:
            return repository.claim(draft["actionId"], ctx.subject)[1]
        except ToolError as exc:
            return exc.status

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: claim(), range(2)))
    assert results.count(504) == 1
    token = next(value for value in results if value != 504)
    repository.finish(draft["actionId"], token, "PREPARED")
    event["title"] = "changed"
    with pytest.raises(ToolError) as error:
        service.confirm(draft["actionId"], ctx)
    assert error.value.status == 409
    new = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    with repository.engine.begin() as conn:
        conn.execute(
            update(actions)
            .where(actions.c.id == new["actionId"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    with pytest.raises(ToolError) as error:
        service.confirm(new["actionId"], ctx)
    assert error.value.status == 410


def test_purchase_second_draft_and_terminal_rejection(repository, fixtures, ctx):
    prep, _, _ = setup(repository, fixtures)
    args = fixtures["tools"][5]["call"]["args"]
    reserve = prep.reservation(args, ctx)
    receipt = deepcopy(fixtures["bodies"][4]["value"])
    receipt["expiresAt"] = (datetime.now(UTC) + timedelta(minutes=2)).isoformat()
    service = Confirmations(
        repository, prep, SimpleNamespace(send=lambda *a: (200, receipt))
    )
    service.confirm(reserve["actionId"], ctx)
    prep.history.availability = lambda *a: pytest.fail(
        "held seats must not be checked as free"
    )
    purchase = prep.purchase({"reservationId": receipt["id"]}, ctx)
    assert purchase["actionId"] != reserve["actionId"]
    assert purchase["expiresAt"] == receipt["expiresAt"]
    first = repository.get(reserve["actionId"], ctx.subject)
    second = repository.get(purchase["actionId"], ctx.subject)
    assert first["sales_key"] != second["sales_key"]
    declined = {
        "code": "PAYMENT_DECLINED",
        "message": "Rechazado",
        "correlationId": "old",
    }
    service.writer = SimpleNamespace(send=lambda *a: (409, declined))
    for _ in range(2):
        with pytest.raises(ToolError) as error:
            service.confirm(purchase["actionId"], ctx)
        assert error.value.code == "PAYMENT_DECLINED"
    assert repository.get(purchase["actionId"], ctx.subject)["state"] == "REJECTED"
    with pytest.raises(ToolError):
        prep.purchase({"reservationId": str(uuid4())}, ctx)


@pytest.mark.parametrize(
    "body",
    [
        {"confirmed": False},
        {"confirmed": 1},
        {"confirmed": True, "reservationId": "extra"},
    ],
)
def test_confirmation_strict_body(body, ctx):
    app = FastAPI()
    app.include_router(
        create_router(SimpleNamespace(confirm=lambda *a: pytest.fail()), lambda: ctx)
    )
    response = TestClient(app).post(
        f"/v1/assistant/actions/{uuid4()}/confirm", json=body
    )
    assert response.status_code == 422


def test_concurrent_confirmation_only_one_dispatch(repository, fixtures, ctx):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    entered, release = Event(), Event()
    calls = []
    receipt = fixtures["bodies"][4]["value"]

    def send(*args):
        calls.append(args)
        entered.set()
        assert release.wait(5)
        return 200, receipt

    service = Confirmations(repository, prep, SimpleNamespace(send=send))
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(service.confirm, draft["actionId"], ctx)
        assert entered.wait(5)
        try:
            with pytest.raises(ToolError) as error:
                Confirmations(
                    ActionRepository(repository.engine), prep, service.writer
                ).confirm(draft["actionId"], ctx)
            assert error.value.code == "RESULT_UNKNOWN"
        finally:
            release.set()
        assert first.result() == receipt
    assert service.confirm(draft["actionId"], ctx) == receipt
    assert len(calls) == 1


def test_crash_after_intent_before_post_replays_after_expiry(repository, fixtures, ctx):
    prep, event, availability = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    _, claim = repository.claim(draft["actionId"], ctx.subject)
    repository.dispatch(draft["actionId"], claim)
    with repository.engine.begin() as conn:
        conn.execute(
            update(actions)
            .where(actions.c.id == draft["actionId"])
            .values(
                lease_until=datetime.now(UTC) - timedelta(seconds=1),
                expires_at=datetime.now(UTC) - timedelta(seconds=1),
            )
        )
    availability["zones"][0]["available"] = 0
    event["title"] = "changed after intent"
    receipt = fixtures["bodies"][4]["value"]
    restarted = Confirmations(
        ActionRepository(repository.engine),
        prep,
        SimpleNamespace(send=lambda *a: (200, receipt)),
    )
    assert restarted.confirm(draft["actionId"], ctx) == receipt


def test_expiry_while_revalidating_never_dispatches(repository, fixtures, ctx):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    original = prep.conditions

    def conditions(*args):
        result = original(*args)
        with repository.engine.begin() as conn:
            conn.execute(
                update(actions)
                .where(actions.c.id == draft["actionId"])
                .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
        return result

    prep.conditions = conditions
    service = Confirmations(
        repository,
        prep,
        SimpleNamespace(send=lambda *a: pytest.fail("expired dispatch")),
    )
    with pytest.raises(ToolError) as error:
        service.confirm(draft["actionId"], ctx)
    assert error.value.status == 410


def test_numbered_codes_cannot_repeat_across_zones(repository, fixtures, ctx):
    prep, _, availability = setup(repository, fixtures)
    availability["zones"] = [
        {
            "code": code,
            "kind": "NUMBERED",
            "available": 1,
            "capacity": 1,
            "availableSeats": ["A1"],
        }
        for code in ("LEFT", "RIGHT")
    ]
    args = {
        "eventId": fixtures["tools"][1]["result"]["id"],
        "selections": [
            {"zoneCode": code, "seatCodes": ["A1"]} for code in ("LEFT", "RIGHT")
        ],
    }
    with pytest.raises(ToolError) as error:
        prep.reservation(args, ctx)
    assert error.value.code == "CONDITIONS_CHANGED"
    with repository.engine.connect() as conn:
        assert not conn.execute(actions.select()).first()


def test_uuid_canonicalization_and_immutable_legacy_body(
    repository, fixtures, contracts, ctx
):
    prep, event, availability = setup(repository, fixtures)
    event_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    event["id"] = availability["eventId"] = event_id
    args = {**fixtures["tools"][5]["call"]["args"], "eventId": event_id.upper()}
    draft = prep.reservation(args, ctx)
    assert draft["eventId"] == event_id
    # Simulate an already persisted pre-correction body: never rewrite it on replay.
    legacy_body = json.dumps(args)
    with repository.engine.begin() as conn:
        conn.execute(
            update(actions)
            .where(actions.c.id == draft["actionId"])
            .values(body=legacy_body, draft={**draft, "eventId": event_id.upper()})
        )
    before = repository.get(draft["actionId"], ctx.subject)
    receipt = {
        **fixtures["bodies"][4]["value"],
        "eventId": event_id,
        "id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "expiresAt": (datetime.now(UTC) + timedelta(minutes=3)).isoformat(),
    }
    sent = []

    def respond(request):
        sent.append((request.content, request.headers["Idempotency-Key"]))
        return httpx.Response(201, json=receipt)

    with httpx.Client(
        base_url="https://sales.test", transport=httpx.MockTransport(respond)
    ) as client:
        service = Confirmations(repository, prep, SalesWriter(client, contracts))
        assert service.confirm(draft["actionId"], ctx) == receipt
    assert sent == [(legacy_body.encode(), before["sales_key"])]
    assert repository.get(draft["actionId"], ctx.subject)["body"] == legacy_body
    purchase = prep.purchase({"reservationId": receipt["id"].upper()}, ctx)
    assert purchase["reservationId"] == str(UUID(receipt["id"]))


def test_replay_rejection_does_not_hide_late_original_success(
    repository, fixtures, ctx
):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    entered, release = Event(), Event()
    receipt = fixtures["bodies"][4]["value"]
    calls = []
    lock = Lock()

    def send(action, context):
        with lock:
            calls.append((action["body"], action["sales_key"]))
            attempt = len(calls)
        if attempt == 1:
            entered.set()
            assert release.wait(10)
            return 200, receipt
        return 409, {
            "code": "INSUFFICIENT_CAPACITY",
            "message": "No stock",
            "correlationId": "test",
        }

    service = Confirmations(repository, prep, SimpleNamespace(send=send))
    with ThreadPoolExecutor(2) as pool:
        original = pool.submit(service.confirm, draft["actionId"], ctx)
        assert entered.wait(5)
        # Deterministic lease expiry while the original Sales attempt is still running.
        with repository.engine.begin() as conn:
            conn.execute(
                update(actions)
                .where(actions.c.id == draft["actionId"])
                .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
        try:
            with pytest.raises(ToolError) as error:
                service.confirm(draft["actionId"], ctx)
            assert error.value.code == "RESULT_UNKNOWN"
            assert repository.get(draft["actionId"], ctx.subject)["state"] == "UNKNOWN"
        finally:
            release.set()
        assert original.result() == receipt
    stored = repository.get(draft["actionId"], ctx.subject)
    assert stored["state"] == "SUCCEEDED" and stored["receipt"] == receipt
    assert stored["dispatch_count"] == 2 and calls[0] == calls[1]
    assert service.confirm(draft["actionId"], ctx) == receipt


def test_late_rejection_observes_already_settled_success(repository, fixtures, ctx):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    _, original_claim = repository.claim(draft["actionId"], ctx.subject)
    repository.dispatch(draft["actionId"], original_claim)
    with repository.engine.begin() as conn:
        conn.execute(
            update(actions).values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
        )
    _, replay_claim = repository.claim(draft["actionId"], ctx.subject)
    repository.dispatch(draft["actionId"], replay_claim)
    receipt = fixtures["bodies"][4]["value"]
    repository.settle(draft["actionId"], original_claim, 200, receipt)
    result = repository.settle(
        draft["actionId"],
        replay_claim,
        409,
        {"code": "INSUFFICIENT_CAPACITY", "message": "No stock"},
    )
    assert result["state"] == "SUCCEEDED" and result["receipt"] == receipt
    assert repository.finish(draft["actionId"], original_claim, "UNKNOWN") is False


def test_lost_claim_error_uses_durable_terminal_result(repository, fixtures, ctx):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    receipt = fixtures["bodies"][4]["value"]

    def send(action, context):
        repository.settle(action["id"], "old-claim", 200, receipt)
        raise ToolError(504, "RESULT_UNKNOWN", "Late transport error")

    assert (
        Confirmations(repository, prep, SimpleNamespace(send=send)).confirm(
            draft["actionId"], ctx
        )
        == receipt
    )


def test_reservation_rejection_is_terminal_only_for_the_single_known_attempt(
    repository, fixtures, ctx
):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    calls = []

    def send(action, context):
        calls.append(action["sales_key"])
        return 409, {
            "code": "INSUFFICIENT_CAPACITY",
            "message": "No stock",
            "correlationId": "c",
        }

    service = Confirmations(repository, prep, SimpleNamespace(send=send))
    for _ in range(2):
        with pytest.raises(ToolError) as error:
            service.confirm(draft["actionId"], ctx)
        assert error.value.code == "INSUFFICIENT_CAPACITY"
    assert len(calls) == 1
    assert repository.get(draft["actionId"], ctx.subject)["state"] == "REJECTED"


def test_unknown_reservation_rejection_can_recover_after_restart(
    repository, fixtures, ctx
):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    calls = []
    receipt = fixtures["bodies"][4]["value"]

    def send(action, context):
        calls.append((action["body"], action["sales_key"]))
        if len(calls) == 1:
            raise ToolError(504, "RESULT_UNKNOWN", "Timeout")
        if len(calls) == 2:
            return 409, {
                "code": "INSUFFICIENT_CAPACITY",
                "message": "No stock",
                "correlationId": "c",
            }
        return 200, receipt

    service = Confirmations(repository, prep, SimpleNamespace(send=send))
    for _ in range(2):
        with pytest.raises(ToolError) as error:
            service.confirm(draft["actionId"], ctx)
        assert error.value.code == "RESULT_UNKNOWN"
    assert repository.get(draft["actionId"], ctx.subject)["state"] == "UNKNOWN"
    restarted = Confirmations(ActionRepository(repository.engine), prep, service.writer)
    assert restarted.confirm(draft["actionId"], ctx) == receipt
    assert calls[0] == calls[1] == calls[2]


def test_terminal_rejection_cannot_be_overwritten(repository, fixtures, ctx):
    prep, _, _ = setup(repository, fixtures)
    draft = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    _, claim = repository.claim(draft["actionId"], ctx.subject)
    repository.dispatch(draft["actionId"], claim)
    rejected = repository.settle(
        draft["actionId"],
        claim,
        409,
        {"code": "INSUFFICIENT_CAPACITY", "message": "No stock", "correlationId": "c"},
    )
    late = repository.settle(
        draft["actionId"], "stale-claim", 200, fixtures["bodies"][4]["value"]
    )
    assert late == rejected and late["state"] == "REJECTED"


def test_legacy_purchase_uuid_comparison_keeps_original_bytes(fixtures, contracts, ctx):
    identifier = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    body = json.dumps({"reservationId": identifier.upper()})
    action = {
        "operation": "purchase",
        "body": body,
        "sales_key": str(uuid4()),
        "draft": {"reservationId": identifier.upper()},
    }
    purchase = {
        **fixtures["tools"][3]["result"]["items"][0],
        "reservationId": identifier,
    }
    calls = []

    def respond(request):
        calls.append(request.content)
        return httpx.Response(201, json=purchase)

    with httpx.Client(
        base_url="https://sales.test", transport=httpx.MockTransport(respond)
    ) as client:
        assert SalesWriter(client, contracts).send(action, ctx) == (200, purchase)
    assert calls == [body.encode()]
