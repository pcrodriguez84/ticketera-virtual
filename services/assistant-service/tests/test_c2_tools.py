from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
import yaml

from app.tools.context import ToolContext, ToolError
from app.tools.models import Event
from app.tools.reads import CatalogReads, SalesReads
from app.tools.registration import (
    Dependencies,
    Registry,
    recommendation_handler,
    register_tools,
)

FIXTURES = yaml.safe_load(
    (
        Path(__file__).resolve().parents[3] / "docs/api/assistant-tools/fixtures.yaml"
    ).read_text()
)
CASES = {case["call"]["name"]: case for case in FIXTURES["tools"]}
SUBJECT = UUID(CASES["get_my_history"]["result"]["items"][0]["customerId"])
CTX = ToolContext(SUBJECT, frozenset({"CUSTOMER"}), "test-session", "demo-14")


def registry(request, **overrides):
    transport = httpx.MockTransport(request)

    class DetailDouble:
        def __init__(self, client, cid):
            self.client, self.cid = client, cid

        def published(self, event_id):
            response = self.client.get(
                f"/v1/events/{event_id}", headers={"X-Correlation-ID": self.cid}
            )
            response.raise_for_status()
            return Event.model_validate_json(response.content)

    def recommend(query, prefs, limit, subject, token, cid):
        assert (query, prefs, limit) == ("Quiero salir el sábado", ["jazz"], 2)
        assert (subject, token, cid) == (SUBJECT, CTX.bearer, CTX.correlationId)
        result = CASES["get_recommendations"]["result"]
        item = result["items"][0]
        return result | {"items": [item | {"eventId": UUID(item["eventId"])}]}

    deps = Dependencies(
        CatalogReads(
            httpx.Client(base_url="http://event.test", transport=transport),
            DetailDouble,
        ),
        SalesReads(httpx.Client(base_url="http://sales.test", transport=transport)),
        recommendation_handler(recommend),
    )
    result = Registry()
    register_tools(result, replace(deps, **overrides))
    return result


@pytest.mark.parametrize("name", CASES)
def test_fixture_exchange(name):
    case = CASES[name]
    seen = []

    def respond(req):
        seen.append(req)
        return httpx.Response(200, json=case["result"])

    proposals = []

    def prepare(args, ctx):
        proposals.append((args, ctx))
        return case["result"]

    result = registry(
        respond, prepare_purchase=prepare, prepare_reservation=prepare
    ).invoke(case["call"], CTX)
    assert result == case["result"]
    if name in ("get_recommendations", "prepare_purchase", "prepare_reservation"):
        assert not seen
        assert proposals == (
            [(case["call"]["args"], CTX)] if name.startswith("prepare") else []
        )
    else:
        (req,) = seen
        event_id = CASES["get_event"]["call"]["args"]["eventId"]
        urls = {
            "list_events": "http://event.test/v1/events?page=1&pageSize=20",
            "get_event": f"http://event.test/v1/events/{event_id}",
            "get_availability": f"http://sales.test/v1/events/{event_id}/availability",
            "get_my_history": "http://sales.test/v1/purchases?limit=20",
        }
        assert req.method == "GET" and str(req.url) == urls[name]
        assert req.headers["X-Correlation-ID"] == CTX.correlationId
        assert req.headers.get("Authorization") == (
            f"Bearer {CTX.bearer}" if name == "get_my_history" else None
        )


def test_list_events_accepts_explicit_null_optional_fields():
    page = CASES["list_events"]["result"]
    item = page["items"][0]
    nullable = item | {
        "description": None,
        "venue": item["venue"] | {"address": None},
    }
    response = page | {"items": [nullable, *page["items"][1:]]}

    result = registry(lambda req: httpx.Response(200, json=response)).invoke(
        CASES["list_events"]["call"], CTX
    )

    assert result["items"][0]["description"] is None
    assert result["items"][0]["venue"]["address"] is None


@pytest.mark.parametrize(
    "call",
    FIXTURES["invalidCalls"]
    + [
        {"name": "list_events", "args": {"pageSize": True}},
        {"name": "get_event", "args": {"eventId": "../internal"}},
        {"name": "get_my_history", "args": {}, "ctx": {}},
        {"name": "get_recommendations", "args": {"query": "q", "bearer": "override"}},
    ],
)
def test_invalid_calls_do_not_dispatch(call):
    reg = registry(lambda req: pytest.fail("unexpected HTTP call"))
    with pytest.raises(ToolError) as error:
        reg.invoke(call, CTX)
    assert error.value.status == 422
    assert error.value.body["correlationId"] == CTX.correlationId


def test_registration_closed_and_no_synthetic_drafts():
    reg = registry(lambda req: pytest.fail())
    for name in ("confirmAction", "get_my_history"):
        with pytest.raises(ValueError):
            reg.register(name, lambda *_: {})
    for name in ("prepare_reservation", "prepare_purchase"):
        with pytest.raises(ToolError) as error:
            reg.invoke(CASES[name]["call"], CTX)
        assert error.value.status == 503


def test_prepare_rejects_changed_selection():
    case = CASES["prepare_reservation"]
    changed = case["result"] | {"selections": [{"zoneCode": "PISTA", "quantity": 2}]}
    reg = registry(lambda req: pytest.fail(), prepare_reservation=lambda *_: changed)
    with pytest.raises(ToolError) as error:
        reg.invoke(case["call"], CTX)
    assert error.value.status == 503
    assert "actionId" not in error.value.body


@pytest.mark.parametrize(
    "ctx,status", [(replace(CTX, bearer=""), 401), (replace(CTX, roles={"ADMIN"}), 403)]
)
def test_context_before_dispatch(ctx, status):
    with pytest.raises(ToolError) as error:
        registry(lambda req: pytest.fail()).invoke(CASES["get_my_history"]["call"], ctx)
    assert error.value.status == status


@pytest.mark.parametrize(
    "status,expected",
    [
        (401, 401),
        (403, 403),
        (422, 422),
        (500, 503),
        (504, 504),
        (307, 503),
        (200, 503),
    ],
)
def test_correlated_upstream_failures(status, expected):
    seen = []

    def respond(req):
        seen.append(req.url.host)
        return httpx.Response(
            status, headers={"Location": "https://untrusted.test"}, text="PRIVATE"
        )

    with pytest.raises(ToolError) as error:
        registry(respond).invoke(CASES["get_my_history"]["call"], CTX)
    assert seen == ["sales.test"]
    assert error.value.status == expected
    assert error.value.body["correlationId"] == CTX.correlationId
    assert "PRIVATE" not in str(error.value.body)


def test_history_cursor_forwarded_and_foreign_data_discarded():
    page = CASES["get_my_history"]["result"]

    def respond(req):
        assert req.url.params["cursor"] == "opaque+/"
        return httpx.Response(200, json=page)

    with pytest.raises(ToolError) as error:
        registry(respond).invoke(
            {"name": "get_my_history", "args": {"cursor": "opaque+/"}},
            replace(CTX, subject=uuid4()),
        )
    assert error.value.status == 503
    assert str(SUBJECT) not in str(error.value.body)


def test_nonpublic_event_and_timeout_are_not_empty_results():
    page = CASES["list_events"]["result"]

    def respond(req):
        return httpx.Response(
            200, json=page | {"items": [page["items"][0] | {"status": "DRAFT"}]}
        )

    def timeout(req):
        raise httpx.ReadTimeout("PRIVATE")

    for callback, status in ((respond, 503), (timeout, 504)):
        with pytest.raises(ToolError) as error:
            registry(callback).invoke(CASES["list_events"]["call"], CTX)
        assert error.value.status == status
        assert error.value.body["correlationId"] == CTX.correlationId
