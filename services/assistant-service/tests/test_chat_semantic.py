"""Chat con MiniLM offline, pgvector temporal y orígenes HTTP de prueba de A4."""

from types import SimpleNamespace

from fastapi.testclient import TestClient
from test_recommendations import identity as identity
from test_recommendations import system as system
from test_storage_cpu import database as database

from app.adapters.gemini import Gemini
from app.infrastructure.config import Settings
from app.tools.registration import (
    Dependencies,
    Registry,
    recommendation_handler,
    register_tools,
)


def test_semantic_chat_offline(system):
    state = system.app.state
    state.llm = Gemini(Settings(llm_provider="disabled"))
    state.registry = Registry()
    unused = SimpleNamespace(
        list_events=None, get_event=None, get_availability=None, get_my_history=None
    )
    register_tools(
        state.registry,
        Dependencies(unused, unused, recommendation_handler(state.recommend)),
    )
    response = TestClient(system.app).post(
        "/v1/assistant/chat",
        json={"message": "What concerts feature classical piano?"},
        headers={
            "Authorization": "Bearer " + system.token,
            "X-Correlation-ID": system.cid,
        },
    )
    assert response.status_code == 200
    body = response.json()
    first = body["cards"][0]["data"]["items"][0]
    assert first["title"] == "Concierto de piano clásico"
    assert first["eventId"] in body["message"] and body["warnings"] == [
        "LLM_UNAVAILABLE"
    ]
