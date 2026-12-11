import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.bootstrap import create_app


def test_independent_liveness(monkeypatch):
    monkeypatch.setenv("ASSISTANT_SYNC_PAGE_SIZE", "12")
    app = create_app()
    assert app.state.settings.sync_page_size == 12
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
    assert "/health" not in app.openapi()["paths"]


def test_invalid_page_size_prevents_startup(monkeypatch):
    monkeypatch.setenv("ASSISTANT_SYNC_PAGE_SIZE", "101")
    with pytest.raises(ValidationError, match="sync_page_size"):
        create_app()
