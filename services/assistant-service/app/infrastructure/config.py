from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ASSISTANT_")

    sync_interval_seconds: int = Field(default=300, gt=0)
    sync_page_size: int = Field(default=50, ge=1, le=100)
    http_timeout_seconds: float = Field(default=3, gt=0, allow_inf_nan=False)
    database_url: SecretStr | None = None
    model_cache_dir: str | None = None
    event_base_url: AnyHttpUrl = AnyHttpUrl("http://event-service:8000")
    sales_base_url: AnyHttpUrl = AnyHttpUrl("http://sales-service:8000")
    jwt_jwks_url: AnyHttpUrl = AnyHttpUrl("http://identity:8001/.well-known/jwks.json")
    jwt_issuer: str = "ticketera-identity"
    jwt_user_audience: str = "ticketera-api"
    sync_backoff_min_seconds: int = Field(default=5, gt=0)
    sync_backoff_max_seconds: int = Field(default=60, gt=0)

    @model_validator(mode="after")
    def validate_sync(self):
        if self.sync_backoff_min_seconds > self.sync_backoff_max_seconds:
            raise ValueError("Backoff mínimo superior al máximo")
        if self.event_base_url.username or self.event_base_url.password:
            raise ValueError("El catálogo exige una URL anónima")
        return self
