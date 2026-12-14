"""Composición real; dependencias HTTP no desplegadas en este escenario."""

import os
import socket
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_storage_cpu import database as database

from app.bootstrap import create_app
from app.tools.context import ToolContext, ToolError


def test_wired_service_without_upstreams(database, monkeypatch):
    if not os.getenv("ASSISTANT_MODEL_CACHE_DIR"):
        pytest.skip("Requiere snapshot local")
    # Reservar sin escuchar: no contactar servicios de otro entorno.
    with socket.socket() as offline:
        offline.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{offline.getsockname()[1]}"
        for name in ("EVENT_BASE_URL", "SALES_BASE_URL"):
            monkeypatch.setenv(f"ASSISTANT_{name}", origin)
        monkeypatch.setenv("ASSISTANT_DATABASE_URL", database)
        app = create_app()
        ctx = ToolContext(uuid4(), frozenset({"CUSTOMER"}), "test", "i1")
        event = {"eventId": str(uuid4())}
        cases = [
            ("list_events", {}, "CATALOG_UNAVAILABLE"),
            ("get_event", event, "CATALOG_UNAVAILABLE"),
            ("get_availability", event, "SALES_UNAVAILABLE"),
            ("get_my_history", {}, "SALES_UNAVAILABLE"),
            ("get_recommendations", {"query": "música"}, "INDEX_UNAVAILABLE"),
            (
                "prepare_reservation",
                event | {"selections": [{"zoneCode": "A", "quantity": 1}]},
                "CATALOG_UNAVAILABLE",
            ),
            (
                "prepare_purchase",
                {"reservationId": str(uuid4())},
                "RESERVATION_NOT_FOUND",
            ),
            ("confirmAction", {}, "VALIDATION_ERROR"),
        ]
        with TestClient(app) as client:
            for name, args, code in cases:
                with pytest.raises(ToolError) as err:
                    app.state.registry.invoke({"name": name, "args": args}, ctx)
                assert err.value.body["code"] == code, name
                assert err.value.body["correlationId"] == ctx.correlationId
            response = client.post(
                f"/v1/assistant/actions/{uuid4()}/confirm",
                json={"confirmed": True},
                headers={"X-Correlation-ID": "i1"},
            )
            assert response.status_code == 401
            assert (
                response.json()["correlationId"]
                == response.headers["X-Correlation-ID"]
                == "i1"
            )
            assert client.post("/v1/assistant/chat", json={}).status_code == 422
