import json
import logging
import socket
import subprocess
import sys
import traceback
from datetime import timedelta
from types import SimpleNamespace

import psycopg
import pytest
import sqlalchemy as sa
from pydantic import SecretStr, ValidationError
from sqlalchemy.pool import NullPool

from app.infrastructure.db.migration_online import MigrationOperation
from integration import connections, contracts, evidence
from integration.contracts import (
    CaseName,
    CaseResult,
    CaseStatus,
    CheckName,
    ContractError,
    ErrorCode,
    ExpectedDestination,
    MigratorSecrets,
    MountFact,
    ResourceObservation,
    ResourceSet,
    RunEvidence,
    RunManifest,
    RuntimeVersions,
    parse_manifest,
    utc_now,
)


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Integration unit test attempted Engine construction or network")

    monkeypatch.setattr(sa, "create_engine", forbidden)
    monkeypatch.setattr(sa, "engine_from_config", forbidden)
    monkeypatch.setattr(sa.engine.Engine, "connect", forbidden)
    monkeypatch.setattr(sa.engine.Engine, "raw_connection", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(psycopg.Connection, "connect", forbidden)
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)


@pytest.fixture
def manifest():
    run_id = "a" * 32
    return RunManifest(
        schema_version="identity-b3b-v1",
        run_id=run_id,
        correlation_id="b" * 32,
        source_sha256="c" * 64,
        daemon_sha256="d" * 64,
        issued_at=utc_now() - timedelta(seconds=1),
        expires_at=utc_now() + timedelta(minutes=5),
        destination=ExpectedDestination(
            host="172.28.0.2",
            port=5432,
            database=f"identity_b3_test_{run_id}",
            username=f"identity_migrator_{run_id}",
            fixture_owner=f"identity_fixture_{run_id}",
        ),
        resources=ResourceSet(
            postgres_id="1" * 64,
            runner_id="2" * 64,
            network_id="3" * 64,
            postgres_image="sha256:" + "4" * 64,
            runner_image="sha256:" + "5" * 64,
        ),
        operations=(MigrationOperation.UPGRADE,),
    )


@pytest.fixture
def secrets(manifest):
    return MigratorSecrets(
        run_id=manifest.run_id,
        password=SecretStr("synthetic-password-" + "x" * 32),
        fixture_nonce=SecretStr("synthetic-nonce-" + "y" * 32),
    )


@pytest.fixture
def observation(manifest):
    def mount(path):
        return MountFact(kind="tmpfs", destination=path)

    return ResourceObservation(
        run_id=manifest.run_id,
        correlation_id=manifest.correlation_id,
        daemon_sha256=manifest.daemon_sha256,
        source_sha256=manifest.source_sha256,
        observed_at=utc_now(),
        resources=manifest.resources,
        postgres_ip=manifest.destination.host,
        subnet="172.28.0.0/24",
        network_driver="bridge",
        internal=True,
        published_ports=(),
        postgres_networks=(manifest.resources.network_id,),
        runner_networks=(manifest.resources.network_id,),
        network_members=(manifest.resources.postgres_id, manifest.resources.runner_id),
        postgres_mounts=(
            mount("/var/lib/postgresql/data"),
            mount("/run/identity-secrets"),
        ),
        runner_mounts=(mount("/run/identity-home"), mount("/tmp"), mount("/results")),
    )


@pytest.fixture
def accredited(monkeypatch, manifest, observation):
    inspections = []

    def inspect(claims):
        inspections.append(claims)
        return observation

    monkeypatch.setattr(connections, "_inspect_created_resources", inspect)
    return connections.accredit_run(manifest), inspections


@pytest.fixture
def home(monkeypatch, tmp_path):
    path = tmp_path / "isolated-home"
    path.mkdir(mode=0o700)
    monkeypatch.setattr(connections, "HOME_PATH", path)
    monkeypatch.setenv("HOME", str(path))
    # Hosted Ubuntu exports a separate config root even when HOME is replaced.
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return path


@pytest.fixture
def transport(monkeypatch, manifest):
    events = []
    info = SimpleNamespace(
        host=manifest.destination.host,
        hostaddr=manifest.destination.host,
        port=5432,
        dbname=manifest.destination.database,
        user=manifest.destination.username,
    )

    class Connection:
        def __init__(self):
            self.connection = SimpleNamespace(
                dbapi_connection=SimpleNamespace(info=info)
            )
            self.close_error = None

        def close(self):
            events.append("close")
            if self.close_error:
                raise self.close_error

    class Engine:
        def __init__(self):
            self.connect_error = self.dispose_error = None

        def connect(self):
            events.append("connect")
            if self.connect_error:
                raise self.connect_error
            return connection

        def dispose(self):
            events.append("dispose")
            if self.dispose_error:
                raise self.dispose_error

    connection = Connection()
    engine = Engine()
    captured = {}

    def create_engine(url, **options):
        events.append("create_engine")
        captured.update(url=url, options=options)
        return engine

    def coordinate(conn, settings, target, operation):
        events.append("coordinator")
        assert conn is connection
        settings.validate_target(target)
        assert target.host == info.hostaddr
        captured.update(target=target, operation=operation)

    monkeypatch.setattr(sa, "create_engine", create_engine)
    monkeypatch.setattr(connections.migration_online, "run_migration", coordinate)
    return SimpleNamespace(
        events=events,
        engine=engine,
        connection=connection,
        info=info,
        captured=captured,
    )


def wire(model):
    return json.loads(model.model_dump_json())


def manifest_bytes(manifest, **changes):
    return json.dumps({**wire(manifest), **changes}).encode()


def assert_private(error, secrets):
    assert error.__cause__ is error.__context__ is None
    rendered = "".join(traceback.format_exception(error))
    for secret in (secrets.password, secrets.fixture_nonce):
        assert secret.get_secret_value() not in str(error)
        assert secret.get_secret_value() not in repr(error)
        assert secret.get_secret_value() not in rendered
    assert not hasattr(error, "orig") and not hasattr(error, "params")


def test_data_contract_is_not_docker_accreditation(manifest, observation, secrets):
    assert parse_manifest(manifest.model_dump_json().encode()) == manifest
    with pytest.raises(connections.IntegrationError) as caught:
        connections.accredit_run(manifest)
    assert caught.value.code is ErrorCode.PROVENANCE_UNAVAILABLE
    assert_private(caught.value, secrets)
    for fake in (
        manifest,
        observation,
        True,
        {"authorized": True},
        connections._Accreditation(),
    ):
        with pytest.raises(connections.IntegrationError) as caught:
            connections.execute_migration(fake, secrets, MigrationOperation.UPGRADE)
        assert caught.value.code is ErrorCode.UNTRUSTED_CONTEXT


@pytest.mark.parametrize("field", list(RunManifest.model_fields))
def test_manifest_requires_all_fields(manifest, field):
    data = wire(manifest)
    del data[field]
    with pytest.raises(ContractError):
        parse_manifest(json.dumps(data).encode())


@pytest.mark.parametrize(
    "extra",
    [
        "url",
        "connect_args",
        "creator",
        "docker_args",
        "authorized",
        "password",
        "nonce",
    ],
)
def test_manifest_rejects_unknown_sensitive_fields(manifest, secrets, extra):
    with pytest.raises(ContractError) as caught:
        parse_manifest(
            manifest_bytes(manifest, **{extra: secrets.password.get_secret_value()})
        )
    assert_private(caught.value, secrets)


@pytest.mark.parametrize(
    "changes",
    [
        {"run_id": "invalid"},
        {"run_id": True},
        {"correlation_id": "a" * 32},
        {"source_sha256": "secret"},
        {"daemon_sha256": "short"},
        {"operations": []},
        {"operations": ["upgrade", "upgrade"]},
        {"operations": ["stamp"]},
        {"schema_version": 1},
    ],
)
def test_manifest_inconsistent_values_rejected(manifest, changes):
    with pytest.raises(ContractError):
        parse_manifest(manifest_bytes(manifest, **changes))


@pytest.mark.parametrize("mode", ["expired", "future", "long", "naive", "offset"])
def test_manifest_time_limits(manifest, mode):
    data = wire(manifest)
    if mode == "expired":
        data["expires_at"] = (utc_now() - timedelta(seconds=1)).isoformat()
    elif mode == "future":
        data["issued_at"] = (utc_now() + timedelta(minutes=1)).isoformat()
    elif mode == "long":
        data["expires_at"] = (utc_now() + timedelta(hours=1)).isoformat()
    elif mode == "naive":
        data["issued_at"] = "2026-01-01T00:00:00"
    else:
        data["issued_at"] = "2026-01-01T00:00:00+01:00"
    with pytest.raises(ContractError):
        parse_manifest(json.dumps(data).encode())


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "ticketera-postgres",
        "127.0.0.1",
        "8.8.8.8",
        "::1",
        "172.28.0.2,172.28.0.3",
        "/tmp",
    ],
)
def test_no_arbitrary_hosts(manifest, host):
    data = wire(manifest)
    data["destination"]["host"] = host
    with pytest.raises(ContractError):
        parse_manifest(json.dumps(data).encode())


@pytest.mark.parametrize(
    "field,value",
    [
        ("port", None),
        ("port", "5432"),
        ("port", True),
        ("port", 5433),
        ("database", "shared"),
        ("username", "postgres"),
        ("fixture_owner", "admin"),
        ("url", "postgresql://shared"),
    ],
)
def test_destination_contract_rejects_overrides(manifest, field, value):
    data = wire(manifest)
    data["destination"][field] = value
    with pytest.raises(ContractError):
        parse_manifest(json.dumps(data).encode())


@pytest.mark.parametrize("payload", [b"", b"{", b"null", b"[]", b"\xff", b"x" * 8193])
def test_wire_limits_and_malformed_input(payload):
    with pytest.raises(ContractError):
        parse_manifest(payload)


def test_duplicate_keys_rejected(manifest):
    payload = manifest.model_dump_json().encode()
    payload = b'{"run_id":"' + b"a" * 32 + b'",' + payload[1:]
    with pytest.raises(ContractError):
        parse_manifest(payload)


@pytest.mark.parametrize(
    "field,value",
    [
        ("internal", False),
        ("internal", "true"),
        ("published_ports", [5432]),
        ("runner_networks", ["f" * 64]),
        ("network_members", ["1" * 64, "f" * 64]),
        ("network_driver", "host"),
        ("subnet", "172.28.1.0/24"),
        (
            "postgres_mounts",
            [{"kind": "bind", "destination": "/var/lib/postgresql/data"}],
        ),
        ("runner_mounts", [{"kind": "tmpfs", "destination": "/tmp"}]),
    ],
)
def test_inconsistent_resource_facts_rejected(observation, field, value):
    data = wire(observation)
    data[field] = value
    with pytest.raises(ValidationError):
        ResourceObservation.model_validate_json(json.dumps(data))


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", "c" * 32),
        ("correlation_id", "c" * 32),
        ("daemon_sha256", "f" * 64),
        ("postgres_ip", "172.28.0.3"),
        ("source_sha256", "f" * 64),
        ("observed_at", utc_now() - timedelta(minutes=1)),
    ],
)
def test_observation_must_match_manifest(
    monkeypatch, manifest, observation, field, value
):
    changed = observation.model_copy(update={field: value})
    monkeypatch.setattr(connections, "_inspect_created_resources", lambda _: changed)
    with pytest.raises(connections.IntegrationError):
        connections.accredit_run(manifest)


def test_malformed_inspection_cannot_issue_capability(monkeypatch, manifest):
    monkeypatch.setattr(
        connections, "_inspect_created_resources", lambda _: {"authorized": True}
    )
    with pytest.raises(connections.IntegrationError):
        connections.accredit_run(manifest)


def test_success_uses_closed_engine_options_and_approved_coordinator(
    accredited,
    secrets,
    home,
    transport,
):
    capability, inspections = accredited
    result = connections.execute_migration(
        capability, secrets, MigrationOperation.UPGRADE
    )
    assert transport.events == [
        "create_engine",
        "connect",
        "coordinator",
        "close",
        "dispose",
    ]
    assert len(inspections) == 2
    assert result.status is CaseStatus.PASSED
    assert result.checks == tuple(CheckName)
    assert transport.captured["options"] == {
        "poolclass": NullPool,
        "echo": False,
        "echo_pool": False,
        "hide_parameters": True,
        "connect_args": {
            "connect_timeout": 5,
            "sslmode": "disable",
            "gssencmode": "disable",
            "channel_binding": "disable",
        },
        "logging_name": "identity_b3b",
        "pool_logging_name": "identity_b3b",
    }
    url = transport.captured["url"]
    assert url.host == "172.28.0.2" and url.port == 5432
    assert not url.query
    assert transport.captured["target"].marker == secrets.fixture_nonce
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(capability, secrets, MigrationOperation.UPGRADE)
    assert caught.value.code is ErrorCode.UNTRUSTED_CONTEXT


@pytest.mark.parametrize(
    "variable",
    [
        "PGHOSTADDR",
        "PGHOST",
        "PGPORT",
        "PGSERVICE",
        "PGSERVICEFILE",
        "PGPASSFILE",
        "PGOPTIONS",
        "PGPASSWORD",
        "PGSSLMODE",
        "pgport",
    ],
)
@pytest.mark.parametrize("value", ["", "sensitive-value"])
def test_pg_overrides_rejected_before_engine(
    monkeypatch, accredited, secrets, home, transport, variable, value
):
    monkeypatch.setenv(variable, value)
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert caught.value.code is ErrorCode.UNSAFE_ENVIRONMENT
    assert transport.events == []
    assert_private(caught.value, secrets)


@pytest.mark.parametrize(
    "fault",
    [
        "missing_home",
        "wrong_home",
        "permissions",
        "service_file",
        "certificate",
        "symlink",
        "userprofile",
        "xdg",
        "openssl",
    ],
)
def test_home_isolation_fails_closed(
    monkeypatch, accredited, secrets, home, transport, fault
):
    if fault == "missing_home":
        monkeypatch.delenv("HOME")
    elif fault == "wrong_home":
        monkeypatch.setenv("HOME", "/home/shared")
    elif fault == "permissions":
        home.chmod(0o755)
    elif fault in ("service_file", "certificate"):
        (
            home / (".pg_service.conf" if fault == "service_file" else ".postgresql")
        ).touch()
    elif fault == "symlink":
        link = home.parent / "link"
        link.symlink_to(home)
        monkeypatch.setattr(connections, "HOME_PATH", link)
        monkeypatch.setenv("HOME", str(link))
    else:
        monkeypatch.setenv(
            {
                "userprofile": "USERPROFILE",
                "xdg": "XDG_CONFIG_HOME",
                "openssl": "OPENSSL_CONF",
            }[fault],
            "sensitive",
        )
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert caught.value.code is ErrorCode.UNSAFE_ENVIRONMENT
    assert transport.events == []


@pytest.mark.parametrize(
    "logger", ["sqlalchemy.engine.Engine.identity_b3b", "sqlalchemy.pool", "psycopg"]
)
def test_logging_rejected_before_engine(
    caplog, accredited, secrets, home, transport, logger
):
    caplog.set_level(logging.DEBUG, logger=logger)
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert caught.value.code is ErrorCode.UNSAFE_LOGGING
    assert transport.events == []
    assert secrets.password.get_secret_value() not in caplog.text


@pytest.mark.parametrize(
    "field,value",
    [
        ("host", "172.28.0.3"),
        ("hostaddr", "172.28.0.3"),
        ("port", 6543),
        ("dbname", "shared"),
        ("user", "postgres"),
    ],
)
def test_effective_driver_mismatch_closes_everything(
    accredited, secrets, home, transport, field, value
):
    setattr(transport.info, field, value)
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert caught.value.code is ErrorCode.DRIVER_MISMATCH
    assert transport.events == ["create_engine", "connect", "close", "dispose"]


@pytest.mark.parametrize(
    "stage", ["create", "connect", "coordinator", "close", "dispose"]
)
def test_all_error_paths_sanitize_and_cleanup(
    monkeypatch, accredited, secrets, home, transport, stage, caplog
):
    raw = RuntimeError(
        secrets.password.get_secret_value() + secrets.fixture_nonce.get_secret_value()
    )

    def fail(*args, **kwargs):
        raise raw

    if stage == "create":
        monkeypatch.setattr(sa, "create_engine", fail)
    elif stage == "connect":
        transport.engine.connect_error = raw
    elif stage == "coordinator":
        monkeypatch.setattr(connections.migration_online, "run_migration", fail)
    elif stage == "close":
        transport.connection.close_error = raw
    else:
        transport.engine.dispose_error = raw
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert_private(caught.value, secrets)
    if stage != "create":
        assert transport.events[-1] == "dispose"
    if stage not in ("create", "connect"):
        assert "close" in transport.events
    assert secrets.password.get_secret_value() not in caplog.text


@pytest.mark.parametrize("operation", ["upgrade", True, MigrationOperation.CURRENT])
def test_operation_not_granted_by_manifest(
    accredited, secrets, home, transport, operation
):
    with pytest.raises(connections.IntegrationError):
        connections.execute_migration(accredited[0], secrets, operation)
    assert transport.events == []


def test_reinspection_failure_never_opens_engine(
    monkeypatch, accredited, secrets, home, transport
):
    def unavailable(_):
        raise RuntimeError(secrets.password.get_secret_value())

    monkeypatch.setattr(connections, "_inspect_created_resources", unavailable)
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert_private(caught.value, secrets)
    assert transport.events == []


def test_expired_capability_cannot_open_engine(
    monkeypatch, manifest, accredited, secrets, home, transport
):
    monkeypatch.setattr(
        contracts, "utc_now", lambda: manifest.expires_at + timedelta(seconds=1)
    )
    with pytest.raises(connections.IntegrationError):
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert transport.events == []


def test_driver_parameter_tampering_rejected_before_engine(
    monkeypatch, accredited, secrets, home, transport
):
    monkeypatch.setattr(
        connections.PGDialect_psycopg,
        "create_connect_args",
        lambda *args: ([], {"hostaddr": "127.0.0.1"}),
    )
    with pytest.raises(connections.IntegrationError):
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert transport.events == []


def test_admin_credentials_are_not_a_migrator_contract(manifest, secrets):
    with pytest.raises(ValidationError) as caught:
        MigratorSecrets(
            run_id=manifest.run_id,
            password=secrets.password,
            fixture_nonce=secrets.fixture_nonce,
            admin_password=secrets.password.get_secret_value(),
        )
    assert secrets.password.get_secret_value() not in str(caught.value)
    assert secrets.password.get_secret_value() not in repr(secrets)
    assert secrets.fixture_nonce.get_secret_value() not in secrets.model_dump_json()


@pytest.fixture
def result_evidence(manifest):
    return RunEvidence(
        schema_version="identity-b3b-evidence-v1",
        run_id=manifest.run_id,
        correlation_id=manifest.correlation_id,
        source_sha256=manifest.source_sha256,
        postgres_id=manifest.resources.postgres_id,
        runner_id=manifest.resources.runner_id,
        network_id=manifest.resources.network_id,
        versions=RuntimeVersions(
            python="3.12.1", alembic="1.20.1", sqlalchemy="2.1.9", psycopg="3.3.9"
        ),
        cases=(
            CaseResult(
                name=CaseName.PRECONNECTION,
                status=CaseStatus.BLOCKED,
                code=ErrorCode.PROVENANCE_UNAVAILABLE,
                duration_ms=0,
                checks=(),
            ),
        ),
    )


def test_evidence_deterministic_bounded_and_private(result_evidence, secrets):
    first = evidence.serialize_evidence(result_evidence, secrets)
    assert first == evidence.serialize_evidence(result_evidence, secrets)
    assert len(first) <= evidence.MAX_EVIDENCE_BYTES
    assert (
        first
        == json.dumps(json.loads(first), sort_keys=True, separators=(",", ":")).encode()
    )
    assert evidence.parse_evidence(first, secrets) == result_evidence
    for secret in (secrets.password, secrets.fixture_nonce):
        assert secret.get_secret_value().encode() not in first


@pytest.mark.parametrize(
    "extra",
    ["nonce", "password", "dsn", "environment", "traceback", "business_rows", "dump"],
)
def test_evidence_rejects_unknown_fields(result_evidence, secrets, extra):
    data = wire(result_evidence)
    data[extra] = secrets.fixture_nonce.get_secret_value()
    with pytest.raises(ContractError) as caught:
        evidence.parse_evidence(json.dumps(data).encode(), secrets)
    assert_private(caught.value, secrets)


@pytest.mark.parametrize(
    "fault",
    [
        "unknown_case",
        "unknown_code",
        "duration",
        "boolean",
        "message",
        "version",
        "inconsistent_status",
        "duplicate_case",
    ],
)
def test_evidence_rejects_nested_or_unbounded_data(result_evidence, secrets, fault):
    data = wire(result_evidence)
    case = data["cases"][0]
    if fault == "unknown_case":
        case["name"] = secrets.password.get_secret_value()
    elif fault == "unknown_code":
        case["code"] = "arbitrary driver detail"
    elif fault == "duration":
        case["duration_ms"] = 600001
    elif fault == "boolean":
        case["duration_ms"] = True
    elif fault == "message":
        case["message"] = secrets.password.get_secret_value()
    elif fault == "version":
        data["versions"]["python"] = "3.13.1"
    elif fault == "duplicate_case":
        data["cases"].append(dict(case))
    else:
        case["status"] = "passed"
    with pytest.raises(ContractError):
        evidence.parse_evidence(json.dumps(data).encode(), secrets)


def test_evidence_rejects_secret_even_in_hash_field(result_evidence, secrets):
    canary = "f" * 64
    changed_secrets = MigratorSecrets(
        run_id=secrets.run_id,
        password=secrets.password,
        fixture_nonce=SecretStr(canary),
    )
    changed = result_evidence.model_copy(update={"source_sha256": canary})
    with pytest.raises(ContractError) as caught:
        evidence.serialize_evidence(changed, changed_secrets)
    assert_private(caught.value, changed_secrets)


def test_evidence_limits_duplicates_and_nonfinite_numbers(result_evidence, secrets):
    for payload in (b"x" * (evidence.MAX_EVIDENCE_BYTES + 1), b'{"duration_ms":NaN}'):
        with pytest.raises(ContractError):
            evidence.parse_evidence(payload, secrets)
    original = result_evidence.model_dump_json().encode()
    duplicate = b'{"run_id":"' + b"a" * 32 + b'",' + original[1:]
    with pytest.raises(ContractError):
        evidence.parse_evidence(duplicate, secrets)


def test_unsafe_constructed_models_cannot_bypass_wire_validation(
    result_evidence, secrets, recwarn
):
    changed = result_evidence.model_copy(
        update={"cases": [{"traceback": secrets.password.get_secret_value()}]}
    )
    with pytest.raises(ContractError) as caught:
        evidence.serialize_evidence(changed, secrets)
    assert_private(caught.value, secrets)
    assert not recwarn


def test_unknown_fields_cannot_hide_in_model_copy(result_evidence, secrets):
    changed = result_evidence.model_copy(
        update={"password": secrets.password.get_secret_value()}
    )
    with pytest.raises(ContractError) as caught:
        evidence.serialize_evidence(changed, secrets)
    assert_private(caught.value, secrets)


def test_json_escaping_cannot_hide_known_nonce(result_evidence, secrets):
    nonce = "f" * 64
    changed_secrets = MigratorSecrets(
        run_id=secrets.run_id,
        password=secrets.password,
        fixture_nonce=SecretStr(nonce),
    )
    data = result_evidence.model_copy(update={"source_sha256": nonce}).model_dump_json()
    escaped = data.replace(nonce, "\\u0066" * 64).encode()
    assert nonce.encode() not in escaped
    with pytest.raises(ContractError):
        evidence.parse_evidence(escaped, changed_secrets)


def test_both_cleanup_failures_still_attempt_dispose(
    accredited, secrets, home, transport
):
    transport.connection.close_error = RuntimeError(secrets.password.get_secret_value())
    transport.engine.dispose_error = RuntimeError(
        secrets.fixture_nonce.get_secret_value()
    )
    with pytest.raises(connections.IntegrationError) as caught:
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert caught.value.code is ErrorCode.CLEANUP_FAILED
    assert transport.events[-2:] == ["close", "dispose"]
    assert_private(caught.value, secrets)


def test_interruption_still_closes_and_disposes(
    monkeypatch, accredited, secrets, home, transport
):
    def interrupt(*args):
        raise KeyboardInterrupt()

    monkeypatch.setattr(connections.migration_online, "run_migration", interrupt)
    with pytest.raises(KeyboardInterrupt):
        connections.execute_migration(
            accredited[0], secrets, MigrationOperation.UPGRADE
        )
    assert transport.events[-2:] == ["close", "dispose"]


def test_secrets_from_other_run_never_open_engine(accredited, secrets, home, transport):
    other = secrets.model_copy(update={"run_id": "e" * 32})
    with pytest.raises(connections.IntegrationError):
        connections.execute_migration(accredited[0], other, MigrationOperation.UPGRADE)
    assert transport.events == []


def test_public_correlation_is_not_a_fixture_nonce(
    manifest, accredited, secrets, home, transport
):
    changed = MigratorSecrets(
        run_id=secrets.run_id,
        password=secrets.password,
        fixture_nonce=SecretStr(manifest.correlation_id),
    )
    with pytest.raises(connections.IntegrationError):
        connections.execute_migration(
            accredited[0], changed, MigrationOperation.UPGRADE
        )
    assert transport.events == []


def test_error_codes_cannot_be_used_for_arbitrary_messages(secrets):
    unsafe = SimpleNamespace(value=secrets.password.get_secret_value())
    error = connections.IntegrationError(unsafe)
    assert error.code is ErrorCode.INVALID_CONTRACT
    assert_private(error, secrets)


def test_imports_never_connect_or_inspect(monkeypatch):
    script = """
import socket
import psycopg
import sqlalchemy as sa
def forbidden(*args, **kwargs):
    raise AssertionError('Import attempted engine/network access')
sa.create_engine = sa.engine_from_config = forbidden
sa.engine.Engine.connect = sa.engine.Engine.raw_connection = forbidden
psycopg.connect = psycopg.Connection.connect = forbidden
socket.create_connection = socket.getaddrinfo = forbidden
socket.socket.connect = socket.socket.connect_ex = forbidden
import integration.contracts
import integration.connections
import integration.evidence
assert not integration.connections._accredited
"""
    completed = subprocess.run(
        [sys.executable, "-B", "-c", script],
        capture_output=True,
        timeout=180,
    )
    assert completed.returncode == 0, completed.stderr.decode()
