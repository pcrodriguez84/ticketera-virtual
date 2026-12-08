import json
import logging
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import LOGGER
from app.main import create_app

SECRET = "sensitive-password-token"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=100)


@pytest.fixture
def client():
    app = create_app(Settings(environment="test"))

    @app.post("/test/validation")
    def validate(body: Input):
        return {"ok": True}

    @app.get("/test/application-error")
    def application_error():
        raise AppError(409, "CONFLICT", "Operation conflicts")

    @app.get("/test/http-error")
    def http_error():
        raise HTTPException(401, detail=SECRET)

    @app.get("/test/unexpected")
    def unexpected():
        raise RuntimeError(SECRET)

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def records():
    captured = []

    class Capture(logging.Handler):
        def emit(self, record):
            captured.append(record.getMessage())

    handler = Capture()
    LOGGER.addHandler(handler)
    yield captured
    LOGGER.removeHandler(handler)


def test_health_and_openapi():
    with TestClient(create_app(Settings(environment="test"))) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert set(client.get("/openapi.json").json()["paths"]) == {
            "/health",
            "/v1/auth/register",
            "/v1/auth/login",
            "/v1/users/me",
            "/.well-known/jwks.json",
            "/v1/admin/users/{userId}/roles",
            "/v1/admin/users/{userId}/roles/{role}",
        }


def test_environment_configuration(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("IDENTITY_SERVICE_ENVIRONMENT=demo\n")
    assert Settings().environment == "local"
    monkeypatch.setenv("EVENT_SERVICE_ENVIRONMENT", "demo")
    monkeypatch.setenv("IDENTITY_SERVICE_ENVIRONMENT", "test")
    assert Settings().environment == "test"
    monkeypatch.setenv("IDENTITY_SERVICE_LOG_LEVEL", "INVALID")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/test/application-error", 409, "CONFLICT"),
        ("/test/http-error", 401, "UNAUTHORIZED"),
        ("/test/unexpected", 500, "INTERNAL_ERROR"),
        ("/missing", 404, "NOT_FOUND"),
    ],
)
def test_uniform_errors(client, records, path, status, code):
    response = client.get(path, headers={"X-Correlation-ID": "test-request-1"})
    assert response.status_code == status
    assert response.json() == {
        "code": code,
        "message": response.json()["message"],
        "correlationId": "test-request-1",
    }
    assert response.headers["X-Correlation-ID"] == "test-request-1"
    assert SECRET not in response.text
    entry = json.loads(records[-1])
    assert entry["status"] == status
    assert entry["correlation_id"] == "test-request-1"
    assert SECRET not in "".join(records)


def test_validation_does_not_reflect_sensitive_input(client, records):
    response = client.post(
        "/test/validation", json={"password": SECRET, "extra": SECRET}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert "details" not in response.json()
    assert SECRET not in response.text + "".join(records)
    assert response.json()["correlationId"] == response.headers["X-Correlation-ID"]


def test_logging_and_generated_correlation(client, records):
    response = client.get(
        f"/health?password={SECRET}", headers={"Authorization": f"Bearer {SECRET}"}
    )
    entry = json.loads(records[-1])
    assert entry["route"] == "/health"
    assert entry["method"] == "GET"
    assert entry["service"] == "identity-service"
    assert entry["status"] == 200
    assert entry["duration_ms"] >= 0
    assert entry["timestamp"]
    assert entry["correlation_id"] == response.headers["X-Correlation-ID"]
    assert SECRET not in "".join(records)


def test_unmatched_path_and_unsafe_correlation_are_not_logged(client, records):
    response = client.get(
        f"/missing/{SECRET}", headers={"X-Correlation-ID": "unsafe value"}
    )
    assert response.headers["X-Correlation-ID"] != "unsafe value"
    entry = json.loads(records[-1])
    assert entry["route"] == "<unmatched>"
    assert SECRET not in "".join(records)


def test_health_wrong_method(client):
    response = client.post("/health")
    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"


@pytest.mark.parametrize("level", ["INFO", "WARNING"])
def test_unexpected_error_diagnostic_is_safe(level):
    previous_level = LOGGER.level
    captured = []

    class Capture(logging.Handler):
        def emit(self, record):
            captured.append(record)

    handler = Capture()
    LOGGER.addHandler(handler)
    try:
        app = create_app(Settings(environment="test", log_level=level))

        @app.post("/test/diagnostic")
        def diagnostic(body: dict):
            password = body["password"]
            raise RuntimeError(password)

        with TestClient(app) as client:
            response = client.post(
                "/test/diagnostic",
                json={"password": SECRET},
                headers={
                    "Authorization": f"Bearer {SECRET}",
                    "X-Correlation-ID": "diagnostic-check",
                },
            )
        assert response.status_code == 500
        assert response.json() == {
            "code": "INTERNAL_ERROR",
            "message": "Internal server error",
            "correlationId": "diagnostic-check",
        }
        assert response.headers["X-Correlation-ID"] == "diagnostic-check"
        errors = [record for record in captured if record.levelno == logging.ERROR]
        assert len(errors) == 1
        record = errors[0]
        entry = json.loads(record.getMessage())
        assert set(entry) == {
            "timestamp",
            "correlation_id",
            "exception_type",
            "module",
            "function",
            "line",
        }
        assert entry["correlation_id"] == "diagnostic-check"
        assert entry["exception_type"] == "RuntimeError"
        assert entry["module"] == __name__
        assert entry["function"] == "diagnostic"
        assert entry["line"] == diagnostic.__code__.co_firstlineno + 3
        timestamp = datetime.fromisoformat(entry["timestamp"])
        assert timestamp.utcoffset() == UTC.utcoffset(None)
        assert record.exc_info is None
        assert record.exc_text is None
        assert record.stack_info is None
        assert SECRET not in response.text
        assert all(SECRET not in item.getMessage() for item in captured)
        if level == "WARNING":
            assert len(captured) == 1
    finally:
        LOGGER.removeHandler(handler)
        LOGGER.setLevel(previous_level)
