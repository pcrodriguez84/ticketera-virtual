from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SALES_SERVICE_", extra="ignore", hide_input_in_errors=True
    )

    service_name: str = "sales-service"
    environment: Literal["local", "test", "demo"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: str = (
        "postgresql+psycopg://ticketera:ticketera@postgres:5432/ticketera"
    )
    db_schema: str = "sales"

    jwt_issuer: str = "ticketera-identity"
    jwt_user_audience: str = "ticketera-api"
    jwt_internal_audience: str = "ticketera-internal"
    jwt_jwks_url: str = ""
    jwt_jwks_timeout_seconds: float = Field(default=3.0, gt=0)
    jwt_jwks_cache_ttl_seconds: int = Field(default=300, ge=0)
    jwt_algorithms: tuple[str, ...] = ("RS256",)

    event_service_base_url: str = "http://event-service:8000"
    event_service_timeout_seconds: float = Field(default=3.0, gt=0, allow_inf_nan=False)
    identity_base_url: str = ""
    internal_client_secret: SecretStr | None = Field(default=None, repr=False)
    identity_token_timeout_seconds: float = Field(
        default=3.0, gt=0, allow_inf_nan=False
    )
    allow_insecure_internal_http: bool = False

    inventory_seat_batch_size: int = Field(default=1000, ge=1)
    reservation_ttl_seconds: int = Field(default=600, ge=1)
    reservation_expiration_batch_size: int = Field(default=100, ge=1)
    reservation_expiration_poll_seconds: float = Field(default=5.0, gt=0)
    payment_simulation_approve: bool = True

    rabbitmq_url: SecretStr | None = Field(default=None, repr=False)
    rabbitmq_queue: str = "sales.event-published"
    consumer_max_attempts: int = Field(default=3, ge=1, le=10)
    consumer_retry_backoff_seconds: float = Field(
        default=0.25, gt=0, allow_inf_nan=False
    )
    consumer_reconnect_seconds: float = Field(default=2.0, gt=0, allow_inf_nan=False)
    consumer_process_events_timeout_seconds: float = Field(
        default=1.0, gt=0, allow_inf_nan=False
    )
    consumer_health_file: str = "/tmp/sales-event-consumer.health"
    consumer_health_max_age_seconds: float = Field(
        default=10.0, gt=0, allow_inf_nan=False
    )

    @model_validator(mode="after")
    def validate_auth_separation(self):
        if self.jwt_user_audience == self.jwt_internal_audience:
            raise ValueError("User and internal audiences must be different")
        if self.jwt_algorithms != ("RS256",):
            raise ValueError("Only RS256 is accepted")
        return self

    def internal_url_allowed(self, url: str) -> bool:
        try:
            parts = urlsplit(url)
            # Validate the port explicitly; urlsplit defers some errors.
            _ = parts.port
        except ValueError:
            return False
        secure = parts.scheme == "https"
        isolated_http = (
            parts.scheme == "http"
            and self.allow_insecure_internal_http
            and self.environment in ("local", "test")
        )
        return bool(
            parts.hostname
            and parts.username is None
            and parts.password is None
            and not parts.query
            and not parts.fragment
            and (secure or isolated_http)
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
