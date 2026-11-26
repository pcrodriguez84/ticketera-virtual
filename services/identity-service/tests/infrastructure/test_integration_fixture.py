"""B3-B1b.2 is verified with SQL plans, doubles and blocked child interpreters."""

import subprocess
import sys
import traceback
from dataclasses import FrozenInstanceError, replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from alembic.operations import ops
from pydantic import SecretStr, ValidationError
from test_integration_connections import accredited as accredited
from test_integration_connections import forbid_network as forbid_network
from test_integration_connections import home as home
from test_integration_connections import manifest as manifest
from test_integration_connections import observation as observation
from test_integration_connections import result_evidence as result_evidence
from test_integration_connections import secrets as secrets
from test_integration_connections import transport as transport

from app.infrastructure.db import migration_scope
from app.infrastructure.db.migration_online import MigrationOperation
from integration import connections, evidence, fixture
from integration import test_migration_transactions as transaction_cases
from integration import test_migrations_postgres as migration_cases
from integration import test_postgres_constraints as constraint_cases
from integration import test_postgres_privileges as privilege_cases
from integration.contracts import (
    VERIFICATION_SUBSTEPS,
    CaseName,
    CaseResult,
    CaseStatus,
    CheckName,
    ContractError,
    ErrorCode,
    RollbackSnapshot,
    RunManifest,
    VerificationAssertion,
    VerificationOperation,
    VerificationResult,
    parse_manifest,
    required_assertions,
)
from integration.fixture import (
    AdminPhase,
    AdminScope,
    FixtureScenario,
    build_bootstrap_plan,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated_rollback_expectations():
    connections._rollback_expectations.clear()
    try:
        yield
    finally:
        connections._rollback_expectations.clear()
    assert connections._active_verification.get() is None


def _snapshot(**changes):
    fields = {
        name: "f" * 64
        for name in RollbackSnapshot.model_fields
        if name not in ("users_count", "roles_count")
    }
    return RollbackSnapshot(**{**fields, "users_count": 1, "roles_count": 3, **changes})


def _fresh_connection(monkeypatch, transport, pid=202):
    fresh = type(transport.connection)()
    fresh.connection.dbapi_connection.info = SimpleNamespace(
        **{**vars(transport.info), "backend_pid": pid}
    )
    transport.connection = fresh

    def connect():
        transport.events.append("connect")
        return fresh

    monkeypatch.setattr(transport.engine, "connect", connect)
    return fresh


def _record_rollback(monkeypatch, manifest, secrets, transport, operation, snapshot):
    transport.info.backend_pid = 101

    def perform(connection, settings, target, selected):
        connections._stage_rollback_snapshot(snapshot)
        return required_assertions(selected)

    monkeypatch.setattr(transaction_cases, "_run", perform)
    capability = connections.accredit_run(_manifest(manifest, (operation,)))
    result = connections.execute_verification(capability, secrets, operation)
    assert result.status is CaseStatus.PASSED
    assert connections._active_verification.get() is None


def _manifest(manifest, operations):
    return RunManifest.model_validate(
        manifest.model_copy(update={"operations": tuple(operations)})
    )


def _render(plan):
    return tuple((step, *step._materialize()) for step in plan.steps)


def test_bootstrap_scope_order_and_roles(manifest, secrets):
    plan = build_bootstrap_plan(manifest, secrets)
    rendered = _render(plan)
    statements = tuple(query.as_string(None) for _, query, _ in rendered)
    phases = [step.phase for step, _, _ in rendered]
    assert phases == sorted(phases, key=list(AdminPhase).index)
    assert len(set(vars(plan.roles).values()) - {None}) == 4
    assert plan.roles.migrator == manifest.destination.username
    assert plan.roles.administrator != plan.roles.migrator
    assert plan.roles.control_owner != plan.roles.migrator
    assert all(
        step.scope is AdminScope.CLUSTER
        for step in plan.steps
        if step.phase in (AdminPhase.ROLES, AdminPhase.DATABASE)
    )
    assert all(
        step.autocommit is (step.phase is AdminPhase.DATABASE) for step in plan.steps
    )
    assert sum(step.autocommit for step in plan.steps) == 1
    assert sum(statement.startswith("CREATE DATABASE") for statement in statements) == 1
    assert any(
        f'OWNER "{plan.roles.administrator}"' in statement for statement in statements
    )
    assert any(
        f'CREATE SCHEMA "identity" AUTHORIZATION "{plan.roles.migrator}"' in statement
        for statement in statements
    )
    assert not any("CREATE TABLE identity." in statement for statement in statements)
    for role in (plan.roles.control_owner, plan.roles.decoy_owner, plan.roles.migrator):
        declaration = next(
            statement
            for statement in statements
            if statement.startswith(f'CREATE ROLE "{role}"')
        )
        for flag in (
            "NOSUPERUSER",
            "NOCREATEDB",
            "NOCREATEROLE",
            "NOREPLICATION",
            "NOBYPASSRLS",
        ):
            assert flag in declaration
    assert not any("SECURITY DEFINER" in statement.upper() for statement in statements)
    assert not any(
        "GRANT MAINTAIN" in statement or "GRANT UPDATE(" in statement
        for statement in statements
    )


def test_marker_and_public_privileges(manifest, secrets):
    plan = build_bootstrap_plan(manifest, secrets)
    rendered = _render(plan)
    statements = [query.as_string(None) for _, query, _ in rendered]
    marker = next(
        statement
        for statement in statements
        if "CREATE TABLE identity_fixture.marker" in statement
    )
    assert "PRIMARY KEY DEFAULT 1 CHECK (singleton = 1)" in marker
    assert 'nonce text COLLATE "C" NOT NULL' in marker
    inserts = [
        (statement, params)
        for (_, query, params), statement in zip(rendered, statements, strict=True)
        if statement.startswith("INSERT INTO identity_fixture.marker")
    ]
    assert len(inserts) == 1
    assert inserts[0][0].count("%s") == 2
    assert inserts[0][1] == (manifest.run_id, secrets.fixture_nonce.get_secret_value())
    assert any(
        "REVOKE ALL ON DATABASE" in statement and "FROM PUBLIC" in statement
        for statement in statements
    )
    assert "REVOKE CREATE ON SCHEMA public FROM PUBLIC" in statements
    assert any(
        "GRANT SELECT ON identity_fixture.marker" in statement
        for statement in statements
    )
    assert not any(
        "GRANT INSERT ON identity_fixture" in statement for statement in statements
    )
    for schema in ("events", "sales"):
        assert any(
            f'CREATE TABLE "{schema}".probe' in statement for statement in statements
        )
        assert any(
            f'CREATE TABLE "{schema}".alembic_version' in statement
            for statement in statements
        )
        assert not any(
            f"SELECT * FROM {schema}" in statement for statement in statements
        )
    assert all("identity.alembic_version" not in statement for statement in statements)


def test_plan_representations_and_bound_values_are_private(manifest, secrets):
    plan = build_bootstrap_plan(manifest, secrets)
    public = repr(plan) + repr(plan.steps) + repr(plan.outline())
    assert secrets.password.get_secret_value() not in public
    assert secrets.fixture_nonce.get_secret_value() not in public
    assert not hasattr(plan, "execute")
    assert not hasattr(fixture, "create_engine")
    for step in plan.steps:
        if step._password_role is None:
            assert secrets.password.get_secret_value() not in step._sql.as_string(None)
            assert secrets.fixture_nonce.get_secret_value() not in step._sql.as_string(
                None
            )


def test_bootstrap_rejects_public_correlation_as_secret(manifest, secrets):
    altered = secrets.model_copy(
        update={"fixture_nonce": SecretStr(manifest.correlation_id)}
    )
    with pytest.raises(ContractError):
        build_bootstrap_plan(manifest, altered)


def test_password_utility_ddl_uses_safe_literal(manifest, secrets):
    attack = "synthetic';DROP/**/DATABASE/**/shared;--" + "x" * 32
    changed = secrets.model_copy(update={"password": SecretStr(attack)})
    plan = build_bootstrap_plan(manifest, changed)
    step = next(step for step in plan.steps if step._password_role)
    query, parameters = step._materialize()
    rendered = query.as_string(None)
    assert parameters == ()
    assert "synthetic'';DROP/**/DATABASE/**/shared;--" in rendered
    assert rendered.startswith(
        f'ALTER ROLE "{manifest.destination.username}" PASSWORD '
    )
    assert rendered.endswith("'")
    assert attack not in repr(step)


@pytest.mark.parametrize(
    "scenario,operation,sql_fragment",
    [
        (
            FixtureScenario.COLUMN_INSERT,
            VerificationOperation.COLUMN_INSERT,
            "GRANT INSERT(payload)",
        ),
        (
            FixtureScenario.COLUMN_UPDATE,
            VerificationOperation.COLUMN_UPDATE,
            "GRANT UPDATE(payload)",
        ),
        (
            FixtureScenario.COLUMN_REFERENCES,
            VerificationOperation.COLUMN_REFERENCES,
            "GRANT REFERENCES(payload)",
        ),
        (FixtureScenario.MAINTAIN, VerificationOperation.MAINTAIN, "GRANT MAINTAIN"),
        (
            FixtureScenario.PUBLIC_COLUMN_UPDATE,
            VerificationOperation.PUBLIC_COLUMN_UPDATE,
            "TO PUBLIC",
        ),
        (
            FixtureScenario.INHERITED_COLUMN_UPDATE,
            VerificationOperation.INHERITED_COLUMN_UPDATE,
            "WITH INHERIT TRUE, SET FALSE",
        ),
        (
            FixtureScenario.MEMBERSHIP,
            VerificationOperation.MEMBERSHIP,
            "WITH INHERIT FALSE, SET FALSE",
        ),
    ],
)
def test_negative_grants_are_prepared_before_runner(
    manifest, secrets, scenario, operation, sql_fragment
):
    plan = build_bootstrap_plan(_manifest(manifest, (operation,)), secrets, scenario)
    statements = [
        step._materialize()[0].as_string(None)
        for step in plan.steps
        if step.phase is AdminPhase.NEGATIVE_SCENARIO
    ]
    assert any(sql_fragment in statement for statement in statements)
    with pytest.raises(ContractError):
        build_bootstrap_plan(manifest, secrets, scenario)


@pytest.mark.parametrize(
    "scenario,operation",
    [
        (FixtureScenario.MARKER_ABSENT, VerificationOperation.MARKER_ABSENT),
        (FixtureScenario.MARKER_OWNER, VerificationOperation.MARKER_OWNER),
    ],
)
def test_negative_marker_fixtures_are_explicit(manifest, secrets, scenario, operation):
    plan = build_bootstrap_plan(_manifest(manifest, (operation,)), secrets, scenario)
    statements = [step._materialize()[0].as_string(None) for step in plan.steps]
    if scenario is FixtureScenario.MARKER_ABSENT:
        assert not any(
            statement.startswith("INSERT INTO identity_fixture.marker")
            for statement in statements
        )
    else:
        assert (
            f'ALTER TABLE identity_fixture.marker OWNER TO "{plan.roles.decoy_owner}"'
            in statements
        )


def test_plan_errors_are_not_exposed(monkeypatch, manifest, secrets):
    def fail(*args, **kwargs):
        raise RuntimeError(secrets.password.get_secret_value())

    monkeypatch.setattr(fixture.sql, "Identifier", fail)
    with pytest.raises(ContractError) as caught:
        build_bootstrap_plan(manifest, secrets)
    assert caught.value.__cause__ is caught.value.__context__ is None
    assert secrets.password.get_secret_value() not in "".join(
        traceback.format_exception(caught.value)
    )


@pytest.mark.parametrize("operation", list(VerificationOperation))
def test_closed_verification_dispatch_and_single_use(
    monkeypatch, manifest, accredited, secrets, home, transport, operation
):
    calls = []

    def perform(connection, settings, target, selected):
        assert connection is transport.connection
        assert selected in (operation, connections._ROLLBACK_AUDITS.get(operation))
        calls.append(selected)
        if selected in connections._ROLLBACK_AUDITS.values():
            connections._stage_rollback_snapshot(_snapshot())
        elif selected in connections._ROLLBACK_AUDITS:
            connections._verify_rollback_snapshot(_snapshot())
        return required_assertions(selected)

    for module in (
        migration_cases,
        constraint_cases,
        transaction_cases,
        privilege_cases,
    ):
        monkeypatch.setattr(module, "_run", perform)
    transport.info.backend_pid = 101
    if operation in connections._ROLLBACK_AUDITS:
        predecessor = connections._ROLLBACK_AUDITS[operation]
        capability = connections.accredit_run(_manifest(manifest, (predecessor,)))
        connections.execute_verification(capability, secrets, predecessor)
        _fresh_connection(monkeypatch, transport)
        transport.events.clear()
        calls.clear()
    capability = connections.accredit_run(_manifest(manifest, (operation,)))
    result = connections.execute_verification(capability, secrets, operation)
    assert type(result) is VerificationResult
    assert result.name is CaseName[operation.name]
    assert result.status is CaseStatus.PASSED
    assert result.assertions == required_assertions(operation)
    assert calls == [operation]
    assert transport.events == ["create_engine", "connect", "close", "dispose"]
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(capability, secrets, operation)
    assert caught.value.code is ErrorCode.UNTRUSTED_CONTEXT


def test_verification_without_permission_consumes_capability(
    accredited, secrets, home, transport
):
    capability = accredited[0]
    with pytest.raises(connections.IntegrationError):
        connections.execute_verification(
            capability, secrets, VerificationOperation.CATALOG
        )
    assert transport.events == []
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(capability, secrets, MigrationOperation.UPGRADE)
    assert caught.value.code is ErrorCode.UNTRUSTED_CONTEXT


@pytest.mark.parametrize(
    "operation", ["verify_catalog", True, MigrationOperation.CURRENT, object()]
)
def test_verification_rejects_free_or_wrong_family_operations(
    accredited, secrets, transport, operation
):
    with pytest.raises(connections.IntegrationError):
        connections.execute_verification(accredited[0], secrets, operation)
    assert transport.events == []


def test_verification_keeps_environment_guard(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    capability = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    monkeypatch.setenv("PGHOSTADDR", "sensitive-value")
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            capability, secrets, VerificationOperation.CATALOG
        )
    assert caught.value.code is ErrorCode.UNSAFE_ENVIRONMENT
    assert transport.events == []


def test_verification_keeps_logging_guard(
    caplog, manifest, accredited, secrets, home, transport
):
    import logging

    capability = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine.Engine.identity_b3b")
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            capability, secrets, VerificationOperation.CATALOG
        )
    assert caught.value.code is ErrorCode.UNSAFE_LOGGING
    assert transport.events == []


def test_verification_keeps_effective_endpoint_guard(
    manifest, accredited, secrets, home, transport
):
    capability = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    transport.info.hostaddr = "172.28.0.3"
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            capability, secrets, VerificationOperation.CATALOG
        )
    assert caught.value.code is ErrorCode.DRIVER_MISMATCH
    assert transport.events == ["create_engine", "connect", "close", "dispose"]


def test_verification_failure_and_cleanup_are_sanitized(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    def fail(*args):
        raise RuntimeError(
            secrets.password.get_secret_value()
            + secrets.fixture_nonce.get_secret_value()
        )

    monkeypatch.setattr(migration_cases, "_run", fail)
    capability = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            capability, secrets, VerificationOperation.CATALOG
        )
    assert caught.value.code is ErrorCode.VERIFICATION_FAILED
    assert caught.value.__context__ is caught.value.__cause__ is None
    assert secrets.password.get_secret_value() not in "".join(
        traceback.format_exception(caught.value)
    )
    assert transport.events[-2:] == ["close", "dispose"]


def test_unexecuted_verification_cannot_pass(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    monkeypatch.setattr(migration_cases, "_run", lambda *args: ())
    capability = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    with pytest.raises(connections.IntegrationError):
        connections.execute_verification(
            capability, secrets, VerificationOperation.CATALOG
        )
    assert transport.events[-2:] == ["close", "dispose"]


@pytest.mark.parametrize("status", [CaseStatus.PASSED, CaseStatus.BLOCKED])
def test_result_contract_does_not_turn_missing_checks_into_success(status):
    with pytest.raises(ValidationError):
        VerificationResult(
            name=CaseName.CATALOG,
            status=status,
            code=ErrorCode.NONE
            if status is CaseStatus.PASSED
            else ErrorCode.PROVENANCE_UNAVAILABLE,
            duration_ms=0,
            checks=(),
            assertions=()
            if status is CaseStatus.PASSED
            else required_assertions(VerificationOperation.CATALOG),
        )
    with pytest.raises(ValidationError):
        CaseResult(
            name=CaseName.CATALOG,
            status=CaseStatus.PASSED,
            code=ErrorCode.NONE,
            duration_ms=0,
            checks=tuple(CheckName),
        )


def test_extended_evidence_roundtrip_and_no_secret(result_evidence, secrets):
    cases = tuple(
        VerificationResult(
            name=CaseName[operation.name],
            status=CaseStatus.PASSED,
            code=ErrorCode.NONE,
            duration_ms=1,
            checks=tuple(CheckName),
            assertions=required_assertions(operation),
        )
        for operation in VerificationOperation
    )
    result = result_evidence.model_copy(update={"cases": cases})
    serialized = evidence.serialize_evidence(result, secrets)
    assert len(serialized) < evidence.MAX_EVIDENCE_BYTES
    parsed = evidence.parse_evidence(serialized, secrets)
    assert len(parsed.cases) == len(VerificationOperation)
    assert serialized == evidence.serialize_evidence(parsed, secrets)
    assert secrets.fixture_nonce.get_secret_value().encode() not in serialized


def test_baseline_manifest_and_evidence_remain_compatible(
    manifest, result_evidence, secrets
):
    assert parse_manifest(manifest.model_dump_json().encode()) == manifest
    assert (
        evidence.parse_evidence(
            evidence.serialize_evidence(result_evidence, secrets), secrets
        )
        == result_evidence
    )


def test_constraint_matrix_declares_all_required_failures(monkeypatch):
    expected = []
    writes = []
    monkeypatch.setattr(
        constraint_cases,
        "_write",
        lambda connection, query, values: writes.append((query, values)),
    )
    monkeypatch.setattr(
        constraint_cases,
        "_expect_sqlstate",
        lambda connection, query, values, state: expected.append(
            (query, values, state)
        ),
    )
    constraint_cases._constraint_cases(object())
    states = [state for _, _, state in expected]
    assert states.count("23505") == 3
    assert states.count("23503") == 2
    assert states.count("23502") == 7
    assert states.count("23514") == 5
    assert states.count("22001") == 1
    assert any(values.get("display_name") == "é" * 120 for _, values in writes)
    assert all("CASCADE" not in query.upper() for query, _ in writes)


def test_probe_transaction_always_rolls_back():
    events = []

    class Transaction:
        def rollback(self):
            events.append("rollback")

    class Connection:
        def begin(self):
            events.append("begin")
            return Transaction()

    with pytest.raises(RuntimeError), constraint_cases._rollback_probe(Connection()):
        raise RuntimeError("synthetic failure")
    assert events == ["begin", "rollback"]


@pytest.mark.parametrize("expected", ["23505", "23503"])
def test_constraint_savepoint_and_error_sanitization(monkeypatch, secrets, expected):
    events = []

    class Origin(Exception):
        sqlstate = "23505"

    class Savepoint:
        def __enter__(self):
            events.append("savepoint")

        def __exit__(self, *args):
            events.append("rollback")

    class Connection:
        def begin_nested(self):
            return Savepoint()

    def fail(*args):
        raise sa.exc.IntegrityError(
            "synthetic", {}, Origin(secrets.password.get_secret_value())
        )

    monkeypatch.setattr(constraint_cases, "_write", fail)
    if expected == "23505":
        constraint_cases._expect_sqlstate(Connection(), "synthetic", {}, expected)
    else:
        with pytest.raises(migration_cases.VerificationFailure) as caught:
            constraint_cases._expect_sqlstate(Connection(), "synthetic", {}, expected)
        assert caught.value.__context__ is caught.value.__cause__ is None
        assert secrets.password.get_secret_value() not in str(caught.value)
    assert events == ["savepoint", "rollback"]


def test_audit_alone_does_not_claim_induced_rollback():
    a = VerificationAssertion
    assert a.ATOMIC_UPGRADE in required_assertions(
        VerificationOperation.UPGRADE_ROLLBACK
    )
    assert a.ATOMIC_UPGRADE not in required_assertions(
        VerificationOperation.UPGRADE_ROLLBACK_AUDIT
    )
    assert a.ATOMIC_DOWNGRADE not in required_assertions(
        VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
    )


def test_known_fault_occurs_only_after_selected_table():
    events = []

    def original(self, name):
        events.append(name)

    induced = transaction_cases._after_table(original, "users")
    induced(None, "other")
    with pytest.raises(transaction_cases._InducedFailure):
        induced(None, "users")
    assert events == ["other", "users"]


def test_failure_after_version_runs_original_before_raising():
    events = []
    induced = transaction_cases._after_version(
        lambda self, **kwargs: events.append("versioned")
    )
    with pytest.raises(transaction_cases._InducedFailure):
        induced(None)
    assert events == ["versioned"]


def test_wrong_errors_cannot_count_as_expected_rejection(monkeypatch):
    def fail(*args):
        raise RuntimeError("unrelated failure")

    monkeypatch.setattr(privilege_cases, "_migrate", fail)
    with pytest.raises(RuntimeError):
        privilege_cases._expect_coordinator_rejected(
            object(), None, None, ("Migration role privileges rejected",)
        )


def test_privilege_queries_include_actual_origin_checks():
    source = Path(privilege_cases.__file__).read_text()
    for token in (
        "has_any_column_privilege",
        "has_table_privilege",
        "aclexplode",
        "acl.grantee=0",
        "inherit_option",
        "set_option",
    ):
        assert token in source
    assert "statement=" not in str(connections.execute_verification.__annotations__)


def test_substep_policy_is_total_closed_and_immutable():
    assert set(VERIFICATION_SUBSTEPS) == set(VerificationOperation)
    current = frozenset({MigrationOperation.CURRENT})
    rebuild = current | {MigrationOperation.DOWNGRADE, MigrationOperation.UPGRADE}
    for operation, allowed in VERIFICATION_SUBSTEPS.items():
        assert type(allowed) is frozenset
        if operation in (
            VerificationOperation.CYCLE,
            VerificationOperation.READ_ONLY_ISOLATION,
            VerificationOperation.AUTOGENERATION_DIVERGENCE,
        ):
            assert allowed == rebuild | {MigrationOperation.CHECK}
        elif operation in (
            VerificationOperation.CATALOG,
            VerificationOperation.CONSTRAINTS,
            VerificationOperation.TYPES_COLLATION,
            VerificationOperation.DOWNGRADE_ROLLBACK,
        ):
            assert allowed == rebuild
        elif operation is VerificationOperation.UPGRADE_ROLLBACK:
            assert allowed == current | {MigrationOperation.UPGRADE}
        else:
            assert allowed == current
    with pytest.raises(TypeError):
        VERIFICATION_SUBSTEPS[VerificationOperation.CATALOG] = frozenset(
            MigrationOperation
        )


def test_substep_without_context_never_reaches_coordinator(monkeypatch):
    calls = []
    monkeypatch.setattr(
        migration_cases, "run_migration", lambda *args: calls.append(args)
    )
    with pytest.raises(connections.IntegrationError) as caught:
        migration_cases._migrate(None, None, None, MigrationOperation.CURRENT)
    assert caught.value.code is ErrorCode.UNTRUSTED_CONTEXT
    assert calls == []


@pytest.mark.parametrize(
    "fault",
    [
        "substep",
        "connection",
        "settings",
        "target",
        "expired",
        "elevation",
        "suppressed",
    ],
)
def test_scoped_substeps_cannot_expand_authority(
    monkeypatch, manifest, accredited, secrets, home, transport, fault
):
    coordinator = []
    monkeypatch.setattr(
        migration_cases, "run_migration", lambda *args: coordinator.append(args)
    )

    def perform(connection, settings, target, operation):
        if fault == "expired":
            monkeypatch.setattr(
                connections,
                "utc_now",
                lambda: manifest.expires_at + timedelta(seconds=1),
            )
        if fault == "elevation":
            with pytest.raises(FrozenInstanceError):
                connections._active_verification.get().operation = (
                    VerificationOperation.CYCLE
                )
        substep = (
            MigrationOperation.CHECK
            if fault in ("substep", "suppressed", "elevation")
            else MigrationOperation.CURRENT
        )
        candidate = object() if fault == "connection" else connection
        candidate_settings = object() if fault == "settings" else settings
        candidate_target = (
            replace(target, marker=SecretStr("synthetic-incorrect-marker-" + "z" * 32))
            if fault == "target"
            else target
        )
        if fault == "suppressed":
            with pytest.raises(connections.IntegrationError):
                migration_cases._migrate(
                    candidate, candidate_settings, candidate_target, substep
                )
        else:
            migration_cases._migrate(
                candidate, candidate_settings, candidate_target, substep
            )
        return required_assertions(operation)

    monkeypatch.setattr(migration_cases, "_run", perform)
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    with pytest.raises(connections.IntegrationError):
        connections.execute_verification(cap, secrets, VerificationOperation.CATALOG)
    assert coordinator == []
    assert connections._active_verification.get() is None
    assert not connections._execution_lock.locked()
    assert transport.events[-2:] == ["close", "dispose"]


@pytest.mark.parametrize("interrupted", [False, True])
def test_substep_context_is_cleared_on_error_or_interrupt(
    monkeypatch, manifest, accredited, secrets, home, transport, interrupted
):
    def fail(*args):
        raise KeyboardInterrupt() if interrupted else RuntimeError("synthetic failure")

    monkeypatch.setattr(migration_cases, "run_migration", fail)

    def perform(connection, settings, target, operation):
        migration_cases._migrate(
            connection, settings, target, MigrationOperation.CURRENT
        )

    monkeypatch.setattr(migration_cases, "_run", perform)
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    with pytest.raises(
        KeyboardInterrupt if interrupted else connections.IntegrationError
    ):
        connections.execute_verification(cap, secrets, VerificationOperation.CATALOG)
    assert connections._active_verification.get() is None
    assert not connections._execution_lock.locked()


def test_permitted_substeps_use_bound_connection_and_coordinator(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    calls = []
    monkeypatch.setattr(
        migration_cases, "run_migration", lambda *args: calls.append(args)
    )

    def perform(connection, settings, target, operation):
        for action in (
            MigrationOperation.CURRENT,
            MigrationOperation.DOWNGRADE,
            MigrationOperation.UPGRADE,
        ):
            migration_cases._migrate(connection, settings, target, action)
        return required_assertions(operation)

    monkeypatch.setattr(migration_cases, "_run", perform)
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.CATALOG,))
    )
    assert (
        connections.execute_verification(
            cap, secrets, VerificationOperation.CATALOG
        ).status
        is CaseStatus.PASSED
    )
    assert [call[3] for call in calls] == [
        MigrationOperation.CURRENT,
        MigrationOperation.DOWNGRADE,
        MigrationOperation.UPGRADE,
    ]
    assert all(call[0] is transport.connection for call in calls)
    assert connections._active_verification.get() is None


def _nullable_drift_error(column="display_name"):
    change = ops.AlterColumnOp(
        "users",
        column,
        schema="identity",
        existing_nullable=True,
        modify_nullable=False,
    )
    container = ops.UpgradeOps(
        [ops.ModifyTableOps("users", [change], schema="identity")]
    )
    migration_scope.validate_operations(container)


@pytest.mark.parametrize(
    "failure",
    [
        "expected",
        "no_diff",
        "generic_value",
        "sql",
        "attestation",
        "wrong_column",
        "restore",
        "final_check",
        "state",
        "foreign",
    ],
)
def test_controlled_divergence_restores_and_requires_specific_autogen_rejection(
    monkeypatch, failure
):
    events = []

    class Transaction:
        def __enter__(self):
            events.append("begin")

        def __exit__(self, kind, *args):
            events.append("rollback" if kind else "commit")

    class Connection:
        def begin(self):
            return Transaction()

        def execute(self, statement):
            sql = str(statement)
            events.append("restore" if "SET NOT NULL" in sql else "diverge")
            if failure == "restore" and "SET NOT NULL" in sql:
                raise RuntimeError("synthetic restoration failure")

    checks = []

    def migrate(connection, settings, target, operation):
        checks.append(operation)
        events.append("check")
        if len(checks) == 2:
            if failure in ("expected", "restore", "final_check", "state", "foreign"):
                _nullable_drift_error()
            elif failure == "wrong_column":
                _nullable_drift_error("email")
            elif failure == "generic_value":
                raise ValueError("Unsupported or destructive autogenerated operation")
            elif failure == "sql":
                raise sa.exc.ProgrammingError(
                    "synthetic SQL", {}, RuntimeError("synthetic error")
                )
            elif failure == "attestation":
                raise connections.migration_online.OnlineMigrationError(
                    "Migration fixture marker rejected"
                )
        if len(checks) == 3 and failure == "final_check":
            raise RuntimeError("synthetic final check failure")

    monkeypatch.setattr(
        migration_cases, "_rebuild", lambda *args: events.append("rebuild")
    )
    monkeypatch.setattr(
        migration_cases, "_seed_synthetic", lambda *args: events.append("seed_commit")
    )
    monkeypatch.setattr(migration_cases, "_migrate", migrate)
    snapshots = []
    foreign_snapshots = []

    def state(*args):
        snapshots.append(True)
        return (
            "changed" if failure == "state" and len(snapshots) > 1 else "unchanged",
        )

    def foreign(*args):
        foreign_snapshots.append(True)
        return (
            "changed"
            if failure == "foreign" and len(foreign_snapshots) > 1
            else "foreign_unchanged",
        )

    monkeypatch.setattr(migration_cases, "_state", state)
    monkeypatch.setattr(migration_cases, "_catalog", foreign)
    if failure == "expected":
        migration_cases._autogeneration_divergence(Connection(), None, None)
    else:
        expected_error = {
            "no_diff": migration_cases.VerificationFailure,
            "generic_value": ValueError,
            "wrong_column": ValueError,
            "sql": sa.exc.ProgrammingError,
            "attestation": connections.migration_online.OnlineMigrationError,
            "restore": RuntimeError,
            "final_check": RuntimeError,
            "state": migration_cases.VerificationFailure,
            "foreign": migration_cases.VerificationFailure,
        }[failure]
        with pytest.raises(expected_error):
            migration_cases._autogeneration_divergence(Connection(), None, None)
    assert events[:3] == ["rebuild", "seed_commit", "check"]
    assert "diverge" in events and "restore" in events
    assert events.index("diverge") < events.index("restore")
    if failure != "restore":
        assert checks == [MigrationOperation.CHECK] * 3


def test_read_only_group_seeds_and_commits_before_snapshots(monkeypatch):
    events = []
    inserted = []

    class Transaction:
        def __enter__(self):
            events.append("seed_begin")

        def __exit__(self, kind, *args):
            events.append("seed_commit")

    class Connection:
        def begin(self):
            return Transaction()

    def snapshot(*args):
        assert "seed_commit" in events
        assert len(inserted) == 4
        events.append("snapshot")
        return ("catalog", "version", ((1, "user_hash"), (3, "roles_hash")))

    monkeypatch.setattr(
        migration_cases, "_rebuild", lambda *args: events.append("rebuild")
    )
    monkeypatch.setattr(
        constraint_cases,
        "_write",
        lambda conn, query, values: inserted.append((query, values)),
    )
    monkeypatch.setattr(migration_cases, "_state", snapshot)
    monkeypatch.setattr(migration_cases, "_catalog", lambda *args: ("foreign",))
    monkeypatch.setattr(
        migration_cases,
        "_migrate",
        lambda conn, settings, target, operation: events.append(operation),
    )
    result = migration_cases._run(
        Connection(), None, None, VerificationOperation.READ_ONLY_ISOLATION
    )
    assert result == required_assertions(VerificationOperation.READ_ONLY_ISOLATION)
    assert events.index("seed_commit") < events.index("snapshot")
    assert {values["role"] for _, values in inserted[1:]} == {
        "ADMIN",
        "EVENT_OWNER",
        "CUSTOMER",
    }
    assert (
        events.count(MigrationOperation.CURRENT)
        == events.count(MigrationOperation.CHECK)
        == 1
    )


@pytest.mark.parametrize(
    "audit",
    [
        VerificationOperation.UPGRADE_ROLLBACK_AUDIT,
        VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,
    ],
)
def test_audit_without_successful_origin_is_rejected_before_engine(
    manifest, accredited, secrets, home, transport, audit
):
    cap = connections.accredit_run(_manifest(manifest, (audit,)))
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(cap, secrets, audit)
    assert caught.value.code is ErrorCode.ROLLBACK_AUDIT_REJECTED
    assert transport.events == []


@pytest.mark.parametrize("field", list(RollbackSnapshot.model_fields))
def test_new_connection_audit_rejects_any_persisted_state_difference(
    monkeypatch, manifest, accredited, secrets, home, transport, field
):
    baseline = _snapshot()
    _record_rollback(
        monkeypatch,
        manifest,
        secrets,
        transport,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        baseline,
    )
    _fresh_connection(monkeypatch, transport)
    difference = {
        field: 2
        if field == "users_count"
        else 4
        if field == "roles_count"
        else "e" * 64
    }

    def audit(*args):
        connections._verify_rollback_snapshot(baseline.model_copy(update=difference))
        return required_assertions(VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT)

    monkeypatch.setattr(transaction_cases, "_run", audit)
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,))
    )
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
        )
    assert caught.value.code is ErrorCode.ROLLBACK_AUDIT_REJECTED
    assert connections._rollback_expectations == {}


@pytest.mark.parametrize(
    "fault", ["same_connection", "same_backend", "unverified_handler"]
)
def test_audit_requires_fresh_connection_and_actual_comparison(
    monkeypatch, manifest, accredited, secrets, home, transport, fault
):
    baseline = _snapshot()
    _record_rollback(
        monkeypatch,
        manifest,
        secrets,
        transport,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        baseline,
    )
    if fault == "same_connection":
        transport.info.backend_pid = 202
    else:
        _fresh_connection(
            monkeypatch, transport, pid=101 if fault == "same_backend" else 202
        )

    def audit(*args):
        if fault != "unverified_handler":
            connections._verify_rollback_snapshot(baseline)
        return required_assertions(VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT)

    monkeypatch.setattr(transaction_cases, "_run", audit)
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,))
    )
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
        )
    assert caught.value.code is ErrorCode.ROLLBACK_AUDIT_REJECTED


@pytest.mark.parametrize(
    "failure", ["error", "interrupt", "cleanup", "incomplete_state"]
)
def test_failed_origin_never_publishes_audit_expectation(
    monkeypatch, manifest, accredited, secrets, home, transport, failure
):
    transport.info.backend_pid = 101

    def origin(*args):
        if failure != "incomplete_state":
            connections._stage_rollback_snapshot(_snapshot())
        if failure == "error":
            raise RuntimeError("synthetic failure")
        if failure == "interrupt":
            raise KeyboardInterrupt()
        return required_assertions(VerificationOperation.DOWNGRADE_ROLLBACK)

    monkeypatch.setattr(transaction_cases, "_run", origin)
    if failure == "cleanup":
        transport.connection.close_error = RuntimeError("synthetic close failure")
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.DOWNGRADE_ROLLBACK,))
    )
    with pytest.raises(
        KeyboardInterrupt if failure == "interrupt" else connections.IntegrationError
    ):
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK
        )
    assert connections._rollback_expectations == {}
    assert connections._active_verification.get() is None


def test_rollback_expectation_is_private_and_not_evidence(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    baseline = _snapshot()
    _record_rollback(
        monkeypatch,
        manifest,
        secrets,
        transport,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        baseline,
    )
    expectation = next(iter(connections._rollback_expectations.values()))
    assert type(expectation.snapshot) is RollbackSnapshot
    assert secrets.password.get_secret_value() not in repr(expectation)
    assert secrets.fixture_nonce.get_secret_value() not in baseline.model_dump_json()
    with pytest.raises(ContractError):
        evidence.serialize_evidence(baseline, secrets)


def test_audit_expectation_is_bound_to_source_identity(
    monkeypatch, manifest, observation, accredited, secrets, home, transport
):
    _record_rollback(
        monkeypatch,
        manifest,
        secrets,
        transport,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        _snapshot(),
    )
    changed = _manifest(
        manifest, (VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,)
    ).model_copy(update={"source_sha256": "e" * 64})
    monkeypatch.setattr(
        connections,
        "_inspect_created_resources",
        lambda claim: observation.model_copy(
            update={"source_sha256": claim.source_sha256}
        ),
    )
    cap = connections.accredit_run(changed)
    transport.events.clear()
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
        )
    assert caught.value.code is ErrorCode.ROLLBACK_AUDIT_REJECTED
    assert transport.events == []


def test_snapshot_records_constraints_data_and_namespace_fingerprints(monkeypatch):
    catalog = (("relation",), ("column",), ("CHECK (synthetic)",), ("identity_owner",))
    monkeypatch.setattr(transaction_cases, "_catalog", lambda conn, schemas: catalog)
    monkeypatch.setattr(
        transaction_cases, "_version", lambda conn: ((migration_cases.REVISION,),)
    )
    monkeypatch.setattr(
        transaction_cases,
        "_tables",
        lambda conn: (("alembic_version",), ("user_roles",), ("users",)),
    )
    monkeypatch.setattr(
        transaction_cases,
        "_data_fingerprints",
        lambda conn: (((1, "user_digest"),), ((3, "roles_digest"),)),
    )
    snapshot = transaction_cases._rollback_snapshot(object())
    assert snapshot.users_count == 1 and snapshot.roles_count == 3
    assert snapshot.constraints_sha256 == transaction_cases._digest(catalog[2])
    assert snapshot.namespaces_sha256 == transaction_cases._digest(catalog[3])
    assert "CHECK (synthetic)" not in snapshot.model_dump_json()


@pytest.mark.parametrize(
    "operation",
    [VerificationOperation.UPGRADE_ROLLBACK, VerificationOperation.DOWNGRADE_ROLLBACK],
)
@pytest.mark.parametrize("incomplete", [False, True])
def test_origin_compares_every_fault_before_staging_receipt(
    monkeypatch, manifest, accredited, secrets, home, transport, operation, incomplete
):
    baseline = _snapshot()
    states = [
        baseline,
        baseline,
        baseline.model_copy(update={"constraints_sha256": "e" * 64})
        if incomplete
        else baseline,
    ]
    faults = []
    transport.info.backend_pid = 101
    monkeypatch.setattr(transaction_cases, "_guard", lambda *args: None)
    monkeypatch.setattr(transaction_cases, "_rebuild", lambda *args: None)
    monkeypatch.setattr(transaction_cases, "_seed_synthetic", lambda *args: None)
    monkeypatch.setattr(transaction_cases, "_empty_upgrade_state", lambda *args: None)
    monkeypatch.setattr(
        transaction_cases, "_rollback_snapshot", lambda *args: states.pop(0)
    )
    monkeypatch.setattr(
        transaction_cases,
        "_must_rollback",
        lambda conn, settings, target, action: faults.append(action),
    )
    original = transaction_cases.MigrationContext.run_migrations
    cap = connections.accredit_run(_manifest(manifest, (operation,)))
    if incomplete:
        with pytest.raises(connections.IntegrationError):
            connections.execute_verification(cap, secrets, operation)
        assert connections._rollback_expectations == {}
    else:
        result = connections.execute_verification(cap, secrets, operation)
        assert result.status is CaseStatus.PASSED
        assert len(connections._rollback_expectations) == 1
    assert transaction_cases.MigrationContext.run_migrations is original
    assert len(faults) == 2 and states == []


def test_expired_rollback_expectation_cannot_be_reused(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    _record_rollback(
        monkeypatch,
        manifest,
        secrets,
        transport,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        _snapshot(),
    )
    cap = connections.accredit_run(
        _manifest(manifest, (VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,))
    )
    monkeypatch.setattr(
        connections, "utc_now", lambda: manifest.expires_at + timedelta(seconds=1)
    )
    transport.events.clear()
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
        )
    assert caught.value.code is ErrorCode.ROLLBACK_AUDIT_REJECTED
    assert connections._rollback_expectations == {}
    assert transport.events == []


def test_successful_audit_cannot_reuse_expectation_with_a_new_capability(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    baseline = _snapshot()
    _record_rollback(
        monkeypatch,
        manifest,
        secrets,
        transport,
        VerificationOperation.DOWNGRADE_ROLLBACK,
        baseline,
    )
    _fresh_connection(monkeypatch, transport)

    def perform(*args):
        connections._verify_rollback_snapshot(baseline)
        return required_assertions(VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT)

    monkeypatch.setattr(transaction_cases, "_run", perform)
    audit_manifest = _manifest(
        manifest, (VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT,)
    )
    cap = connections.accredit_run(audit_manifest)
    assert (
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
        ).status
        is CaseStatus.PASSED
    )
    transport.events.clear()
    cap = connections.accredit_run(audit_manifest)
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_verification(
            cap, secrets, VerificationOperation.DOWNGRADE_ROLLBACK_AUDIT
        )
    assert caught.value.code is ErrorCode.ROLLBACK_AUDIT_REJECTED
    assert transport.events == []


_BLOCKED_CHILD = """
import socket
import psycopg
import sqlalchemy as sa
def forbidden(*args, **kwargs):
    raise AssertionError('Blocked real engine or network access')
sa.create_engine = sa.engine_from_config = forbidden
sa.engine.Engine.connect = sa.engine.Engine.raw_connection = forbidden
psycopg.connect = psycopg.Connection.connect = forbidden
socket.create_connection = socket.getaddrinfo = forbidden
socket.socket.connect = socket.socket.connect_ex = forbidden
"""


def test_imports_and_integration_collection_are_offline():
    script = (
        _BLOCKED_CHILD
        + """
import integration.fixture
import integration.conftest
import pytest
raise SystemExit(pytest.main(['--collect-only','-o','addopts=','integration']))
"""
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "19 tests collected" in result.stdout


def test_explicit_real_case_is_blocked_not_skipped():
    script = (
        _BLOCKED_CHILD
        + """
import pytest
node = 'integration/test_migrations_postgres.py::'
node += 'test_upgrade_current_check_and_downgrade_cycle'
raise SystemExit(pytest.main(['-q','--tb=short',node]))
"""
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode != 0
    assert "B3-B2 BLOCKED" in result.stdout + result.stderr
    assert "skipped" not in result.stdout


def test_ordinary_collection_excludes_integration_cases():
    script = (
        _BLOCKED_CHILD
        + """
import pytest
from pathlib import Path
class Audit:
    def pytest_collection_modifyitems(self, items):
        roots = (Path(item.path).relative_to(Path.cwd()).parts[0] for item in items)
        assert all(root == 'tests' for root in roots)
raise SystemExit(pytest.main(['--collect-only','-q'],plugins=[Audit()]))
"""
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
