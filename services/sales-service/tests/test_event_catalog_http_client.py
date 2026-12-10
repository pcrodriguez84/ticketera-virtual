from datetime import UTC, datetime, timedelta
from time import time
from uuid import uuid4

import httpx
import pytest

from app.application.ports.service_token_provider import ServiceToken
from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.events.http_client import HttpEventCatalogClient


class StaticTokenProvider:
    def __init__(self, token="svc-token", exc: Exception | None = None):
        self.token = token
        self.exc = exc
        self.calls = []

    def get_token(self, correlation_id):
        self.calls.append(correlation_id)
        if self.exc:
            raise self.exc
        return ServiceToken(self.token, int(time()) + 120)


def settings() -> Settings:
    return Settings(
        environment="test",
        allow_insecure_internal_http=True,
        event_service_base_url="http://event.test",
        event_service_timeout_seconds=0.5,
    )


def event_payload(event_id):
    now = datetime.now(UTC)
    return {
        "id": str(event_id),
        "ownerId": str(uuid4()),
        "status": "DRAFT",
        "version": 1,
        "startsAt": now.isoformat(),
        "endsAt": (now + timedelta(hours=2)).isoformat(),
    }


def test_get_event_sends_headers_and_parses_response() -> None:
    event_id = uuid4()
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers.get("authorization")
        seen["corr"] = request.headers.get("x-correlation-id")
        return httpx.Response(200, json=event_payload(event_id))

    client = HttpEventCatalogClient(
        settings(), StaticTokenProvider(), transport=httpx.MockTransport(handler)
    )

    result = client.get_event(event_id, correlation_id="corr-1")

    assert result.id == event_id
    assert result.status == "DRAFT"
    assert seen["auth"] == "Bearer svc-token"
    assert seen["corr"] == "corr-1"


def test_get_event_maps_404() -> None:
    client = HttpEventCatalogClient(
        settings(),
        StaticTokenProvider(),
        transport=httpx.MockTransport(lambda _: httpx.Response(404)),
    )

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="c")

    assert exc.value.status_code == 404
    assert exc.value.code == "EVENT_NOT_FOUND"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"code": "UNAUTHORIZED"}),
        httpx.Response(403, json={"code": "FORBIDDEN"}),
        httpx.Response(500, json={"error": "x"}),
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json={"id": "bad"}),
        httpx.Response(200, json={**event_payload(uuid4()), "id": str(uuid4())}),
    ],
)
def test_get_event_invalid_response_maps_503(response) -> None:
    client = HttpEventCatalogClient(
        settings(),
        StaticTokenProvider(),
        transport=httpx.MockTransport(lambda _: response),
    )

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="c")

    assert exc.value.status_code == 503
    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"


def test_get_event_timeout_maps_503() -> None:
    def handler(request):
        raise httpx.ReadTimeout("timeout", request=request)

    client = HttpEventCatalogClient(
        settings(), StaticTokenProvider(), transport=httpx.MockTransport(handler)
    )

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="c")

    assert exc.value.status_code == 503
    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"


def test_get_event_missing_service_token_fails_safe() -> None:
    called = False

    def handler(_):
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client = HttpEventCatalogClient(
        settings(),
        StaticTokenProvider(
            exc=AppError(503, "EVENT_SERVICE_UNAVAILABLE", "Event service unavailable")
        ),
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="c")

    assert exc.value.status_code == 503
    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"
    assert called is False


@pytest.mark.parametrize(
    ("status", "expired", "second_status", "expected_calls"),
    [
        (401, True, 200, 2),
        (401, True, 401, 2),
        (401, False, 200, 1),
        (403, True, 200, 1),
    ],
)
def test_get_event_replays_only_an_expired_401_once(
    status, expired, second_status, expected_calls
) -> None:
    event_id = uuid4()
    sent = []

    class ReplayProvider:
        def __init__(self):
            self.calls = 0

        def get_token(self, correlation_id):
            self.calls += 1
            expires_in = -1 if expired and self.calls == 1 else 120
            return ServiceToken(f"token-{self.calls}", int(time()) + expires_in)

    provider = ReplayProvider()

    def handler(request):
        sent.append(
            (request.headers["authorization"], request.headers["x-correlation-id"])
        )
        response_status = status if len(sent) == 1 else second_status
        return httpx.Response(response_status, json=event_payload(event_id))

    client = HttpEventCatalogClient(
        settings(), provider, transport=httpx.MockTransport(handler)
    )
    if expected_calls == 2 and second_status == 200:
        assert client.get_event(event_id, correlation_id="corr").id == event_id
    else:
        with pytest.raises(AppError) as exc:
            client.get_event(event_id, correlation_id="corr")
        assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"

    assert provider.calls == expected_calls
    assert sent == [
        (f"Bearer token-{index}", "corr") for index in range(1, expected_calls + 1)
    ]


def test_get_event_does_not_follow_redirects() -> None:
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(307, headers={"Location": "https://other.test"})

    client = HttpEventCatalogClient(
        settings(), StaticTokenProvider(), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="corr")

    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"
    assert len(calls) == 1


def test_get_event_rejects_insecure_demo_url_before_acquiring_token() -> None:
    provider = StaticTokenProvider()
    insecure = Settings(
        environment="demo",
        allow_insecure_internal_http=True,
        event_service_base_url="http://event.test",
    )
    client = HttpEventCatalogClient(insecure, provider)

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="corr")

    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"
    assert provider.calls == []
