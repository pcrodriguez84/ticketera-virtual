from uuid import UUID

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_service_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "sales-service"}
    assert "X-Correlation-ID" in response.headers


def test_health_reflects_configured_service_name() -> None:
    from app.core.config import Settings
    from app.main import create_app

    local_client = TestClient(create_app(Settings(service_name="sales-test")))

    response = local_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "sales-test"}


def test_health_does_not_require_correlation_header() -> None:
    response = client.get("/health")
    correlation_id = response.headers["X-Correlation-ID"]

    assert response.status_code == 200
    assert UUID(correlation_id)
