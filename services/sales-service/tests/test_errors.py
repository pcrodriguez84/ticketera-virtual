import logging

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app


class Payload(BaseModel):
    name: str


def _client_with_error_routes() -> TestClient:
    application = create_app(Settings())

    @application.get("/boom")
    def boom() -> None:
        raise AppError(
            status_code=409,
            code="INVENTORY_NOT_READY",
            message="Inventory is not ready",
            details={"reason": "missing zones"},
        )

    @application.get("/missing")
    def missing() -> None:
        raise HTTPException(status_code=404, detail="Not found")

    @application.post("/validate")
    def validate(payload: Payload) -> dict[str, str]:
        return {"name": payload.name}

    return TestClient(application)


def test_app_error_uses_uniform_payload() -> None:
    response = _client_with_error_routes().get(
        "/boom", headers={"X-Correlation-ID": "corr-err"}
    )

    assert response.status_code == 409
    assert response.json() == {
        "code": "INVENTORY_NOT_READY",
        "message": "Inventory is not ready",
        "correlationId": "corr-err",
        "details": {"reason": "missing zones"},
    }


def test_http_exception_uses_uniform_payload() -> None:
    response = _client_with_error_routes().get("/missing")

    assert response.status_code == 404
    payload = response.json()
    assert payload["code"] == "NOT_FOUND"
    assert payload["message"] == "Not found"
    assert payload["correlationId"] == response.headers["X-Correlation-ID"]


def test_validation_error_uses_uniform_payload() -> None:
    response = _client_with_error_routes().post("/validate", json={})

    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "VALIDATION_ERROR"
    assert payload["message"] == "Request validation failed"
    assert payload["correlationId"] == response.headers["X-Correlation-ID"]
    assert payload["details"]["errors"]


def test_request_log_contains_metadata_without_authorization(caplog) -> None:
    caplog.set_level(logging.INFO)

    response = _client_with_error_routes().get(
        "/health",
        headers={
            "Authorization": "Bearer should-not-be-logged",
            "X-Correlation-ID": "corr-log",
        },
    )

    assert response.status_code == 200
    records = [
        record
        for record in caplog.records
        if record.name == "app.request" and record.getMessage() == "http_request"
    ]
    assert records
    fields = records[-1].json_fields
    assert fields["service"] == "sales-service"
    assert fields["correlationId"] == "corr-log"
    assert fields["method"] == "GET"
    assert fields["path"] == "/health"
    assert fields["statusCode"] == 200
    assert isinstance(fields["durationMs"], float)
    assert "Authorization" not in fields
    assert "should-not-be-logged" not in caplog.text
