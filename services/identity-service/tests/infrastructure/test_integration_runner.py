"""Offline runtime tests. No real connection or Docker command is permitted."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_integration_connections import forbid_network as forbid_network
from test_integration_connections import manifest as manifest
from test_integration_connections import secrets as secrets
from test_integration_fixture import _BLOCKED_CHILD

from integration import runner, runtime
from integration.connections import IntegrationError
from integration.contracts import (
    CaseName,
    CaseStatus,
    CheckName,
    ContractError,
    ErrorCode,
    RunManifest,
    VerificationResult,
    required_assertions,
)
from integration.contracts import VerificationOperation as V
from integration.fixture import FixtureScenario as S
from integration.runtime_contracts import (
    PlanRequest,
    RunnerRequest,
    SetupRequest,
    check_output,
    read_request,
)
from integration.selection import NODES, select_nodes

ROOT = Path(__file__).resolve().parents[2]


def request_for(
    manifest, secrets, operations=(V.CYCLE,), scenario=S.BASELINE, setup=False
):
    m = RunManifest.model_validate(
        manifest.model_copy(update={"operations": operations})
    )
    fields = dict(
        schema_version="identity-b3b-runtime-v1",
        manifest=m,
        scenario=scenario,
        password=secrets.password.get_secret_value(),
        fixture_nonce=secrets.fixture_nonce.get_secret_value(),
    )
    if setup:
        fields.update(
            administrator_password="ADMIN" * 10,
            setup_id="f" * 64,
            cluster_database="postgres",
            cluster_system_identifier="12345",
        )
    return (SetupRequest if setup else RunnerRequest)(**fields)


def wire(request):
    data = request.model_dump(mode="json")
    data.update(password=request.password, fixture_nonce=request.fixture_nonce)
    if type(request) is SetupRequest:
        data["administrator_password"] = request.administrator_password
    return json.dumps(data).encode()


def test_table_and_collection_match():
    # Existing subprocess collection regression independently checks the 19 nodes.
    assert len(NODES) == 19
    assert len({op for node in NODES for op in node.operations}) == 21
    assert tuple(NODES[0].operations) == (V.UPGRADE_ROLLBACK, V.UPGRADE_ROLLBACK_AUDIT)
    assert tuple(NODES[1].operations) == (
        V.DOWNGRADE_ROLLBACK,
        V.DOWNGRADE_ROLLBACK_AUDIT,
    )
    assert len({n.path for n in NODES}) == 19


@pytest.mark.parametrize("node", NODES)
def test_each_node_exact_permissions(manifest, secrets, node):
    request = request_for(manifest, secrets, node.operations, node.scenario)
    assert select_nodes(request.manifest, request.scenario) == (node,)
    for operation in node.operations:
        assert operation in request.manifest.operations


@pytest.mark.parametrize(
    "operations,scenario",
    [
        ((V.UPGRADE_ROLLBACK,), S.BASELINE),
        ((V.UPGRADE_ROLLBACK_AUDIT,), S.BASELINE),
        ((V.CYCLE,), S.MEMBERSHIP),
        ((V.CYCLE, V.MEMBERSHIP), S.BASELINE),
        ((V.MEMBERSHIP, V.COLUMN_INSERT), S.MEMBERSHIP),
    ],
)
def test_reject_partial_or_incompatible(manifest, secrets, operations, scenario):
    request = request_for(manifest, secrets, operations, scenario)
    with pytest.raises(ContractError):
        select_nodes(request.manifest, scenario)


def test_wire_strict_private_and_bounded(manifest, secrets):
    request = request_for(manifest, secrets)
    raw = wire(request)
    assert read_request(io.BytesIO(raw)).secrets() == secrets
    assert request.password not in repr(request)
    assert request.password not in request.model_dump_json()
    for payload in (
        raw + b"{}",
        b"x" * 12289,
        raw[:-1] + b',"extra":1}',
        raw[:-1] + b',"schema_version":"identity-b3b-runtime-v1"}',
    ):
        with pytest.raises(ContractError):
            read_request(io.BytesIO(payload))
    setup = request_for(manifest, secrets, setup=True)
    with pytest.raises(ContractError):
        read_request(io.BytesIO(wire(setup)))
    assert (
        read_request(io.BytesIO(wire(setup)), command="bootstrap").setup_id
        == setup.setup_id
    )


@pytest.mark.parametrize("command", ["run", "bootstrap"])
def test_cli_real_execution_blocked(manifest, secrets, command, monkeypatch):
    import psycopg
    import sqlalchemy

    def forbidden(*args, **kwargs):
        pytest.fail("real connection attempted")

    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(sqlalchemy, "create_engine", forbidden)
    request = request_for(manifest, secrets, setup=command == "bootstrap")
    output = io.BytesIO()
    assert runner.main([command], io.BytesIO(wire(request)), output) == 3
    assert output.getvalue() == b'{"code":"provenance_unavailable"}\n'


@pytest.mark.parametrize(
    "argv", [[], ["shell"], ["run", "--url=secret"], ["plan", "node"]]
)
def test_cli_rejects_arbitrary_args(argv):
    output = io.BytesIO()
    assert runner.main(argv, io.BytesIO(), output) == 2
    assert output.getvalue() == b'{"code":"invalid_contract"}\n'


def test_positive_runtime_factory_results_and_order(manifest, secrets, monkeypatch):
    node = NODES[0]
    request = request_for(manifest, secrets, node.operations)
    capabilities = []

    def accredit(m):
        token = object()
        capabilities.append(token)
        return token

    def execute(capability, supplied, op):
        assert capability is capabilities[-1]
        assert supplied == secrets
        return VerificationResult(
            name=CaseName[op.name],
            status=CaseStatus.PASSED,
            code=ErrorCode.NONE,
            duration_ms=1,
            checks=tuple(CheckName),
            assertions=required_assertions(op),
        )

    monkeypatch.setattr(runtime, "accredit_run", accredit)
    monkeypatch.setattr(runtime, "execute_verification", execute)
    instance = runtime.Runtime(request, (node,))
    for op in node.operations:
        assert instance.verify(op).status is CaseStatus.PASSED
    assert len(set(capabilities)) == 2
    assert len(instance.finish()) == 2
    with pytest.raises(ContractError):
        instance.verify(V.CYCLE)


def test_failure_blocks_audit_without_claiming_checks(manifest, secrets, monkeypatch):
    request = request_for(manifest, secrets, NODES[0].operations)

    def denied(m):
        raise IntegrationError(ErrorCode.PROVENANCE_UNAVAILABLE)

    monkeypatch.setattr(runtime, "accredit_run", denied)
    instance = runtime.Runtime(request, (NODES[0],))
    assert instance.verify(V.UPGRADE_ROLLBACK).status is CaseStatus.FAILED
    cases = instance.finish()
    assert cases[1].status is CaseStatus.BLOCKED
    assert not cases[1].checks and not cases[1].assertions


def test_plan_no_secrets(manifest, monkeypatch):
    from integration import connections

    def forbidden(*args, **kwargs):
        pytest.fail("plan attempted accreditation or connection")

    monkeypatch.setattr(connections, "_inspect_created_resources", forbidden)
    monkeypatch.setattr(runner, "accredit_run", forbidden)
    m = RunManifest.model_validate(
        manifest.model_copy(update={"operations": (V.CYCLE,)})
    )
    request = PlanRequest(
        schema_version="identity-b3b-runtime-v1", manifest=m, scenario=S.BASELINE
    )
    output = io.BytesIO()
    assert (
        runner.main(["plan"], io.BytesIO(request.model_dump_json().encode()), output)
        == 0
    )
    assert not hasattr(request, "secrets")
    assert json.loads(output.getvalue())["nodes"] == [NODES[2].path]


def test_child_import_collection_and_real_pytest_adapter_offline(manifest, secrets):
    operations = tuple(
        op for n in NODES if n.scenario is S.BASELINE for op in n.operations
    )
    request = request_for(manifest, secrets, operations)
    script = (
        _BLOCKED_CHILD
        + """
import os
import importlib
for name in ('runner','runtime','bootstrap','runtime_contracts','selection',
             'build_context','container_commands'):
    importlib.import_module('integration.' + name)
import pytest
from integration.selection import NODES
class Audit:
    def pytest_collection_modifyitems(self, items):
        assert set(i.nodeid for i in items) == set(n.path for n in NODES)
with open(os.devnull, 'w') as sink:
    import contextlib
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        assert pytest.main(['--collect-only','-o','addopts=','integration'],
                           plugins=[Audit()]) == 0
from integration import runner, runtime
from integration.contracts import *
runner.accredit_run = runtime.accredit_run = lambda m: object()
def execute(capability, secrets, operation):
    return VerificationResult(name=CaseName[operation.name],
        status=CaseStatus.PASSED, code=ErrorCode.NONE, duration_ms=0,
        checks=tuple(CheckName), assertions=required_assertions(operation))
runtime.execute_verification = execute
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
raise SystemExit(runner.main(['run']))
"""
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        input=wire(request),
        capture_output=True,
        timeout=180,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    from integration.evidence import parse_evidence

    evidence = parse_evidence(result.stdout.strip(), secrets)
    assert tuple(case.name.value for case in evidence.cases) == tuple(
        op.value for op in operations
    )
    assert len(evidence.cases) == 12
    assert all(case.status is CaseStatus.PASSED for case in evidence.cases)
    assert runtime._runtime.get() is None


def test_zero_executed_cannot_succeed(manifest, secrets):
    request = request_for(manifest, secrets)
    instance = runtime.Runtime(request, (NODES[2],))
    assert instance.finish()[0].status is CaseStatus.BLOCKED
    assert instance.stopped


def test_expired_manifest_and_migration_permissions_rejected(manifest, secrets):
    from datetime import timedelta

    from app.infrastructure.db.migration_online import MigrationOperation
    from integration.contracts import utc_now

    expired = manifest.model_copy(
        update={
            "issued_at": utc_now() - timedelta(minutes=2),
            "expires_at": utc_now() - timedelta(minutes=1),
        }
    )
    with pytest.raises(ValueError):
        select_nodes(expired, S.BASELINE)
    direct = RunManifest.model_validate(
        manifest.model_copy(update={"operations": (MigrationOperation.UPGRADE,)})
    )
    with pytest.raises(ContractError):
        select_nodes(direct, S.BASELINE)


def test_setup_secret_not_accepted_as_migrator_or_public_data(manifest, secrets):
    from pydantic import ValidationError

    request = request_for(manifest, secrets, setup=True)
    with pytest.raises((ValidationError, ContractError)):
        SetupRequest.model_validate(
            request.model_copy(update={"administrator_password": request.password})
        )
    with pytest.raises((ValidationError, ContractError)):
        SetupRequest.model_validate(
            request.model_copy(
                update={"setup_id": request.manifest.resources.runner_id}
            )
        )
    with pytest.raises((ValidationError, ContractError)):
        RunnerRequest.model_validate(
            request_for(manifest, secrets).model_copy(
                update={"password": "x" * 31 + "\n"}
            )
        )


def test_process_contracts_share_no_secret_base(manifest, secrets):
    setup = request_for(manifest, secrets, setup=True)
    migrated = request_for(manifest, secrets)
    assert not isinstance(setup, RunnerRequest)
    assert not isinstance(migrated, SetupRequest)
    assert setup.secrets() == migrated.secrets() == secrets
    assert "administrator_password" not in RunnerRequest.model_fields
    assert set(PlanRequest.model_fields) == {"schema_version", "manifest", "scenario"}
    with pytest.raises(ContractError):
        runtime.Runtime(setup, (NODES[2],))


@pytest.mark.parametrize(
    "field",
    [
        "administrator_password",
        "setup_id",
        "cluster_database",
        "cluster_system_identifier",
    ],
)
def test_runner_rejects_each_administrative_field(manifest, secrets, field):
    setup = request_for(manifest, secrets, setup=True)
    data = json.loads(wire(request_for(manifest, secrets)))
    data[field] = getattr(setup, field)
    payload = json.dumps(data).encode()
    with pytest.raises(ContractError) as caught:
        read_request(io.BytesIO(payload))
    assert caught.value.__context__ is None
    assert setup.administrator_password not in str(caught.value)
    output = io.BytesIO()
    assert runner.main(["run"], io.BytesIO(payload), output) == 2
    assert output.getvalue() == b'{"code":"invalid_contract"}\n'


@pytest.mark.parametrize(
    "field", ["password", "fixture_nonce", "administrator_password"]
)
def test_plan_rejects_secret_fields_and_keeps_input_limits(manifest, secrets, field):
    data = json.loads(request_for(manifest, secrets).model_dump_json())
    data[field] = "SECRET" * 8
    with pytest.raises(ContractError):
        read_request(io.BytesIO(json.dumps(data).encode()), command="plan")
    with pytest.raises(ContractError):
        read_request(io.BytesIO(b"x" * 12289), command="plan")


def test_setup_secrets_absent_from_representations_errors_and_results(
    manifest, secrets, monkeypatch, caplog
):
    import traceback

    from integration import bootstrap

    setup = request_for(manifest, secrets, setup=True)
    raw_secrets = (setup.password, setup.fixture_nonce, setup.administrator_password)
    for text in (repr(setup), setup.model_dump_json(), repr(setup.secrets())):
        assert all(secret not in text for secret in raw_secrets)
    invalid = json.loads(wire(setup))
    invalid["password"] = "bad\n" + setup.password
    with pytest.raises(ContractError) as caught:
        read_request(io.BytesIO(json.dumps(invalid).encode()), command="bootstrap")
    diagnostic = "".join(traceback.format_exception(caught.value))
    assert all(secret not in diagnostic for secret in raw_secrets)

    def failure(request):
        raise RuntimeError(" ".join(raw_secrets))

    monkeypatch.setattr(bootstrap, "bootstrap", failure)
    output = io.BytesIO()
    assert runner.main(["bootstrap"], io.BytesIO(wire(setup)), output) == 2
    assert output.getvalue() == b'{"code":"invalid_contract"}\n'
    assert all(
        secret not in caplog.text + output.getvalue().decode() for secret in raw_secrets
    )
    for secret in raw_secrets:
        with pytest.raises(ContractError):
            check_output(secret.encode(), setup)
