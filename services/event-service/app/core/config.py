from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVENT_SERVICE_", extra="ignore")

    service_name: str = "event-service"
    environment: Literal["local", "test", "demo"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: str = (
        "postgresql+psycopg://ticketera:ticketera@postgres:5432/ticketera"
    )
    db_schema: str = "events"

    jwt_issuer: str = "ticketera-identity"
    jwt_user_audience: str = "ticketera-api"
    jwt_internal_audience: str = "ticketera-internal"
    jwt_jwks_url: str = ""
    jwt_jwks_timeout_seconds: float = 3.0
    jwt_jwks_cache_ttl_seconds: int = 300
    jwt_algorithms: tuple[str, ...] = ("RS256",)

    sales_base_url: str = "http://sales-service:8000"
    sales_readiness_timeout_seconds: float = 3.0
    service_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
