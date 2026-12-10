import logging

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging


def test_settings_defaults_are_safe() -> None:
    settings = Settings()

    assert settings.service_name == "sales-service"
    assert settings.environment == "local"
    assert settings.db_schema == "sales"
    assert settings.jwt_issuer == "ticketera-identity"
    assert settings.jwt_user_audience == "ticketera-api"
    assert settings.jwt_internal_audience == "ticketera-internal"
    assert settings.inventory_seat_batch_size == 1000
    assert settings.reservation_ttl_seconds == 600
    assert settings.reservation_expiration_batch_size == 100
    assert settings.reservation_expiration_poll_seconds == 5.0
    assert settings.payment_simulation_approve is True
    assert settings.identity_base_url == ""
    assert settings.internal_client_secret is None
    assert settings.identity_token_timeout_seconds == 3.0
    assert settings.allow_insecure_internal_http is False
    assert settings.rabbitmq_url is None
    assert settings.rabbitmq_queue == "sales.event-published"
    assert settings.consumer_max_attempts == 3
    assert settings.consumer_retry_backoff_seconds == 0.25
    assert settings.consumer_health_max_age_seconds == 10.0
    assert not hasattr(settings, "service_token")


def test_settings_read_environment_variables(monkeypatch) -> None:
    monkeypatch.setenv("SALES_SERVICE_SERVICE_NAME", "sales-env")
    monkeypatch.setenv("SALES_SERVICE_ENVIRONMENT", "test")
    monkeypatch.setenv("SALES_SERVICE_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("SALES_SERVICE_RESERVATION_TTL_SECONDS", "120")
    monkeypatch.setenv("SALES_SERVICE_PAYMENT_SIMULATION_APPROVE", "false")
    monkeypatch.setenv("SALES_SERVICE_EVENT_SERVICE_BASE_URL", "http://event:9000")
    monkeypatch.setenv("SALES_SERVICE_INVENTORY_SEAT_BATCH_SIZE", "250")
    monkeypatch.setenv("SALES_SERVICE_RESERVATION_EXPIRATION_BATCH_SIZE", "25")
    monkeypatch.setenv("SALES_SERVICE_RESERVATION_EXPIRATION_POLL_SECONDS", "1.5")
    monkeypatch.setenv("SALES_SERVICE_IDENTITY_BASE_URL", "https://identity:8001")
    monkeypatch.setenv("SALES_SERVICE_INTERNAL_CLIENT_SECRET", "fixture-secret")
    monkeypatch.setenv("SALES_SERVICE_IDENTITY_TOKEN_TIMEOUT_SECONDS", "2.5")
    monkeypatch.setenv("SALES_SERVICE_ALLOW_INSECURE_INTERNAL_HTTP", "true")
    monkeypatch.setenv("SALES_SERVICE_RABBITMQ_URL", "amqp://sales:fixture@rabbit/%2F")
    monkeypatch.setenv("SALES_SERVICE_CONSUMER_MAX_ATTEMPTS", "4")

    settings = Settings()

    assert settings.service_name == "sales-env"
    assert settings.environment == "test"
    assert settings.log_level == "DEBUG"
    assert settings.reservation_ttl_seconds == 120
    assert settings.payment_simulation_approve is False
    assert settings.event_service_base_url == "http://event:9000"
    assert settings.inventory_seat_batch_size == 250
    assert settings.reservation_expiration_batch_size == 25
    assert settings.reservation_expiration_poll_seconds == 1.5
    assert settings.identity_base_url == "https://identity:8001"
    assert settings.internal_client_secret.get_secret_value() == "fixture-secret"
    assert settings.identity_token_timeout_seconds == 2.5
    assert settings.allow_insecure_internal_http is True
    assert settings.rabbitmq_url.get_secret_value() == "amqp://sales:fixture@rabbit/%2F"
    assert settings.consumer_max_attempts == 4
    assert "fixture-secret" not in repr(settings)
    assert "fixture@rabbit" not in repr(settings)


@pytest.mark.parametrize(
    "overrides",
    [
        {"reservation_expiration_batch_size": 0},
        {"reservation_expiration_batch_size": -1},
        {"reservation_expiration_poll_seconds": 0},
        {"reservation_expiration_poll_seconds": -0.5},
        {"consumer_max_attempts": 0},
        {"consumer_max_attempts": 11},
        {"consumer_retry_backoff_seconds": 0},
        {"consumer_reconnect_seconds": 0},
        {"consumer_health_max_age_seconds": 0},
    ],
)
def test_settings_validate_worker_parameters(overrides) -> None:
    with pytest.raises(ValidationError):
        Settings(**overrides)


def test_get_settings_is_cached(monkeypatch) -> None:
    monkeypatch.setenv("SALES_SERVICE_SERVICE_NAME", "sales-cached")

    first = get_settings()
    second = get_settings()

    assert first is second
    assert first.service_name == "sales-cached"


@pytest.mark.parametrize(
    "overrides",
    [
        {"jwt_user_audience": "ticketera-internal"},
        {"jwt_internal_audience": "ticketera-api"},
        {"jwt_algorithms": ("HS256",)},
        {"jwt_algorithms": ("RS256", "HS256")},
    ],
)
def test_settings_require_audience_separation_and_rs256(overrides) -> None:
    with pytest.raises(ValidationError):
        Settings(**overrides)


@pytest.mark.parametrize("environment", ["local", "test"])
def test_http_requires_explicit_isolated_environment_opt_in(environment) -> None:
    url = "http://identity:8001"
    assert not Settings(environment=environment).internal_url_allowed(url)
    assert Settings(
        environment=environment, allow_insecure_internal_http=True
    ).internal_url_allowed(url)


def test_demo_never_allows_http_even_with_explicit_flag() -> None:
    settings = Settings(environment="demo", allow_insecure_internal_http=True)
    assert not settings.internal_url_allowed("http://identity:8001")
    assert settings.internal_url_allowed("https://identity:8001")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not-a-url",
        "ftp://identity:8001",
        "https://user:secret@identity:8001",
        "https://identity:8001/jwks?token=secret",
        "https://identity:8001/jwks#secret",
        "https://identity:invalid/jwks",
    ],
)
def test_internal_urls_reject_credentials_and_invalid_destinations(url) -> None:
    assert not Settings().internal_url_allowed(url)


def test_debug_does_not_enable_http_credential_logging() -> None:
    configure_logging(Settings(log_level="DEBUG"))

    assert logging.getLogger("httpx").level == logging.INFO
    assert logging.getLogger("httpcore").level == logging.INFO
    assert logging.getLogger("hpack").level == logging.WARNING
