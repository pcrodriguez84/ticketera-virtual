"""Closed migration entry point. Docker accreditation is deliberately unwired.

No public callback, supplied Connection, arbitrary URL or kwargs can open a
connection. The trusted inspection adapter must be implemented/reviewed later.
Until then accredit_run always fails; positive paths are exercised ONLY by doubles.
"""

import logging
import os
import sys
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from time import monotonic
from weakref import WeakKeyDictionary

import sqlalchemy as sa
from pydantic import SecretStr
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.pool import NullPool

from app.infrastructure.db import migration_online
from app.infrastructure.db.migration_config import (
    MigrationSettings,
    MigrationTarget,
    reject_libpq_environment,
)
from integration.contracts import (
    CaseName,
    CaseResult,
    CaseStatus,
    CheckName,
    ContractError,
    ErrorCode,
    MigratorSecrets,
    ResourceObservation,
    RunManifest,
    parse_manifest,
    revalidate_model,
    utc_now,
)

HOME_PATH = Path("/run/identity-home")
_TRANSPORT = {
    "connect_timeout": 5,
    "sslmode": "disable",
    "gssencmode": "disable",
    "channel_binding": "disable",
}


class IntegrationError(RuntimeError):
    def __init__(self, code: ErrorCode):
        if type(code) is not ErrorCode:
            code = ErrorCode.INVALID_CONTRACT
        self.code = code
        super().__init__(code.value)


@dataclass(frozen=True, eq=False, slots=True, weakref_slot=True, repr=False)
class _Accreditation:
    pass


_accredited: WeakKeyDictionary[_Accreditation, RunManifest] = WeakKeyDictionary()


def _inspect_created_resources(manifest: RunManifest) -> ResourceObservation:
    # No data-only constructor, environment switch or fixed token replaces this.
    # Future adapter must establish provenance independently of submitted claims.
    raise IntegrationError(ErrorCode.PROVENANCE_UNAVAILABLE)


def _check_observation(manifest: RunManifest):
    observation = _inspect_created_resources(manifest)
    if type(observation) is not ResourceObservation:
        raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)
    observation = revalidate_model(ResourceObservation, observation)
    if (
        observation.resources != manifest.resources
        or observation.run_id != manifest.run_id
        or observation.correlation_id != manifest.correlation_id
        or observation.daemon_sha256 != manifest.daemon_sha256
        or observation.source_sha256 != manifest.source_sha256
        or observation.postgres_ip != manifest.destination.host
        or not timedelta(0)
        <= utc_now() - observation.observed_at
        <= timedelta(seconds=30)
    ):
        raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)


def accredit_run(manifest: RunManifest) -> _Accreditation:
    """Reserved for future trusted inspection. Currently fails closed, no Docker."""
    code = ErrorCode.INVALID_CONTRACT
    try:
        if type(manifest) is not RunManifest:
            raise ContractError()
        manifest = revalidate_model(RunManifest, manifest)
        manifest = parse_manifest(
            manifest.model_dump_json(warnings="error").encode("utf-8")
        )
        _check_observation(manifest)
        capability = _Accreditation()
        _accredited[capability] = manifest
        return capability
    except IntegrationError as error:
        code = error.code
    except Exception:
        pass
    raise IntegrationError(code)


def _client_environment():
    reject_libpq_environment()
    if (
        sys.platform != "linux"
        or os.environ.get("HOME") != str(HOME_PATH)
        or any(
            key in os.environ
            for key in (
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "XDG_CONFIG_HOME",
                "SSL_CERT_FILE",
                "SSL_CERT_DIR",
                "OPENSSL_CONF",
                "KRB5_CONFIG",
                "KRB5CCNAME",
            )
        )
        or HOME_PATH.is_symlink()
        or HOME_PATH.resolve(strict=True) != HOME_PATH
        or not HOME_PATH.is_dir()
        or HOME_PATH.stat().st_uid != os.getuid()
        or HOME_PATH.stat().st_mode & 0o077
        or any(HOME_PATH.iterdir())
    ):
        raise IntegrationError(ErrorCode.UNSAFE_ENVIRONMENT)


def _private_logging():
    for name in (
        "sqlalchemy.engine",
        "sqlalchemy.engine.Engine",
        "sqlalchemy.engine.Engine.identity_b3b",
        "sqlalchemy.pool",
        "sqlalchemy.pool.impl.NullPool.identity_b3b",
        "psycopg",
    ):
        if logging.getLogger(name).isEnabledFor(logging.INFO):
            raise IntegrationError(ErrorCode.UNSAFE_LOGGING)


def _settings(manifest, secrets):
    if type(secrets) is not MigratorSecrets:
        raise ContractError()
    secrets = revalidate_model(MigratorSecrets, secrets)
    if secrets.run_id != manifest.run_id:
        raise ContractError()
    public = manifest.model_dump_json(warnings="error")
    if any(
        value.get_secret_value() in public
        for value in (secrets.password, secrets.fixture_nonce)
    ):
        raise ContractError()
    destination = manifest.destination
    url = sa.URL.create(
        "postgresql+psycopg",
        host=destination.host,
        port=destination.port,
        database=destination.database,
        username=destination.username,
        password=secrets.password.get_secret_value(),
    )
    target = MigrationTarget(
        host=destination.host,
        port=destination.port,
        database=destination.database,
        username=destination.username,
        fixture_owner=destination.fixture_owner,
        run_id=manifest.run_id,
        marker=secrets.fixture_nonce,
    )
    settings = MigrationSettings(SecretStr(url.render_as_string(hide_password=False)))
    settings.validate_target(target)
    args, params = PGDialect_psycopg().create_connect_args(settings.validated_url())
    expected = {
        "host": target.host,
        "port": target.port,
        "dbname": target.database,
        "user": target.username,
        "password": secrets.password.get_secret_value(),
    }
    if args or params != expected or type(params.get("port")) is not int:
        raise ContractError()
    return url, settings, target


def _driver_identity(connection, target):
    info = connection.connection.dbapi_connection.info
    if (
        info.host != target.host
        or info.hostaddr != target.host
        or info.port != target.port
        or info.dbname != target.database
        or info.user != target.username
    ):
        raise IntegrationError(ErrorCode.DRIVER_MISMATCH)


def execute_migration(
    capability, secrets: MigratorSecrets, operation: migration_online.MigrationOperation
) -> CaseResult:
    """Consume one accredited context; never expose a Connection to the caller."""
    engine = connection = None
    code = None
    stage = ErrorCode.INVALID_CONTRACT
    cleanup_failed = False
    started = monotonic()
    try:
        if type(capability) is not _Accreditation or capability not in _accredited:
            raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)
        manifest = _accredited.pop(capability)
        manifest = revalidate_model(RunManifest, manifest)
        manifest = parse_manifest(
            manifest.model_dump_json(warnings="error").encode("utf-8")
        )
        if (
            type(operation) is not migration_online.MigrationOperation
            or operation not in manifest.operations
        ):
            raise ContractError()
        _check_observation(manifest)
        stage = ErrorCode.UNSAFE_ENVIRONMENT
        _client_environment()
        _private_logging()
        stage = ErrorCode.INVALID_CONTRACT
        url, settings, target = _settings(manifest, secrets)
        stage = ErrorCode.CONNECTION_FAILED
        engine = sa.create_engine(
            url,
            poolclass=NullPool,
            echo=False,
            echo_pool=False,
            hide_parameters=True,
            connect_args=dict(_TRANSPORT),
            logging_name="identity_b3b",
            pool_logging_name="identity_b3b",
        )
        connection = engine.connect()
        _driver_identity(connection, target)
        stage = ErrorCode.MIGRATION_FAILED
        migration_online.run_migration(connection, settings, target, operation)
    except IntegrationError as error:
        code = error.code
    except ContractError:
        code = ErrorCode.INVALID_CONTRACT
    except Exception:
        code = stage
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                cleanup_failed = True
        if engine is not None:
            try:
                engine.dispose()
            except Exception:
                cleanup_failed = True
    if cleanup_failed:
        raise IntegrationError(ErrorCode.CLEANUP_FAILED)
    if code is not None:
        # Outside except: no raw exception, DSN, parameters or orig retained.
        raise IntegrationError(code)
    return CaseResult(
        name=CaseName[operation.name],
        status=CaseStatus.PASSED,
        code=ErrorCode.NONE,
        duration_ms=min(int((monotonic() - started) * 1000), 600000),
        checks=tuple(CheckName),
    )
