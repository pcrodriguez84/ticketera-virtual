import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_defaults() -> None:
    settings = Settings()

    assert settings.service_name == "event-service"
    assert settings.environment == "local"
    assert settings.log_level == "INFO"
    assert not settings.allow_insecure_internal_http


@pytest.mark.parametrize("environment", ["local", "test", "demo"])
def test_http_requires_explicit_isolated_environment(monkeypatch, environment):
    url = "http://identity.test:8080/jwks"
    assert not Settings(environment=environment).internal_url_allowed(url)
    monkeypatch.setenv("EVENT_SERVICE_ALLOW_INSECURE_INTERNAL_HTTP", "true")
    settings = Settings(environment=environment)
    assert settings.internal_url_allowed(url) == (environment != "demo")
    assert settings.internal_url_allowed("https://identity.test/jwks")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https:///jwks",
        "ftp://id",
        "https://u:p@id",
        "https://id:invalid",
        "https://id:65536",
        "https://[::1",
        "https://id/?q",
        "https://id/#frag",
        "https://id\\else",
        "https://id\nstuff",
    ],
)
def test_invalid_internal_url(url):
    assert not Settings().internal_url_allowed(url)


@pytest.mark.parametrize(
    "override",
    [
        {"jwt_algorithms": ("RS256", "HS256")},
        {"jwt_internal_audience": "ticketera-api"},
        {"jwt_user_audience": " "},
    ],
)
def test_reject_unsafe_jwt_configuration(override):
    with pytest.raises(ValidationError):
        Settings(**override)


def test_sensitive_settings_hidden():
    marker = "fixture-sensitive-value"
    settings = Settings(
        database_url=marker,
        internal_client_secret=marker,
        rabbitmq_url=marker,
        identity_base_url=marker,
        sales_base_url=marker,
        jwt_jwks_url=marker,
    )
    assert marker not in repr(settings) and marker not in str(settings)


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
