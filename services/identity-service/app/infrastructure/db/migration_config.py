"""Migration-only configuration. Importing this module never reads a DSN."""

import os
from dataclasses import dataclass, field

from pydantic import SecretStr
from sqlalchemy.engine import URL, make_url


class MigrationConfigurationError(ValueError):
    pass


def reject_libpq_environment() -> None:
    """Defense in depth; the future connector must call this BEFORE connecting.

    Reject all PG* keys, including empty values, rather than maintain a partial
    list of libpq overrides. Never include their names or values in errors.
    """
    if any(key.upper().startswith("PG") for key in os.environ):
        raise MigrationConfigurationError("Inherited libpq configuration rejected")


def _single_host(host):
    return (
        isinstance(host, str)
        and bool(host)
        and not any(character.isspace() or character in ",/\\" for character in host)
    )


@dataclass(frozen=True)
class MigrationTarget:
    """Expected fixture identity, supplied by a separately verified provisioner.

    This describes an expectation, not proof of Docker provenance or permission
    to connect. The coordinator never opens connections.
    """

    host: str
    port: int
    database: str
    username: str
    fixture_owner: str
    run_id: str
    marker: SecretStr = field(repr=False)

    def __post_init__(self):
        names = (
            self.host,
            self.database,
            self.username,
            self.fixture_owner,
            self.run_id,
        )
        if (
            any(not isinstance(value, str) or not value.strip() for value in names)
            or type(self.port) is not int
            or not 1 <= self.port <= 65535
            or self.fixture_owner == self.username
            or not isinstance(self.marker, SecretStr)
            or not self.marker.get_secret_value()
            or not _single_host(self.host)
        ):
            raise MigrationConfigurationError("Incomplete migration target")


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
                and _single_host(url.host)
                and bool(url.database)
                and bool(url.username)
                and bool(url.password)
                and url.port is not None
                and 1 <= url.port <= 65535
                and not url.query
            )
        except Exception:
            valid = False
        if not valid:
            raise MigrationConfigurationError(
                "Invalid migration database URL"
            ) from None
        return url

    def validate_target(self, target: MigrationTarget) -> None:
        reject_libpq_environment()
        validate_target_url(self.validated_url(), target)


def validate_target_url(url: URL, target: MigrationTarget) -> None:
    if type(target) is not MigrationTarget or (
        url.drivername != "postgresql+psycopg"
        or url.host != target.host
        or url.port != target.port
        or url.database != target.database
        or url.username != target.username
        or url.query
    ):
        raise MigrationConfigurationError("Migration destination mismatch")
