import logging
from uuid import UUID

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import (
    JsonFormatter,
    correlation_logging_middleware,
)


def build_app() -> FastAPI:
    application = FastAPI()
    application.state.settings = Settings()
    application.middleware("http")(correlation_logging_middleware)

    @application.get("/ok")
    def ok():
        return {"status": "ok"}

    @application.get("/denied")
    def denied():
        return JSONResponse(status_code=403, content={"code": "FORBIDDEN"})

    return application


def request_record(caplog):
    records = [
        record
        for record in caplog.records
        if record.name == "app.request" and record.getMessage() == "http_request"
    ]
    assert len(records) == 1
    return records[0].json_fields


def test_http_log_contains_result_correlation_and_duration(caplog) -> None:
    caplog.set_level(logging.INFO, logger="app.request")
    client = TestClient(build_app())

    response = client.get("/ok")

    assert response.status_code == 200
    correlation_id = response.headers["X-Correlation-ID"]
    assert UUID(correlation_id)
    fields = request_record(caplog)
    assert fields["service"] == "event-service"
    assert fields["method"] == "GET"
    assert fields["path"] == "/ok"
    assert fields["statusCode"] == 200
    assert fields["correlationId"] == correlation_id
    assert fields["durationMs"] >= 0


def test_auth_result_is_logged_without_bearer_token(caplog) -> None:
    caplog.set_level(logging.INFO, logger="app.request")
    client = TestClient(build_app())
    secret = "fixture-secret-bearer"

    response = client.get(
        "/denied",
        headers={
            "Authorization": "Bearer " + secret,
            "X-Correlation-ID": "corr-denied",
        },
    )

    assert response.status_code == 403
    assert response.headers["X-Correlation-ID"] == "corr-denied"
    fields = request_record(caplog)
    assert fields["statusCode"] == 403
    assert fields["correlationId"] == "corr-denied"
    assert secret not in JsonFormatter().format(caplog.records[0])


def test_existing_request_correlation_is_reused() -> None:
    application = build_app()
    client = TestClient(application)

    first = client.get("/ok", headers={"X-Correlation-ID": "corr-existing"})
    second = client.get("/ok", headers={"X-Correlation-ID": "corr-existing"})

    assert first.headers["X-Correlation-ID"] == "corr-existing"
    assert second.headers["X-Correlation-ID"] == "corr-existing"
