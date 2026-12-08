from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

MAX_INTERNAL_TOKEN_TTL = 120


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


def validate_internal_token_ttl(ttl_seconds: int) -> None:
    if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= MAX_INTERNAL_TOKEN_TTL:
        raise ValueError("Invalid internal JWT timing configuration")


class InternalClientSettings(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, hide_input_in_errors=True
    )

    client_secret: SecretStr = Field(alias="clientSecret")
    enabled: bool = True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="IDENTITY_SERVICE_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    service_name: str = "identity-service"
    environment: Literal["local", "test", "demo"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr | None = None
    jwt_private_key_path: str | None = None
    jwt_jwks_path: str | None = None
    jwt_active_kid: str | None = None
    jwt_ttl_seconds: int = 900
    jwt_leeway_seconds: int = 30
    internal_clients: dict[str, InternalClientSettings] = Field(default_factory=dict)
    internal_token_ttl_seconds: int = MAX_INTERNAL_TOKEN_TTL

    @field_validator(
        "jwt_ttl_seconds",
        "jwt_leeway_seconds",
        "internal_token_ttl_seconds",
        mode="before",
    )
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
        validate_internal_token_ttl(self.internal_token_ttl_seconds)
        return self
