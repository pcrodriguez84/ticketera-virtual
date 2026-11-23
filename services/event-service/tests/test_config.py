import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_defaults() -> None:
    settings = Settings()

    assert settings.service_name == "event-service"
    assert settings.environment == "local"
    assert settings.log_level == "INFO"


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVENT_SERVICE_ENVIRONMENT", "test")
    monkeypatch.setenv("EVENT_SERVICE_LOG_LEVEL", "DEBUG")

    settings = Settings()

    assert settings.environment == "test"
    assert settings.log_level == "DEBUG"


def test_invalid_log_level() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="TRACE")


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVENT_SERVICE_ENVIRONMENT", "demo")

    first = get_settings()
    monkeypatch.setenv("EVENT_SERVICE_ENVIRONMENT", "local")

    assert get_settings() is first
