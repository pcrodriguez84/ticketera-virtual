"""Closed migration entry point. Docker accreditation is deliberately unwired.

No public callback, supplied Connection, arbitrary URL or kwargs can open a
connection. The trusted inspection adapter must be implemented/reviewed later.
Until then accredit_run always fails; positive paths are exercised ONLY by doubles.
"""

import logging
import os
import sys
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from time import monotonic
from weakref import ReferenceType, WeakKeyDictionary, ref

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
    VERIFICATION_SUBSTEPS,
    CaseName,
    CaseResult,
    CaseStatus,
    CheckName,
    ContractError,
    ErrorCode,
    MigratorSecrets,
    ResourceObservation,
    RollbackSnapshot,
    RunManifest,
    VerificationOperation,
    VerificationResult,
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
_execution_lock = Lock()


@dataclass(frozen=True, repr=False)
class _RollbackExpectation:
    snapshot: RollbackSnapshot
    origin: ReferenceType
    backend_pid: int
    expires_at: datetime


@dataclass(repr=False)
class _VerificationProgress:
    denied: bool = False
    pending: RollbackSnapshot | None = None
    audit_verified: bool = False


@dataclass(frozen=True, repr=False)
class _VerificationScope:
    operation: VerificationOperation
    connection: object
    settings: MigrationSettings
    target: MigrationTarget
    manifest: RunManifest
    expectation: _RollbackExpectation | None
    progress: _VerificationProgress = field(default_factory=_VerificationProgress)


_active_verification: ContextVar[_VerificationScope | None] = ContextVar(
    "identity_integration_verification", default=None
)
_rollback_expectations: dict[tuple, _RollbackExpectation] = {}
_ROLLBACK_AUDITS = {
    VerificationOperation.UPGRADE_ROLLBACK_AUDIT: (
        VerificationOperation.UPGRADE_ROLLBACK
    ),
    VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT: (
        VerificationOperation.DOWNGRADE_ROLLBACK
    ),
}


def _rollback_key(manifest, operation):
    r, d = manifest.resources, manifest.destination
    return (
        manifest.run_id,
        manifest.correlation_id,
        manifest.source_sha256,
        manifest.daemon_sha256,
        r.postgres_id,
        r.runner_id,
        r.network_id,
        r.postgres_image,
        r.runner_image,
        d.host,
        d.port,
        d.database,
        d.username,
        d.fixture_owner,
        operation,
    )


def _prepare_rollback(manifest, operation):
    for key, expectation in tuple(_rollback_expectations.items()):
        if utc_now() >= expectation.expires_at:
            del _rollback_expectations[key]
    if operation in _ROLLBACK_AUDITS.values():
        # A failed rerun must never leave an earlier successful receipt usable.
        _rollback_expectations.pop(_rollback_key(manifest, operation), None)
    if operation in _ROLLBACK_AUDITS:
        expectation = _rollback_expectations.pop(
            _rollback_key(manifest, _ROLLBACK_AUDITS[operation]), None
        )
        if expectation is None:
            raise IntegrationError(ErrorCode.ROLLBACK_AUDIT_REJECTED)
        return expectation
    return None


def _scope():
    scope = _active_verification.get()
    if type(scope) is not _VerificationScope:
        raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)
    if utc_now() >= scope.manifest.expires_at:
        scope.progress.denied = True
        raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)
    return scope


def _target_identity(target):
    return (
        target.host,
        target.port,
        target.database,
        target.username,
        target.fixture_owner,
        target.run_id,
    )


def _authorize_substep(connection, settings, target, operation):
    scope = _scope()
    if type(target) is not MigrationTarget:
        scope.progress.denied = True
        raise IntegrationError(ErrorCode.UNAUTHORIZED_SUBSTEP)
    permitted_target = target is scope.target or (
        scope.operation is VerificationOperation.MARKER_INVALID
        and _target_identity(target) == _target_identity(scope.target)
    )
    if (
        connection is not scope.connection
        or settings is not scope.settings
        or not permitted_target
        or type(operation) is not migration_online.MigrationOperation
        or operation not in VERIFICATION_SUBSTEPS[scope.operation]
    ):
        scope.progress.denied = True
        raise IntegrationError(ErrorCode.UNAUTHORIZED_SUBSTEP)


def _stage_rollback_snapshot(snapshot):
    scope = _scope()
    if (
        scope.operation not in _ROLLBACK_AUDITS.values()
        or scope.progress.pending is not None
    ):
        raise IntegrationError(ErrorCode.ROLLBACK_AUDIT_REJECTED)
    scope.progress.pending = revalidate_model(RollbackSnapshot, snapshot)


def _verify_rollback_snapshot(snapshot):
    scope = _scope()
    expectation = scope.expectation
    if (
        scope.operation not in _ROLLBACK_AUDITS
        or expectation is None
        or expectation.origin() is scope.connection
        or _rollback_backend_pid(scope.connection) == expectation.backend_pid
        or revalidate_model(RollbackSnapshot, snapshot) != expectation.snapshot
    ):
        raise IntegrationError(ErrorCode.ROLLBACK_AUDIT_REJECTED)
    scope.progress.audit_verified = True


def _rollback_backend_pid(connection):
    pid = connection.connection.dbapi_connection.info.backend_pid
    if type(pid) is not int or pid <= 0:
        raise IntegrationError(ErrorCode.ROLLBACK_AUDIT_REJECTED)
    return pid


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


def _verification(connection, settings, target, operation):
    # Static dispatch only. These modules define fixed SQL assertions, not a
    # registry of caller-provided callbacks or statements.
    from integration import (
        test_migration_transactions,
        test_migrations_postgres,
        test_postgres_constraints,
        test_postgres_privileges,
    )

    if operation in (
        VerificationOperation.UPGRADE_ROLLBACK,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        VerificationOperation.UPGRADE_ROLLBACK_AUDIT,
        VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,
    ):
        return test_migration_transactions._run(connection, settings, target, operation)
    if operation in (
        VerificationOperation.CONSTRAINTS,
        VerificationOperation.TYPES_COLLATION,
    ):
        return test_postgres_constraints._run(connection, settings, target, operation)
    if operation in (
        VerificationOperation.CYCLE,
        VerificationOperation.CATALOG,
        VerificationOperation.READ_ONLY_ISOLATION,
        VerificationOperation.AUTOGENERATION_DIVERGENCE,
    ):
        return test_migrations_postgres._run(connection, settings, target, operation)
    return test_postgres_privileges._run(connection, settings, target, operation)


def _execute(capability, secrets, operation):
    if not _execution_lock.acquire(blocking=False):
        raise IntegrationError(ErrorCode.UNSAFE_ENVIRONMENT)
    try:
        return _execute_locked(capability, secrets, operation)
    finally:
        _execution_lock.release()


def _execute_locked(capability, secrets, operation):
    """Single lifecycle for both closed operation families; no public Connection."""
    engine = connection = None
    code = None
    stage = ErrorCode.INVALID_CONTRACT
    cleanup_failed = False
    started = monotonic()
    assertions = None
    scope = None
    pending_pid = None
    try:
        if type(capability) is not _Accreditation or capability not in _accredited:
            raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)
        manifest = _accredited.pop(capability)
        manifest = revalidate_model(RunManifest, manifest)
        manifest = parse_manifest(
            manifest.model_dump_json(warnings="error").encode("utf-8")
        )
        if (
            type(operation)
            not in (migration_online.MigrationOperation, VerificationOperation)
            or operation not in manifest.operations
        ):
            raise ContractError()
        expectation = _prepare_rollback(manifest, operation)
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
        if type(operation) is migration_online.MigrationOperation:
            stage = ErrorCode.MIGRATION_FAILED
            migration_online.run_migration(connection, settings, target, operation)
        else:
            stage = ErrorCode.VERIFICATION_FAILED
            scope = _VerificationScope(
                operation, connection, settings, target, manifest, expectation
            )
            token = _active_verification.set(scope)
            try:
                assertions = _verification(connection, settings, target, operation)
                _scope()
                if scope.progress.denied:
                    raise IntegrationError(ErrorCode.UNAUTHORIZED_SUBSTEP)
                if operation in _ROLLBACK_AUDITS and not scope.progress.audit_verified:
                    raise IntegrationError(ErrorCode.ROLLBACK_AUDIT_REJECTED)
                if operation in _ROLLBACK_AUDITS.values():
                    if scope.progress.pending is None:
                        raise IntegrationError(ErrorCode.ROLLBACK_AUDIT_REJECTED)
                    pending_pid = _rollback_backend_pid(connection)
            finally:
                _active_verification.reset(token)
    except IntegrationError as error:
        code = error.code
    except ContractError:
        code = ErrorCode.INVALID_CONTRACT
    except Exception:
        code = stage
    finally:
        try:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    cleanup_failed = True
        finally:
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
    try:
        fields = {
            "name": CaseName[operation.name],
            "status": CaseStatus.PASSED,
            "code": ErrorCode.NONE,
            "duration_ms": min(int((monotonic() - started) * 1000), 600000),
            "checks": tuple(CheckName),
        }
        if type(operation) is VerificationOperation:
            result = VerificationResult(**fields, assertions=assertions)
            if operation in _ROLLBACK_AUDITS.values():
                if (
                    utc_now() >= manifest.expires_at
                    or len(_rollback_expectations) >= 32
                ):
                    raise ContractError()
                _rollback_expectations[_rollback_key(manifest, operation)] = (
                    _RollbackExpectation(
                        scope.progress.pending,
                        ref(connection),
                        pending_pid,
                        manifest.expires_at,
                    )
                )
            return result
        return CaseResult(**fields)
    except Exception:
        pass
    raise IntegrationError(ErrorCode.VERIFICATION_FAILED)


def execute_migration(
    capability, secrets: MigratorSecrets, operation: migration_online.MigrationOperation
) -> CaseResult:
    if type(operation) is not migration_online.MigrationOperation:
        raise IntegrationError(ErrorCode.INVALID_CONTRACT)
    return _execute(capability, secrets, operation)


def execute_verification(
    capability, secrets: MigratorSecrets, operation: VerificationOperation
) -> VerificationResult:
    if type(operation) is not VerificationOperation:
        raise IntegrationError(ErrorCode.INVALID_CONTRACT)
    return _execute(capability, secrets, operation)
