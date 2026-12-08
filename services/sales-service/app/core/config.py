from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SALES_SERVICE_", extra="ignore")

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
    event_service_timeout_seconds: float = Field(default=3.0, gt=0)
    service_token: str = ""

    inventory_seat_batch_size: int = Field(default=1000, ge=1)
    reservation_ttl_seconds: int = Field(default=600, ge=1)
    reservation_expiration_batch_size: int = Field(default=100, ge=1)
    reservation_expiration_poll_seconds: float = Field(default=5.0, gt=0)
    payment_simulation_approve: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
