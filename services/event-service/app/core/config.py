from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EVENT_SERVICE_", extra="ignore", hide_input_in_errors=True
    )

    service_name: str = "event-service"
    environment: Literal["local", "test", "demo"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: str = Field(
        default="postgresql+psycopg://ticketera:ticketera@postgres:5432/ticketera",
        repr=False,
    )
    db_schema: str = "events"

    catalog_cache_enabled: bool = Field(False, validation_alias="CATALOG_CACHE_ENABLED")
    catalog_cache_ttl_seconds: int = Field(
        30, gt=0, validation_alias="CATALOG_CACHE_TTL_SECONDS"
    )
    catalog_cache_host: str = Field(
        "catalog-redis", min_length=1, validation_alias="CATALOG_CACHE_HOST"
    )
    catalog_cache_port: int = Field(
        6379, ge=1, le=65535, validation_alias="CATALOG_CACHE_PORT"
    )
    catalog_cache_timeout_ms: int = Field(
        100, gt=0, le=100, validation_alias="CATALOG_CACHE_TIMEOUT_MS"
    )

    jwt_issuer: str = "ticketera-identity"
    jwt_user_audience: str = "ticketera-api"
    jwt_internal_audience: str = "ticketera-internal"
    jwt_jwks_url: str = Field(default="", repr=False)
    jwt_jwks_timeout_seconds: float = Field(default=3.0, gt=0, allow_inf_nan=False)
    jwt_jwks_cache_ttl_seconds: int = 300
    jwt_algorithms: tuple[str, ...] = ("RS256",)

    sales_base_url: str = Field(default="https://sales-service:8000", repr=False)
    sales_readiness_timeout_seconds: float = Field(
        default=3.0, gt=0, allow_inf_nan=False
    )
    identity_base_url: str = Field(default="", repr=False)
    allow_insecure_internal_http: bool = False
    internal_client_secret: SecretStr | None = Field(default=None, repr=False)
    identity_token_timeout_seconds: float = Field(
        default=3.0, gt=0, allow_inf_nan=False
    )

    @model_validator(mode="after")
    def validate_jwt_policy(self):
        if self.jwt_algorithms != ("RS256",):
            raise ValueError("Only RS256 is accepted")
        if (
            not all(
                a.strip() for a in (self.jwt_user_audience, self.jwt_internal_audience)
            )
            or self.jwt_user_audience == self.jwt_internal_audience
        ):
            raise ValueError(
                "User and internal audiences must be nonempty and distinct"
            )
        return self

    def internal_url_allowed(self, url: str) -> bool:
        if any(c.isspace() or ord(c) < 32 or c in "\\?#\x7f" for c in url):
            return False
        try:
            parts = urlsplit(url)
            _ = parts.port  # urlsplit defers port validation
        except ValueError:
            return False
        return bool(
            parts.hostname
            and parts.username is None
            and not parts.query
            and not parts.fragment
            and (
                parts.scheme == "https"
                or (
                    parts.scheme == "http"
                    and self.allow_insecure_internal_http
                    and self.environment in ("local", "test")
                )
            )
        )

    rabbitmq_url: str = Field(
        default="amqp://guest:guest@rabbitmq:5672/%2F", repr=False
    )
    rabbitmq_exchange: str = "ticketera.events"
    rabbitmq_exchange_type: str = "topic"
    rabbitmq_routing_key: str = "event.published.v1"
    rabbitmq_publish_timeout_seconds: float = 5.0
    # pika BlockingConnection has no independent publisher-confirm timeout; this
    # value is retained for configuration compatibility and operator visibility.
    rabbitmq_confirm_timeout_seconds: float = 5.0
    rabbitmq_mandatory: bool = True

    outbox_batch_size: int = Field(default=20, ge=1, le=500)
    outbox_poll_interval_seconds: float = Field(default=2.0, gt=0)
    outbox_lock_timeout_seconds: float = Field(default=60.0, gt=0)
    outbox_max_attempts: int = Field(default=10, ge=1)
    outbox_backoff_base_seconds: float = Field(default=5.0, gt=0)
    outbox_backoff_max_seconds: float = Field(default=300.0, gt=0)
    outbox_backoff_jitter_seconds: float = Field(default=1.0, ge=0)
    outbox_worker_id: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
