from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def validate_jwt_timing(ttl_seconds: int, leeway_seconds: int) -> None:
    # Configuration may tighten the approved window, never extend it.
    if (
        type(ttl_seconds) is not int
        or type(leeway_seconds) is not int
        or not 1 <= ttl_seconds <= 900
        or not 0 <= leeway_seconds <= 30
        or leeway_seconds >= ttl_seconds
    ):
        raise ValueError("Invalid JWT timing configuration")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_SERVICE_", extra="ignore")

    service_name: str = "identity-service"
    environment: Literal["local", "test", "demo"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr | None = None
    jwt_private_key_path: str | None = None
    jwt_jwks_path: str | None = None
    jwt_active_kid: str | None = None
    jwt_ttl_seconds: int = 900
    jwt_leeway_seconds: int = 30

    @field_validator("jwt_ttl_seconds", "jwt_leeway_seconds", mode="before")
    @classmethod
    def integer_seconds(cls, value):
        if type(value) is int:
            return value
        if type(value) is str and value.isascii() and value.isdecimal():
            return int(value)
        raise ValueError("JWT timing must be integer seconds")

    @model_validator(mode="after")
    def jwt_timing(self):
        validate_jwt_timing(self.jwt_ttl_seconds, self.jwt_leeway_seconds)
        return self
