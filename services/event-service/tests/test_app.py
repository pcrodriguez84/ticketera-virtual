from uuid import UUID

from fastapi.testclient import TestClient

from app.api.deps import get_correlation_id
from app.core.errors import ErrorResponse
from app.main import app

client = TestClient(app)


def test_openapi_is_available() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    payload = response.json()
    assert payload["info"]["title"] == "Ticketera — Event Service"
    assert payload["info"]["version"] == "0.1.0-propuesta"
    assert "/v1/events" in payload["paths"]
    assert "/v1/events/{id}" in payload["paths"]


class DummyRequest:
    def __init__(self):
        self.state = type("State", (), {})()


def test_correlation_id_from_header() -> None:
    request = DummyRequest()
    assert get_correlation_id(request, "corr-123") == "corr-123"
    assert request.state.correlation_id == "corr-123"


def test_correlation_id_generated() -> None:
    request = DummyRequest()
    value = get_correlation_id(request, None)

    assert UUID(value)
    assert request.state.correlation_id == value


def test_error_response_uses_contract_alias() -> None:
    error = ErrorResponse(
        code="EVENT_NOT_FOUND",
        message="missing",
        correlation_id="corr-123",
    )

    assert error.model_dump(by_alias=True, exclude_none=True) == {
        "code": "EVENT_NOT_FOUND",
        "message": "missing",
        "correlationId": "corr-123",
    }
