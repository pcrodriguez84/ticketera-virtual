import logging
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.gemini import Gemini
from app.bootstrap import create_app


@pytest.mark.parametrize(
    "mode,has_file,expected",
    [
        ("disabled", True, "disabled"),
        ("gemini", False, "missing_key"),
        ("gemini", True, "quota"),
    ],
)
def test_independent_modes(tmp_path, monkeypatch, caplog, mode, has_file, expected):
    path = tmp_path / "secret"
    if has_file:
        path.write_text("mounted-test-key\n")
    monkeypatch.setenv("ASSISTANT_GEMINI_KEY_FILE", str(path))
    monkeypatch.setenv("GEMINI_API_KEY", "ignored-test-key")
    monkeypatch.setenv("ASSISTANT_LLM_PROVIDER", mode)
    monkeypatch.delenv("ASSISTANT_DATABASE_URL", raising=False)
    app = create_app()
    state = app.state
    calls = []

    def provider(request):
        calls.append(request)
        assert request.headers["x-goog-api-key"] == "mounted-test-key"
        return httpx.Response(429)

    state.llm = Gemini(state.settings, transport=httpx.MockTransport(provider))
    state.verifier = SimpleNamespace(verify=lambda *_: uuid4())
    results = dict(
        items=[dict(eventId=str(uuid4()), title="Evento ficticio", reason="consulta")],
        signals=["query"],
        warnings=[],
        correlationId="fixture",
    )
    state.open_index = object()
    state.recommend = lambda *_: results
    state.registry = SimpleNamespace(invoke=lambda *_: results)
    with (
        TestClient(
            app,
            headers={"Authorization": "Bearer fixture", "X-Correlation-ID": "fixture"},
        ) as client,
        caplog.at_level(logging.INFO),
    ):
        r = client.post("/v1/assistant/recommendations", json={"query": "jazz"})
        assert r.status_code == 200 and r.json() == results and not calls
        assert "llm provider=" not in caplog.text
        chat = client.post("/v1/assistant/chat", json={"message": "jazz"})
        assert chat.json()["warnings"] == ["LLM_UNAVAILABLE"]
        assert len(calls) == (expected == "quota")
        assert f"result={expected}" in caplog.text
        assert f"attempts={len(calls)}" in caplog.text
        assert (
            "mounted-test-key" not in caplog.text
            and "ignored-test-key" not in caplog.text
        )
