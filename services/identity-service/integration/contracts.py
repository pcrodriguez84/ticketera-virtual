"""Closed data contracts. Describing Docker resources is NOT accrediting them."""

import json
from datetime import UTC, datetime, timedelta
from enum import Enum
from ipaddress import IPv4Address, IPv4Network
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.infrastructure.db.migration_online import MigrationOperation

RunId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$", max_length=32)]
DockerId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$", max_length=64)]
Digest = Annotated[
    str, StringConstraints(pattern=r"^sha256:[a-f0-9]{64}$", max_length=71)
]
Version = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$", max_length=11),
]
MAX_MANIFEST_BYTES = 8192


class VerificationOperation(Enum):
    CYCLE = "verify_cycle"
    CATALOG = "verify_catalog"
    CONSTRAINTS = "verify_constraints"
    TYPES_COLLATION = "verify_types_collation"
    READ_ONLY_ISOLATION = "verify_read_only_isolation"
    AUTOGENERATION_DIVERGENCE = "verify_autogeneration_divergence"
    UPGRADE_ROLLBACK = "verify_upgrade_rollback"
    DOWNGRADE_ROLLBACK = "verify_downgrade_rollback"
    UPGRADE_ROLLBACK_AUDIT = "verify_upgrade_rollback_audit"
    DOWNGRADE_ROLLBACK_AUDIT = "verify_downgrade_rollback_audit"
    MARKER_VALID = "verify_marker_valid"
    MARKER_INVALID = "verify_marker_invalid"
    MARKER_ABSENT = "verify_marker_absent"
    MARKER_OWNER = "verify_marker_owner"
    COLUMN_INSERT = "verify_column_insert"
    COLUMN_UPDATE = "verify_column_update"
    COLUMN_REFERENCES = "verify_column_references"
    MAINTAIN = "verify_maintain"
    PUBLIC_COLUMN_UPDATE = "verify_public_column_update"
    INHERITED_COLUMN_UPDATE = "verify_inherited_column_update"
    MEMBERSHIP = "verify_membership"


# A group grants exactly this closed set, never all MigrationOperation values.
_CURRENT_SUBSTEPS = frozenset({MigrationOperation.CURRENT})
_REBUILD_SUBSTEPS = _CURRENT_SUBSTEPS | {
    MigrationOperation.DOWNGRADE,
    MigrationOperation.UPGRADE,
}
_CHECK_SUBSTEPS = _REBUILD_SUBSTEPS | {MigrationOperation.CHECK}
_UPGRADE_SUBSTEPS = _CURRENT_SUBSTEPS | {MigrationOperation.UPGRADE}
VERIFICATION_SUBSTEPS = MappingProxyType(
    {
        VerificationOperation.CYCLE: _CHECK_SUBSTEPS,
        VerificationOperation.CATALOG: _REBUILD_SUBSTEPS,
        VerificationOperation.CONSTRAINTS: _REBUILD_SUBSTEPS,
        VerificationOperation.TYPES_COLLATION: _REBUILD_SUBSTEPS,
        VerificationOperation.READ_ONLY_ISOLATION: _CHECK_SUBSTEPS,
        VerificationOperation.AUTOGENERATION_DIVERGENCE: _CHECK_SUBSTEPS,
        VerificationOperation.UPGRADE_ROLLBACK: _UPGRADE_SUBSTEPS,
        VerificationOperation.DOWNGRADE_ROLLBACK: _REBUILD_SUBSTEPS,
        VerificationOperation.UPGRADE_ROLLBACK_AUDIT: _CURRENT_SUBSTEPS,
        VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT: _CURRENT_SUBSTEPS,
        VerificationOperation.MARKER_VALID: _CURRENT_SUBSTEPS,
        VerificationOperation.MARKER_INVALID: _CURRENT_SUBSTEPS,
        VerificationOperation.MARKER_ABSENT: _CURRENT_SUBSTEPS,
        VerificationOperation.MARKER_OWNER: _CURRENT_SUBSTEPS,
        VerificationOperation.COLUMN_INSERT: _CURRENT_SUBSTEPS,
        VerificationOperation.COLUMN_UPDATE: _CURRENT_SUBSTEPS,
        VerificationOperation.COLUMN_REFERENCES: _CURRENT_SUBSTEPS,
        VerificationOperation.MAINTAIN: _CURRENT_SUBSTEPS,
        VerificationOperation.PUBLIC_COLUMN_UPDATE: _CURRENT_SUBSTEPS,
        VerificationOperation.INHERITED_COLUMN_UPDATE: _CURRENT_SUBSTEPS,
        VerificationOperation.MEMBERSHIP: _CURRENT_SUBSTEPS,
    }
)


class ContractError(ValueError):
    def __init__(self):
        super().__init__("Invalid integration contract")


class ClosedModel(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
        hide_input_in_errors=True,
        validate_default=True,
    )


def utc_now() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError("UTC required")
    return value


def _private_ip(value: str) -> str:
    address = IPv4Address(value)
    if str(address) != value or not any(
        address in IPv4Network(network)
        for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Exclusive private IPv4 required")
    return value


class ExpectedDestination(ClosedModel):
    host: str = Field(max_length=15)
    port: Literal[5432]
    database: str = Field(pattern=r"^identity_b3_test_[a-f0-9]{32}$", max_length=49)
    username: str = Field(pattern=r"^identity_migrator_[a-f0-9]{32}$", max_length=50)
    fixture_owner: str = Field(
        pattern=r"^identity_fixture_[a-f0-9]{32}$", max_length=49
    )

    _host = field_validator("host")(_private_ip)

    @field_validator("port", mode="before")
    @classmethod
    def strict_port(cls, value):
        if type(value) is not int:
            raise ValueError("Integer port required")
        return value


class ResourceSet(ClosedModel):
    postgres_id: DockerId
    runner_id: DockerId
    network_id: DockerId
    postgres_image: Digest
    runner_image: Digest

    @model_validator(mode="after")
    def distinct_ids(self) -> Self:
        if len({self.postgres_id, self.runner_id, self.network_id}) != 3:
            raise ValueError("Distinct resource IDs required")
        return self


class RunManifest(ClosedModel):
    schema_version: Literal["identity-b3b-v1"]
    run_id: RunId
    correlation_id: RunId
    source_sha256: DockerId
    daemon_sha256: DockerId
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    destination: ExpectedDestination
    resources: ResourceSet
    operations: tuple[MigrationOperation | VerificationOperation, ...] = Field(
        min_length=1, max_length=32
    )

    _times = field_validator("issued_at", "expires_at")(_utc)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        now = utc_now()
        if (
            self.correlation_id == self.run_id
            or not self.issued_at <= now < self.expires_at
            or not timedelta(0)
            < self.expires_at - self.issued_at
            <= timedelta(minutes=15)
            or len(set(self.operations)) != len(self.operations)
            or self.destination.database != f"identity_b3_test_{self.run_id}"
            or self.destination.username != f"identity_migrator_{self.run_id}"
            or self.destination.fixture_owner != f"identity_fixture_{self.run_id}"
        ):
            raise ValueError("Inconsistent or expired manifest")
        return self


class MountFact(ClosedModel):
    kind: Literal["tmpfs"]
    destination: Literal[
        "/var/lib/postgresql/data",
        "/run/identity-secrets",
        "/run/identity-home",
        "/tmp",
        "/results",
    ]


class ResourceObservation(ClosedModel):
    """Facts returned by a future trusted inspector, not an authorization object."""

    run_id: RunId
    correlation_id: RunId
    daemon_sha256: DockerId
    source_sha256: DockerId
    observed_at: AwareDatetime
    resources: ResourceSet
    postgres_ip: str = Field(max_length=15)
    subnet: str = Field(max_length=18)
    network_driver: Literal["bridge"]
    internal: bool
    published_ports: tuple[int, ...] = Field(max_length=0)
    postgres_networks: tuple[DockerId, ...] = Field(min_length=1, max_length=1)
    runner_networks: tuple[DockerId, ...] = Field(min_length=1, max_length=1)
    network_members: tuple[DockerId, ...] = Field(min_length=2, max_length=2)
    postgres_mounts: tuple[MountFact, ...] = Field(min_length=1, max_length=3)
    runner_mounts: tuple[MountFact, ...] = Field(min_length=1, max_length=4)

    _time = field_validator("observed_at")(_utc)
    _ip = field_validator("postgres_ip")(_private_ip)

    @model_validator(mode="after")
    def exclusive(self) -> Self:
        network = IPv4Network(self.subnet, strict=True)
        address = IPv4Address(self.postgres_ip)
        if (
            not self.internal
            or str(network) != self.subnet
            or not 16 <= network.prefixlen <= 29
            or address not in network
            or address in (network.network_address, network.broadcast_address)
            or self.postgres_networks != (self.resources.network_id,)
            or self.runner_networks != (self.resources.network_id,)
            or set(self.network_members)
            != {self.resources.postgres_id, self.resources.runner_id}
        ):
            raise ValueError("Exclusive network required")
        pg = tuple(m.destination for m in self.postgres_mounts)
        runner = tuple(m.destination for m in self.runner_mounts)
        if (
            len(set(pg)) != len(pg)
            or len(set(runner)) != len(runner)
            or not {"/var/lib/postgresql/data", "/run/identity-secrets"} <= set(pg)
            or not set(pg)
            <= {"/var/lib/postgresql/data", "/run/identity-secrets", "/tmp"}
            or not {"/run/identity-home", "/tmp", "/results"} <= set(runner)
            or not set(runner)
            <= {"/run/identity-home", "/tmp", "/results", "/run/identity-secrets"}
        ):
            raise ValueError("Temporary mounts required")
        return self


class MigratorSecrets(ClosedModel):
    run_id: RunId
    password: SecretStr = Field(repr=False, exclude=True)
    fixture_nonce: SecretStr = Field(repr=False, exclude=True)

    @field_validator("password", "fixture_nonce", mode="before")
    @classmethod
    def wrapped(cls, value):
        if type(value) is not SecretStr:
            raise ValueError("Secret wrapper required")
        return value

    @field_validator("password", "fixture_nonce")
    @classmethod
    def bounded_secret(cls, value):
        raw = value.get_secret_value()
        if not 32 <= len(raw) <= 128 or any(not 33 <= ord(c) <= 126 for c in raw):
            raise ValueError("Invalid integration secret")
        return value

    @model_validator(mode="after")
    def separated(self) -> Self:
        if self.password == self.fixture_nonce:
            raise ValueError("Separate secrets required")
        return self


class ErrorCode(Enum):
    NONE = "none"
    INVALID_CONTRACT = "invalid_contract"
    PROVENANCE_UNAVAILABLE = "provenance_unavailable"
    UNTRUSTED_CONTEXT = "untrusted_context"
    UNSAFE_ENVIRONMENT = "unsafe_environment"
    UNSAFE_LOGGING = "unsafe_logging"
    CONNECTION_FAILED = "connection_failed"
    DRIVER_MISMATCH = "driver_mismatch"
    MIGRATION_FAILED = "migration_failed"
    VERIFICATION_FAILED = "verification_failed"
    UNAUTHORIZED_SUBSTEP = "unauthorized_substep"
    ROLLBACK_AUDIT_REJECTED = "rollback_audit_rejected"
    CLEANUP_FAILED = "cleanup_failed"
    INVALID_EVIDENCE = "invalid_evidence"


class CaseName(Enum):
    UPGRADE = "upgrade_head"
    DOWNGRADE = "downgrade_base"
    CURRENT = "current"
    CHECK = "check"
    PRECONNECTION = "preconnection"
    CYCLE = "verify_cycle"
    CATALOG = "verify_catalog"
    CONSTRAINTS = "verify_constraints"
    TYPES_COLLATION = "verify_types_collation"
    READ_ONLY_ISOLATION = "verify_read_only_isolation"
    AUTOGENERATION_DIVERGENCE = "verify_autogeneration_divergence"
    UPGRADE_ROLLBACK = "verify_upgrade_rollback"
    DOWNGRADE_ROLLBACK = "verify_downgrade_rollback"
    UPGRADE_ROLLBACK_AUDIT = "verify_upgrade_rollback_audit"
    DOWNGRADE_ROLLBACK_AUDIT = "verify_downgrade_rollback_audit"
    MARKER_VALID = "verify_marker_valid"
    MARKER_INVALID = "verify_marker_invalid"
    MARKER_ABSENT = "verify_marker_absent"
    MARKER_OWNER = "verify_marker_owner"
    COLUMN_INSERT = "verify_column_insert"
    COLUMN_UPDATE = "verify_column_update"
    COLUMN_REFERENCES = "verify_column_references"
    MAINTAIN = "verify_maintain"
    PUBLIC_COLUMN_UPDATE = "verify_public_column_update"
    INHERITED_COLUMN_UPDATE = "verify_inherited_column_update"
    MEMBERSHIP = "verify_membership"


class CaseStatus(Enum):
    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"


class CheckName(Enum):
    EXPLICIT_PARAMETERS = "explicit_parameters"
    DRIVER_IDENTITY = "driver_identity"
    COORDINATOR = "coordinator"
    CONNECTION_CLOSED = "connection_closed"
    ENGINE_DISPOSED = "engine_disposed"


class CaseResult(ClosedModel):
    name: CaseName
    status: CaseStatus
    code: ErrorCode
    duration_ms: int = Field(ge=0, le=600000)
    checks: tuple[CheckName, ...] = Field(max_length=5)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.name.name not in {
            "UPGRADE",
            "DOWNGRADE",
            "CURRENT",
            "CHECK",
            "PRECONNECTION",
        }:
            raise ValueError("Migration result required")
        if (self.status is CaseStatus.PASSED) != (self.code is ErrorCode.NONE) or len(
            set(self.checks)
        ) != len(self.checks):
            raise ValueError("Inconsistent result")
        if self.status is CaseStatus.PASSED and (
            self.name is CaseName.PRECONNECTION or set(self.checks) != set(CheckName)
        ):
            raise ValueError("Completed execution checks required")
        return self


class VerificationAssertion(Enum):
    VERSIONED = "versioned"
    IDEMPOTENT = "idempotent"
    SCHEMA_PRESERVED = "schema_preserved"
    FOREIGN_ISOLATION = "foreign_isolation"
    CATALOG = "catalog"
    NO_CASCADE = "no_cascade"
    PK = "primary_keys"
    FK = "foreign_keys"
    UNIQUE = "unique"
    CHECK = "checks"
    NOT_NULL = "not_null"
    UUID = "uuid"
    TIMESTAMPTZ = "timestamptz"
    COLLATION = "collation_c"
    UNICODE = "unicode"
    CASE_SENSITIVE = "case_sensitive"
    READ_ONLY = "read_only"
    NO_DIFF = "no_diff"
    ATOMIC_UPGRADE = "atomic_upgrade"
    ATOMIC_DOWNGRADE = "atomic_downgrade"
    VERSION_ROLLBACK = "version_rollback"
    MARKER_ACCEPTED = "marker_accepted"
    MARKER_REJECTED = "marker_rejected"
    EXCESSIVE_ACL = "excessive_acl"
    COORDINATOR_REJECTED = "coordinator_rejected"
    EMPTY_BASE = "empty_base"
    COMMITTED_VERSION_DATA = "committed_version_data"
    DIVERGENCE_DETECTED = "divergence_detected"
    RESTORED = "restored"
    ROLLBACK_STATE_MATCH = "rollback_state_match"
    FRESH_CONNECTION = "fresh_connection"


def required_assertions(
    operation: VerificationOperation,
) -> tuple[VerificationAssertion, ...]:
    if type(operation) is not VerificationOperation:
        raise ValueError("Verification operation required")
    a = VerificationAssertion
    groups = {
        VerificationOperation.CYCLE: (
            a.VERSIONED,
            a.IDEMPOTENT,
            a.SCHEMA_PRESERVED,
            a.FOREIGN_ISOLATION,
        ),
        VerificationOperation.CATALOG: (a.CATALOG, a.NO_CASCADE),
        VerificationOperation.CONSTRAINTS: (
            a.PK,
            a.FK,
            a.UNIQUE,
            a.CHECK,
            a.NOT_NULL,
            a.NO_CASCADE,
        ),
        VerificationOperation.TYPES_COLLATION: (
            a.UUID,
            a.TIMESTAMPTZ,
            a.COLLATION,
            a.UNICODE,
            a.CASE_SENSITIVE,
        ),
        VerificationOperation.READ_ONLY_ISOLATION: (
            a.READ_ONLY,
            a.FOREIGN_ISOLATION,
            a.NO_DIFF,
        ),
        VerificationOperation.AUTOGENERATION_DIVERGENCE: (
            a.DIVERGENCE_DETECTED,
            a.RESTORED,
            a.NO_DIFF,
            a.FOREIGN_ISOLATION,
        ),
        VerificationOperation.UPGRADE_ROLLBACK: (a.ATOMIC_UPGRADE, a.VERSION_ROLLBACK),
        VerificationOperation.DOWNGRADE_ROLLBACK: (
            a.ATOMIC_DOWNGRADE,
            a.VERSION_ROLLBACK,
        ),
        VerificationOperation.UPGRADE_ROLLBACK_AUDIT: (
            a.EMPTY_BASE,
            a.SCHEMA_PRESERVED,
            a.CATALOG,
            a.ROLLBACK_STATE_MATCH,
            a.FRESH_CONNECTION,
            a.FOREIGN_ISOLATION,
        ),
        VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT: (
            a.COMMITTED_VERSION_DATA,
            a.VERSIONED,
            a.CATALOG,
            a.ROLLBACK_STATE_MATCH,
            a.FRESH_CONNECTION,
            a.FOREIGN_ISOLATION,
        ),
        VerificationOperation.MARKER_VALID: (a.MARKER_ACCEPTED,),
    }
    if operation in (
        VerificationOperation.MARKER_INVALID,
        VerificationOperation.MARKER_ABSENT,
        VerificationOperation.MARKER_OWNER,
    ):
        return (a.MARKER_REJECTED,)
    return groups.get(operation, (a.EXCESSIVE_ACL, a.COORDINATOR_REJECTED))


class VerificationResult(ClosedModel):
    name: CaseName
    status: CaseStatus
    code: ErrorCode
    duration_ms: int = Field(ge=0, le=600000)
    checks: tuple[CheckName, ...] = Field(max_length=5)
    assertions: tuple[VerificationAssertion, ...] = Field(max_length=8)

    @model_validator(mode="after")
    def completed(self) -> Self:
        operation = VerificationOperation(self.name.value)
        if (
            (self.status is CaseStatus.PASSED) != (self.code is ErrorCode.NONE)
            or len(set(self.checks)) != len(self.checks)
            or len(set(self.assertions)) != len(self.assertions)
        ):
            raise ValueError("Inconsistent verification result")
        if self.status is CaseStatus.PASSED and (
            set(self.checks) != set(CheckName)
            or self.assertions != required_assertions(operation)
        ):
            raise ValueError("Complete executed assertions required")
        if self.status is CaseStatus.BLOCKED and (self.assertions or self.checks):
            raise ValueError("Blocked case cannot claim execution")
        return self


class RuntimeVersions(ClosedModel):
    python: Version
    alembic: Version
    sqlalchemy: Version
    psycopg: Version

    @field_validator("python")
    @classmethod
    def python312(cls, value):
        if not value.startswith("3.12."):
            raise ValueError("Python 3.12 required")
        return value


class RollbackSnapshot(ClosedModel):
    """Private comparison material, not a wire/evidence result; no rows or SQL."""

    tables_sha256: DockerId
    relations_sha256: DockerId
    columns_sha256: DockerId
    constraints_sha256: DockerId
    namespaces_sha256: DockerId
    version_sha256: DockerId
    users_sha256: DockerId
    roles_sha256: DockerId
    foreign_sha256: DockerId
    users_count: int | None = Field(ge=0)
    roles_count: int | None = Field(ge=0)


class RunEvidence(ClosedModel):
    schema_version: Literal["identity-b3b-evidence-v1"]
    run_id: RunId
    correlation_id: RunId
    source_sha256: DockerId
    postgres_id: DockerId
    runner_id: DockerId
    network_id: DockerId
    versions: RuntimeVersions
    cases: tuple[CaseResult | VerificationResult, ...] = Field(
        min_length=1, max_length=32
    )

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if (
            self.run_id == self.correlation_id
            or len({self.postgres_id, self.runner_id, self.network_id}) != 3
            or len({case.name for case in self.cases}) != len(self.cases)
        ):
            raise ValueError("Inconsistent evidence")
        return self


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError()
        result[key] = value
    return result


def _reject_constant(value):
    raise ContractError()


def validate_json(model, payload: bytes, limit: int):
    """Bounded wire validation; never return raw Pydantic/JSON exceptions."""
    try:
        if type(payload) is not bytes or not 0 < len(payload) <= limit:
            raise ContractError()
        json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        return model.model_validate_json(payload)
    except Exception:
        pass
    raise ContractError()


def parse_manifest(payload: bytes) -> RunManifest:
    return validate_json(RunManifest, payload, MAX_MANIFEST_BYTES)


def revalidate_model(model, value):
    """Reject model_construct/model_copy bypasses before any serialization."""
    if (
        type(value) is not model
        or set(value.__dict__) != set(model.model_fields)
        or value.__pydantic_extra__
    ):
        raise ContractError()
    return model.model_validate(value)
