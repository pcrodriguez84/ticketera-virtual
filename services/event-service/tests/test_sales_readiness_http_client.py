from time import time
from uuid import uuid4

import httpx
import pytest

from app.application.ports.service_token_provider import ServiceToken
from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.sales.readiness_http_client import HttpSalesReadinessClient


class StaticTokenProvider:
    def __init__(self, token="svc-token", exc: Exception | None = None):
        self.token = token
        self.exc = exc

    def get_token(self, correlation_id):
        if self.exc:
            raise self.exc
        return ServiceToken(self.token, int(time()) + 120)


def settings():
    return Settings(
        sales_base_url="http://sales.test",
        allow_insecure_internal_http=True,
        sales_readiness_timeout_seconds=0.5,
    )


def test_readiness_success_sends_headers():
    event_id = uuid4()
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers.get("authorization")
        seen["corr"] = request.headers.get("x-correlation-id")
        return httpx.Response(200, json={"eventId": str(event_id), "ready": True})

    client = HttpSalesReadinessClient(
        settings(), StaticTokenProvider(), transport=httpx.MockTransport(handler)
    )
    result = client.get_inventory_readiness(event_id, correlation_id="corr-1")
    assert result.ready is True
    assert seen["auth"] == "Bearer svc-token"
    assert seen["corr"] == "corr-1"


@pytest.mark.parametrize("ready", [True, False])
def test_readiness_parses_ready(ready):
    event_id = uuid4()
    client = HttpSalesReadinessClient(
        settings(),
        StaticTokenProvider(),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"eventId": str(event_id), "ready": ready}
            )
        ),
    )
    assert client.get_inventory_readiness(event_id, correlation_id="c").ready is ready


def test_readiness_timeout_maps_503():
    event_id = uuid4()

    def handler(request):
        raise httpx.ReadTimeout("timeout", request=request)

    client = HttpSalesReadinessClient(
        settings(), StaticTokenProvider(), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(AppError) as exc:
        client.get_inventory_readiness(event_id, correlation_id="c")
    assert exc.value.status_code == 503
    assert exc.value.code == "SALES_UNAVAILABLE"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={"error": "x"}),
        httpx.Response(401, json={"code": "UNAUTHORIZED"}),
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json={"eventId": "bad", "ready": True}),
        httpx.Response(200, json={"eventId": str(uuid4()), "ready": "yes"}),
        httpx.Response(200, json={"ready": True}),
    ],
)
def test_readiness_invalid_response_maps_503(response):
    event_id = uuid4()
    client = HttpSalesReadinessClient(
        settings(),
        StaticTokenProvider(),
        transport=httpx.MockTransport(lambda _: response),
    )
    with pytest.raises(AppError) as exc:
        client.get_inventory_readiness(event_id, correlation_id="c")
    assert exc.value.status_code == 503
    assert exc.value.code == "SALES_UNAVAILABLE"


def test_readiness_missing_service_token_fails_safe():
    event_id = uuid4()
    client = HttpSalesReadinessClient(
        settings(),
        StaticTokenProvider(exc=AppError(503, "SERVICE_AUTH_UNAVAILABLE", "x")),
    )
    with pytest.raises(AppError) as exc:
        client.get_inventory_readiness(event_id, correlation_id="c")
    assert exc.value.code == "SERVICE_AUTH_UNAVAILABLE"


@pytest.mark.parametrize(
    ("status", "expired", "second", "expected"),
    [
        (401, True, 200, 2),
        (401, True, 401, 2),
        (401, False, 200, 1),
        (403, True, 200, 1),
    ],
)
def test_only_replay_expired_401(status, expired, second, expected):
    event_id = uuid4()
    tokens = []
    sent = []

    class Provider:
        def get_token(self, correlation_id):
            tokens.append(correlation_id)
            return ServiceToken(
                str(len(tokens)), int(time()) + (-1 if expired else 120)
            )

    def sales(request):
        sent.append(
            (request.headers["authorization"], request.headers["x-correlation-id"])
        )
        return httpx.Response(
            status if len(sent) == 1 else second,
            json={"eventId": str(event_id), "ready": True},
        )

    client = HttpSalesReadinessClient(
        settings(), Provider(), httpx.MockTransport(sales)
    )
    if expected == 2 and second == 200:
        assert client.get_inventory_readiness(event_id, correlation_id="corr").ready
    else:
        with pytest.raises(AppError) as err:
            client.get_inventory_readiness(event_id, correlation_id="corr")
        assert err.value.code == "SALES_UNAVAILABLE"
    assert tokens == ["corr"] * expected
    assert sent == [(f"Bearer {i + 1}", "corr") for i in range(expected)]
