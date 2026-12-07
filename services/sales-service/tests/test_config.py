import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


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
    assert settings.service_token == ""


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


@pytest.mark.parametrize(
    "overrides",
    [
        {"reservation_expiration_batch_size": 0},
        {"reservation_expiration_batch_size": -1},
        {"reservation_expiration_poll_seconds": 0},
        {"reservation_expiration_poll_seconds": -0.5},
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
