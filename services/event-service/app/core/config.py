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


@lru_cache
def get_settings() -> Settings:
    return Settings()
