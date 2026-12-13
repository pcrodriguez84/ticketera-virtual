import asyncio
import json
import logging

import httpx
import pytest

from app.adapters.gemini import Gemini
from app.domain.intents import Intent
from app.infrastructure.config import Settings
from app.ports.llm import Unavailable

TURN = "Quiero reservar dos entradas para Rock/Sur zona GA"
RESULT = dict(
    intent="reserve",
    event="X5 X6",
    reference="explicit",
    zone="X8",
    quantity=2,
    seatCodes=[],
)


def reply(data, **overrides):
    candidate = {"finishReason": "STOP", "content": {"parts": [{"text": data}]}}
    return httpx.Response(200, json={"candidates": [candidate | overrides]})


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-secret")
    return Settings(llm_provider="gemini")


def interpret(settings, handler, message=TURN):
    adapter = Gemini(settings, transport=httpx.MockTransport(handler))
    return asyncio.run(adapter.interpret(message, cid="intent-test"))


def test_minimal_payload_and_local_restoration(settings, caplog):
    calls = []

    def provider(req):
        calls.append(req)
        data = json.loads(req.content)
        assert data["contents"] == [
            {"parts": [{"text": "quiero reservar dos entradas para X5 X6 zona X8 X9"}]}
        ]
        assert "tools" not in data and "X-Correlation-ID" not in req.headers
        assert "Authorization" not in req.headers
        config = data["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        schema = config["responseSchema"]
        assert set(schema["properties"]) == set(schema["required"]) == RESULT.keys()
        assert "confirm" not in schema["properties"]["intent"]["enum"]
        return reply(json.dumps(RESULT))

    with caplog.at_level(logging.INFO):
        result = interpret(settings, provider, TURN + " secretoPrivado")
    assert result == Intent(**(RESULT | {"event": "Rock/Sur", "zone": "GA"}))
    assert len(calls) == 1 and "attempts=1" in caplog.text
    for secret in ["fixture-secret", "Rock/Sur", "secretoPrivado"]:
        assert secret not in calls[0].content.decode() and secret not in caplog.text


@pytest.mark.parametrize(
    "message",
    [
        "Bearer PRIVATE",
        "mi clave api_key=PRIVATE",
        "correo cliente@example.com",
        "reservar 00000000-0000-0000-0000-000000000123",
        "eyJfake.payload.signature",
        '{"tickets":["privado"]}',
        "reservar " * 100,
    ],
)
def test_no_request_for_unsafe_turn(settings, message):
    result = interpret(settings, lambda _: pytest.fail("solicitud inesperada"), message)
    assert result == Unavailable("unsafe_input")


@pytest.mark.parametrize(
    "delta",
    [
        {"intent": "confirm"},
        {"reference": "latest_reservation"},
        {"quantity": True},
        {"quantity": "2"},
        {"quantity": -1},
        {"quantity": 100},
        {"reservationId": "privado"},
        {"event": "inventado"},
        {"zone": "X99"},
        {"seatCodes": ["X8", "X8"]},
        {"reference": "own_reservation"},
    ],
)
def test_invalid_fields(settings, delta):
    result = interpret(settings, lambda _: reply(json.dumps(RESULT | delta)))
    assert result == Unavailable("invalid_response")


@pytest.mark.parametrize(
    "response",
    [
        reply('{"intent":"history"}'),
        reply("not json"),
        reply("{}", finishReason="MAX_TOKENS"),
        reply(
            "{}", content={"parts": [{"functionCall": {"name": "prepare_purchase"}}]}
        ),
        httpx.Response(200, json={"candidates": []}),
    ],
)
def test_incomplete_or_nontext_response(settings, response):
    assert interpret(settings, lambda _: response) == Unavailable("invalid_response")


@pytest.mark.parametrize(
    "status,reason", [(429, "quota"), (503, "provider_error"), (504, "timeout")]
)
def test_no_retries(settings, status, reason):
    calls = []

    def provider(req):
        calls.append(req)
        if status == 504:
            raise httpx.ReadTimeout("fixture")
        return httpx.Response(status)

    assert interpret(settings, provider) == Unavailable(reason)
    assert len(calls) == 1


def test_offline(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    for mode, reason in [("disabled", "disabled"), ("gemini", "missing_key")]:
        result = interpret(Settings(llm_provider=mode), lambda _: pytest.fail("red"))
        assert result == Unavailable(reason)


@pytest.mark.parametrize(
    "message,name,reference,quantity",
    [
        ("Quiero reservar dos entradas para ese evento", "reserve", "previous", 2),
        ("Quiero comprar las entradas que reservé", "purchase", "own_reservation", 0),
        ("Mostrame mis entradas", "history", "none", 0),
        ("¿Hay entradas para ese evento?", "availability", "previous", 0),
    ],
)
def test_typed_results(settings, message, name, reference, quantity):
    expected = Intent(
        intent=name,
        event="",
        reference=reference,
        quantity=quantity,
        zone="",
        seatCodes=[],
    )
    assert (
        interpret(settings, lambda _: reply(expected.model_dump_json()), message)
        == expected
    )
