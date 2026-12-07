from uuid import UUID

from fastapi.testclient import TestClient

from app.api.deps import get_correlation_id
from app.main import app

client = TestClient(app)


class DummyRequest:
    def __init__(self) -> None:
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


def test_correlation_id_header_is_echoed() -> None:
    response = client.get("/health", headers={"X-Correlation-ID": "corr-abc"})

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-abc"


def test_correlation_id_is_generated_when_missing() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert UUID(response.headers["X-Correlation-ID"])
