from types import SimpleNamespace

import httpx
import pytest
from app.tools.errors import ToolError
from app.tools.http_clients import Catalog, History, ReadClient
from app.tools.registration import register_tools
from jsonschema import ValidationError


class Registry:
    def __init__(self, contracts):
        self.handlers, self.contracts = {}, contracts

    def register(self, name, handler):
        assert name not in self.handlers
        self.handlers[name] = handler

    def invoke(self, call, ctx):
        self.contracts.call(call)
        return self.handlers[call["name"]](call["args"], ctx)


def test_seven_handlers_contracts_and_no_confirmation(contracts, fixtures, ctx):
    examples = {v["call"]["name"]: v["result"] for v in fixtures["tools"]}
    deps = SimpleNamespace(
        contracts=contracts,
        catalog=SimpleNamespace(
            list=lambda a, c: examples["list_events"],
            detail=lambda a, c: examples["get_event"],
        ),
        history=SimpleNamespace(
            page=lambda a, c: examples["get_my_history"],
            availability=lambda a, c: examples["get_availability"],
        ),
        recommend=lambda a, c: examples["get_recommendations"],
        preparations=SimpleNamespace(
            reservation=lambda a, c: examples["prepare_reservation"],
            purchase=lambda a, c: examples["prepare_purchase"],
        ),
    )
    registry = Registry(contracts)
    register_tools(registry, deps)
    assert set(registry.handlers) == set(contracts.names)
    assert "confirmAction" not in registry.handlers
    for example in fixtures["tools"]:
        assert registry.invoke(example["call"], ctx) == example["result"]
    for call in fixtures["invalidCalls"]:
        with pytest.raises(ValidationError):
            registry.invoke(call, ctx)
    with pytest.raises(ToolError) as error:
        registry.handlers["get_my_history"]({"customerId": str(ctx.subject)}, ctx)
    assert error.value.status == 422
    ctx.roles = {"ADMIN"}
    with pytest.raises(ToolError):
        registry.handlers["list_events"]({}, ctx)


@pytest.mark.parametrize(
    "service,schema,path",
    [
        ("events", "EventList", "/v1/events"),
        ("sales", "PurchasePage", "/v1/purchases"),
    ],
)
def test_http_adapters(contracts, fixtures, ctx, service, schema, path):
    index = 0 if service == "events" else 3

    def respond(request):
        assert request.headers["X-Correlation-ID"] == ctx.correlationId
        assert ("Authorization" in request.headers) == (service == "sales")
        return httpx.Response(200, json=fixtures["tools"][index]["result"])

    with httpx.Client(
        base_url="https://peer.test", transport=httpx.MockTransport(respond)
    ) as client:
        reader = ReadClient(client, contracts, service)
        adapter = Catalog(reader) if service == "events" else History(reader)
        result = adapter.list({}, ctx) if service == "events" else adapter.page({}, ctx)
        assert result == fixtures["tools"][index]["result"]


@pytest.mark.parametrize("mode", ["timeout", "invalid", "503", "401"])
def test_http_errors_are_not_empty(contracts, ctx, mode):
    def respond(request):
        if mode == "timeout":
            raise httpx.ReadTimeout("test")
        return httpx.Response(int(mode) if mode.isdigit() else 200, json={})

    with httpx.Client(
        base_url="https://peer.test", transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(ToolError) as error:
            History(ReadClient(client, contracts, "sales")).page({}, ctx)
    assert error.value.body(ctx.correlationId)["correlationId"] == "test-c"
    assert error.value.status == (401 if mode == "401" else 503)
