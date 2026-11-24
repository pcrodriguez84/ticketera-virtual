"""Migration-only configuration. Importing this module never reads a DSN."""

import os
from dataclasses import dataclass, field

from pydantic import SecretStr
from sqlalchemy.engine import URL, make_url


class MigrationConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class MigrationSettings:
    database_url: SecretStr = field(repr=False)

    @classmethod
    def from_environment(cls) -> "MigrationSettings":
        value = os.environ.get("IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL")
        if not value:
            raise MigrationConfigurationError("Migration database URL is required")
        settings = cls(database_url=SecretStr(value))
        settings.validated_url()
        return settings

    def validated_url(self) -> URL:
        try:
            url = make_url(self.database_url.get_secret_value())
            valid = (
                url.drivername == "postgresql+psycopg"
                and bool(url.host)
                and bool(url.database)
                and bool(url.username)
                and not url.query
            )
        except Exception:
            valid = False
        if not valid:
            raise MigrationConfigurationError(
                "Invalid migration database URL"
            ) from None
        return url
