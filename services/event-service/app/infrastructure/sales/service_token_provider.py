from app.core.config import Settings
from app.core.errors import AppError


class ConfiguredServiceTokenProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def get_token(self) -> str:
        token = self._settings.service_token.strip()
        if not token:
            raise AppError(
                status_code=503,
                code="SERVICE_AUTH_UNAVAILABLE",
                message="Service authentication unavailable",
            )
        return token
