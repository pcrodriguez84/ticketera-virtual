from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app, create_app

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


def test_lifespan_shares_token_provider_and_closes_http_client(monkeypatch) -> None:
    created = {}

    class FakeProvider:
        def __init__(self, settings, client, verifier):
            created["provider"] = self
            created["client"] = client
            self.calls = 0

        def get_token(self, correlation_id):
            self.calls += 1
            raise AssertionError("Token acquisition must be lazy")

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.closed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.closed = True

    monkeypatch.setattr("app.main.IdentityTokenProvider", FakeProvider)
    monkeypatch.setattr("app.main.httpx.Client", FakeClient)
    application = create_app(Settings())

    with TestClient(application) as test_client:
        assert test_client.get("/health").status_code == 200
        assert application.state.service_tokens is created["provider"]
        assert created["provider"].calls == 0

    assert created["client"].closed is True
    assert created["client"].kwargs == {
        "trust_env": False,
        "follow_redirects": False,
    }
