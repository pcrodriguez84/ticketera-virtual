from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.events.http_client import HttpEventCatalogClient


def settings(*, token: str = "svc-token") -> Settings:
    return Settings(
        event_service_base_url="http://event.test",
        event_service_timeout_seconds=0.5,
        service_token=token,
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

    client = HttpEventCatalogClient(settings(), transport=httpx.MockTransport(handler))

    result = client.get_event(event_id, correlation_id="corr-1")

    assert result.id == event_id
    assert result.status == "DRAFT"
    assert seen["auth"] == "Bearer svc-token"
    assert seen["corr"] == "corr-1"


def test_get_event_maps_404() -> None:
    client = HttpEventCatalogClient(
        settings(),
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
        transport=httpx.MockTransport(lambda _: response),
    )

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="c")

    assert exc.value.status_code == 503
    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"


def test_get_event_timeout_maps_503() -> None:
    def handler(request):
        raise httpx.ReadTimeout("timeout", request=request)

    client = HttpEventCatalogClient(settings(), transport=httpx.MockTransport(handler))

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
        settings(token=""), transport=httpx.MockTransport(handler)
    )

    with pytest.raises(AppError) as exc:
        client.get_event(uuid4(), correlation_id="c")

    assert exc.value.status_code == 503
    assert exc.value.code == "EVENT_SERVICE_UNAVAILABLE"
    assert called is False
