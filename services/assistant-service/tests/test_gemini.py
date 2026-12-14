import asyncio
import json
import logging
from uuid import UUID

import httpx
import pytest
from pydantic import ValidationError

from app.adapters.gemini import Gemini
from app.infrastructure.config import Settings
from app.ports.llm import Generated, PublicSource, Tokens, Unavailable

SOURCE = PublicSource(UUID(int=1), "Título ficticio")
CID = "demo-a6"


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("ASSISTANT_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "sentinela-ficticia")
    return Settings()


def generate(settings, handler):
    model = Gemini(settings, transport=httpx.MockTransport(handler))
    return asyncio.run(model.generate((SOURCE,), cid=CID))


def candidate(parts):
    return {"finishReason": "STOP", "content": {"parts": parts}}


@pytest.mark.parametrize(
    "usage,expected",
    [
        ({}, Tokens()),
        (
            {"promptTokenCount": 17, "candidatesTokenCount": 55, "totalTokenCount": 72},
            Tokens(17, 55, 72),
        ),
    ],
)
def test_generated(settings, caplog, usage, expected):
    def respond(request):
        assert request.method == "POST"
        assert (
            str(request.url)
            == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
        )
        assert request.headers["x-goog-api-key"] == "sentinela-ficticia"
        assert request.headers["X-Correlation-ID"] == CID
        assert "Authorization" not in request.headers
        body = json.loads(request.content)
        assert json.loads(body["contents"][0]["parts"][0]["text"]) == [
            {"title": SOURCE.title, "eventId": str(SOURCE.event_id)}
        ]
        assert (
            body["generationConfig"]["maxOutputTokens"]
            == settings.llm_max_output_tokens
        )
        assert "sentinela-ficticia" not in str(body) and "tools" not in body
        return httpx.Response(
            200,
            json={
                "candidates": [
                    candidate(
                        [
                            {"thought": True, "text": "interno"},
                            {"text": "Texto generado"},
                        ]
                    )
                ],
                "usageMetadata": usage,
            },
        )

    with caplog.at_level(logging.INFO):
        assert generate(settings, respond) == Generated("Texto generado", expected)
    for field in (
        CID,
        "latency_ms=",
        "result=ok",
        "provider=gemini",
        settings.llm_model,
    ):
        assert field in caplog.text
    for private in ("sentinela-ficticia", SOURCE.title, "Texto generado", "interno"):
        assert private not in caplog.text


@pytest.mark.parametrize(
    "status,reason",
    [
        (429, "quota"),
        (403, "provider_error"),
        (503, "provider_error"),
        (307, "provider_error"),
    ],
)
def test_http_failure(settings, caplog, status, reason):
    calls = []

    def failure(request):
        calls.append(request.url.host)
        return httpx.Response(
            status,
            text="detalle privado",
            headers={"Location": "https://example.invalid/"},
        )

    with caplog.at_level(logging.INFO):
        assert generate(settings, failure) == Unavailable(reason)
    assert calls == ["generativelanguage.googleapis.com"]
    assert (
        "detalle privado" not in caplog.text and "sentinela-ficticia" not in caplog.text
    )


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"{}",
        b"null",
        b'{"candidates":[]}',
        json.dumps({"candidates": [candidate([{"text": " "}])]}).encode(),
        json.dumps({"candidates": [candidate([{"functionCall": {}}])]}).encode(),
    ],
)
def test_invalid(settings, body):
    assert generate(
        settings, lambda _: httpx.Response(200, content=body)
    ) == Unavailable("invalid_response")


def test_timeouts(settings):
    def read_timeout(_):
        raise httpx.ReadTimeout("privado")

    async def slow(_):
        await asyncio.sleep(1)
        pytest.fail("no se aplicó el plazo total")

    assert generate(settings, read_timeout) == Unavailable("timeout")
    assert generate(Settings(llm_timeout_seconds=0.01), slow) == Unavailable("timeout")


def test_offline(settings, monkeypatch):
    def no_network(_):
        pytest.fail("No debe haber HTTP")

    monkeypatch.delenv("ASSISTANT_LLM_PROVIDER")
    assert generate(Settings(), no_network) == Unavailable("disabled")
    monkeypatch.delenv("GEMINI_API_KEY")
    assert generate(Settings(llm_provider="gemini"), no_network) == Unavailable(
        "missing_key"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("llm_model", "../bad"),
        ("llm_provider", "other"),
        ("llm_timeout_seconds", 0),
        ("llm_max_output_tokens", -1),
    ],
)
def test_bad_settings(field, value):
    with pytest.raises(ValidationError):
        Settings(**{field: value})
