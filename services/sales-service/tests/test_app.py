from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_openapi_is_available() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    payload = response.json()
    assert payload["info"]["title"] == "Ticketera — Sales Service"
    assert payload["info"]["version"] == "0.1.0-propuesta"
    assert "/health" in payload["paths"]
    assert "/v1/events/{id}/inventory" in payload["paths"]
    assert "/v1/events/{id}/availability" in payload["paths"]
    assert "/v1/reservations" in payload["paths"]
    assert "/v1/purchases" in payload["paths"]
    assert "/v1/purchases/{id}" in payload["paths"]
    assert "/internal/v1/events/{id}/inventory-readiness" in payload["paths"]


def test_app_import_does_not_require_external_dependencies() -> None:
    assert app.title == "Ticketera — Sales Service"
    assert app.state.settings.service_name == "sales-service"
