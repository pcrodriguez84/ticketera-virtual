"""B6 guardrails with Docker/SQL doubles only. Never evidence of real integration."""

import copy
import json
import socket
import ssl
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import psycopg
import pytest
import sqlalchemy as sa
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pydantic import SecretStr

from integration import check_compose as checker
from integration import compose_runtime as runtime
from integration.contracts import ContractError, MigratorSecrets
from integration.fixture import AdminPhase, build_compose_bootstrap_plan

RUN_ID = "a" * 32
PROJECT = f"identity-b6-{RUN_ID}"
IMAGE = "sha256:" + "b" * 64
NETWORK = "c" * 64
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def no_io(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline B6 tests attempted external I/O")

    monkeypatch.setattr(sa, "create_engine", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)


@pytest.fixture
def environment(monkeypatch):
    values = dict(
        IDENTITY_B6_RUN_ID=RUN_ID,
        IDENTITY_B6_PROJECT=PROJECT,
        IDENTITY_B6_POSTGRES_IMAGE="postgres:17",
        IDENTITY_B6_IMAGE="identity-b6:local",
    )
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values


def container(service="identity"):
    mounts = [
        {
            "Type": "volume",
            "Name": f"{PROJECT}_{key}",
            "Destination": f"/run/identity-{key}",
            "RW": not readonly,
        }
        for key, readonly in checker.SECRET_MOUNTS[service].items()
    ]
    return {
        "Id": "e" * 64,
        "Image": IMAGE,
        "State": {"Running": False},
        "Config": {
            "Labels": {
                "com.docker.compose.service": service,
                "com.docker.compose.project": PROJECT,
            },
            "User": "10001:10001",
        },
        "HostConfig": {
            "Privileged": False,
            "PortBindings": {},
            "ReadonlyRootfs": True,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "NetworkMode": "none" if service == "prepare" else f"{PROJECT}_isolated",
            "Tmpfs": {"/var/lib/postgresql/data": "rw"}
            if service == "postgres-integration"
            else {"/tmp": "rw"},
        },
        "NetworkSettings": {
            "Networks": {f"{PROJECT}_isolated": {"NetworkID": NETWORK}}
        },
        "Mounts": mounts,
    }


@pytest.mark.parametrize("service", sorted(checker.SERVICES))
def test_created_container_separation(service):
    assert (
        checker.validate_container(container(service), PROJECT, IMAGE, NETWORK)
        == service
    )


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("HostConfig", "Privileged", True),
        ("HostConfig", "CapAdd", ["SYS_ADMIN"]),
        ("HostConfig", "Binds", ["/workspace:/opt/identity"]),
        ("HostConfig", "PortBindings", {"8001/tcp": [{"HostPort": "8001"}]}),
        ("HostConfig", "PidMode", "host"),
        ("HostConfig", "IpcMode", "host"),
        ("HostConfig", "ReadonlyRootfs", False),
        ("HostConfig", "CapDrop", []),
        ("HostConfig", "SecurityOpt", []),
        ("State", "Running", True),
        ("Config", "User", "0"),
    ],
)
def test_unsafe_container_rejected(section, key, value):
    observed = container()
    observed[section][key] = value
    with pytest.raises(ValueError):
        checker.validate_container(observed, PROJECT, IMAGE, NETWORK)


@pytest.mark.parametrize(
    "mutation",
    ["network", "mount", "writable", "image", "anonymous", "pgdata", "prepare-network"],
)
def test_destination_and_storage_rejected(mutation):
    observed = container("postgres-integration" if mutation == "pgdata" else "identity")
    if mutation == "network":
        observed["NetworkSettings"]["Networks"] = {"shared": {"NetworkID": NETWORK}}
    elif mutation == "mount":
        observed["Mounts"][0]["Destination"] = "/workspace"
    elif mutation == "writable":
        observed["Mounts"][0]["RW"] = True
    elif mutation == "image":
        observed["Image"] = "foreign"
    elif mutation == "anonymous":
        observed["Mounts"].append(
            {
                "Type": "volume",
                "Name": "anonymous-data",
                "Destination": "/var/lib/postgresql/data",
                "RW": True,
            }
        )
    elif mutation == "pgdata":
        observed["HostConfig"]["Tmpfs"] = {}
    else:
        observed = container("prepare")
        observed["HostConfig"]["NetworkMode"] = "bridge"
    with pytest.raises(ValueError):
        checker.validate_container(observed, PROJECT, IMAGE, NETWORK)


def volume():
    return {
        "Labels": {
            "com.docker.compose.project": PROJECT,
            "com.docker.compose.volume": "keys",
        },
        "Driver": "local",
        "Options": {
            "type": "tmpfs",
            "device": "tmpfs",
            "o": "size=2m,uid=10001,gid=10001,mode=0755",
        },
    }


@pytest.mark.parametrize(
    "bad", [None, "driver", "device", "type", "options", "project"]
)
def test_secret_volumes_are_tmpfs_only(bad):
    observed = volume()
    if bad == "driver":
        observed["Driver"] = "external"
    elif bad in ("device", "type"):
        observed["Options"][bad] = "/persistent"
    elif bad == "options":
        observed["Options"]["o"] = "bind"
    elif bad == "project":
        observed["Labels"]["com.docker.compose.project"] = "root-project"
    if bad:
        with pytest.raises(ValueError):
            checker.validate_volume(observed, PROJECT)
    else:
        checker.validate_volume(observed, PROJECT)


@pytest.mark.parametrize(
    "key,value",
    [
        ("IDENTITY_B6_PROJECT", "ticketera"),
        ("IDENTITY_B6_RUN_ID", ""),
        ("IDENTITY_B6_POSTGRES_IMAGE", "postgres:latest"),
        ("IDENTITY_B6_POSTGRES_IMAGE", "postgres:18.1@sha256:" + "d" * 64),
        ("IDENTITY_B6_IMAGE", "arbitrary:latest"),
    ],
)
def test_unsafe_project_or_wrong_postgres(environment, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        checker.configuration()


@pytest.mark.parametrize("image", ["postgres:17", "postgres:17.7@sha256:" + "d" * 64])
def test_local_or_pinned_postgres_is_supported(environment, monkeypatch, image):
    monkeypatch.setenv("IDENTITY_B6_POSTGRES_IMAGE", image)
    assert checker.configuration()[1] == image


def test_postgres_default_matches_compose(environment, monkeypatch):
    monkeypatch.delenv("IDENTITY_B6_POSTGRES_IMAGE")
    assert checker.configuration()[1] == "postgres:17"


def test_preflight_refuses_existing_resources(environment, monkeypatch):
    calls = []

    def docker(*args):
        calls.append(args)
        if args[0] == "info":
            return '"linux"'
        if args[:2] == ("container", "ls"):
            return "preexisting-container"
        return "{}"

    monkeypatch.setattr(checker, "docker", docker)
    with pytest.raises(ValueError, match="do not adopt"):
        checker.preflight()
    assert not any("create" in call or "start" in call for call in calls)


def test_complete_inspection_uses_actual_docker_queries(environment, monkeypatch):
    observed = [container(service) for service in sorted(checker.SERVICES)]
    for index, item in enumerate(observed):
        item["Id"] = f"{index + 1:064x}"
    names = [f"{PROJECT}_{key}" for key in sorted(checker.VOLUMES)]
    network = {
        "Id": NETWORK,
        "Internal": True,
        "Driver": "bridge",
        "Containers": {},
        "Name": f"{PROJECT}_isolated",
        "Labels": {"com.docker.compose.project": PROJECT},
    }
    volumes = []
    for key in sorted(checker.VOLUMES):
        item = copy.deepcopy(volume())
        item["Labels"]["com.docker.compose.volume"] = key
        volumes.append(item)

    def docker(*args):
        if args[:2] == ("container", "ls"):
            return "\n".join(item["Id"] for item in observed)
        if args[:2] == ("network", "ls"):
            return NETWORK
        if args[:2] == ("volume", "ls"):
            return "\n".join(names)
        if args[:2] == ("network", "inspect"):
            return json.dumps([network])
        if args[:2] == ("image", "inspect"):
            return json.dumps([{"Id": IMAGE}])
        if args[:2] == ("volume", "inspect"):
            return json.dumps(volumes)
        if args[0] == "inspect":
            return json.dumps(observed)
        pytest.fail("Unexpected Docker operation")

    monkeypatch.setattr(checker, "docker", docker)
    checker.inspect_created()
    network["Containers"] = {"foreign": {}}
    with pytest.raises(ValueError, match="Foreign network"):
        checker.inspect_created()


def test_shared_bootstrap_has_no_fake_manifest():
    secret = MigratorSecrets(
        run_id=RUN_ID, password=SecretStr("m" * 40), fixture_nonce=SecretStr("n" * 40)
    )
    plan = build_compose_bootstrap_plan(RUN_ID, secret)
    assert plan.database == f"identity_b6_test_{RUN_ID}"
    assert plan.roles.migrator == f"identity_migrator_{RUN_ID}"
    assert plan.roles.administrator == f"identity_admin_{RUN_ID}"
    assert {step.phase for step in plan.steps} == {
        AdminPhase.ROLES,
        AdminPhase.DATABASE,
        AdminPhase.HARDEN,
        AdminPhase.SCHEMAS,
        AdminPhase.MARKER,
        AdminPhase.DECOYS,
    }
    assert "m" * 40 not in repr(plan) and "n" * 40 not in repr(plan)
    with pytest.raises(ContractError):
        build_compose_bootstrap_plan("f" * 32, secret)


def test_prepare_creates_only_ephemeral_keys_and_distinct_accounts(
    monkeypatch, tmp_path
):
    for name in ("ADMIN", "APPLICATION", "TESTING", "KEYS"):
        path = tmp_path / name
        path.mkdir()
        monkeypatch.setattr(runtime, name, path)
    monkeypatch.setattr(runtime, "require_tmpfs", lambda path: None)
    monkeypatch.setenv("IDENTITY_B6_RUN_ID", RUN_ID)
    runtime.prepare()
    admin = json.loads((runtime.ADMIN / "credentials.json").read_text())
    application = json.loads((runtime.APPLICATION / "credentials.json").read_text())
    testing = json.loads((runtime.TESTING / "credentials.json").read_text())
    bootstrap = json.loads((runtime.TESTING / "bootstrap.json").read_text())
    assert bootstrap["username"] == f"identity_bootstrap_{RUN_ID}"
    assert bootstrap["username"] not in (application["username"], testing["username"])
    assert bootstrap["password"] not in {
        admin["password"],
        admin["migrator_password"],
        admin["marker"],
        application["password"],
        testing["password"],
    }
    assert (
        len(
            {
                admin["password"],
                admin["migrator_password"],
                admin["marker"],
                application["password"],
                testing["password"],
            }
        )
        == 5
    )
    assert (runtime.KEYS / "private.pem").stat().st_mode & 0o777 == 0o600
    public = json.loads((runtime.KEYS / "jwks.json").read_text())
    assert set(public["keys"][0]) == {"kty", "kid", "use", "alg", "n", "e"}
    from app.infrastructure.tokens import TokenService

    TokenService((runtime.KEYS / "private.pem").read_bytes(), public, f"b6-{RUN_ID}")
    with pytest.raises(RuntimeError, match="fresh empty"):
        runtime.prepare()


def test_runtime_rejects_unmounted_credentials_before_connecting(tmp_path):
    with pytest.raises(RuntimeError):
        runtime.require_tmpfs(tmp_path)
    with pytest.raises(RuntimeError):
        with runtime.persistence_context():
            pytest.fail("No mounted run must not yield a runtime")


def test_fixed_destination_and_no_external_urls():
    credentials = dict(
        run_id=RUN_ID, username=f"identity_app_{RUN_ID}", password="synthetic"
    )
    url = runtime.connection_url(credentials)
    assert url.host == "postgres-integration" and url.port == 5432 and not url.query
    assert url.database == f"identity_b6_test_{RUN_ID}"
    with pytest.raises(ValueError):
        runtime.connection_url({**credentials, "username": "postgres"})


def test_entrypoints_sanitize_failures(monkeypatch, capsys):
    secret = "synthetic-no-print-secret"
    monkeypatch.setattr(runtime.sys, "argv", ["runtime", "setup"])

    def fail():
        raise RuntimeError(secret)

    monkeypatch.setattr(runtime, "setup", fail)
    assert runtime.main() == 1
    monkeypatch.setattr(checker.sys, "argv", ["checker", "preflight"])
    monkeypatch.setattr(checker, "preflight", fail)
    assert checker.main() == 1
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err


@pytest.mark.parametrize("known", [False, True])
def test_runtime_migration_diagnostic_is_allowlisted(monkeypatch, capsys, known):
    secret = "synthetic-dsn-private-key-password"
    monkeypatch.setattr(runtime.sys, "argv", ["runtime", "setup"])

    def fail():
        try:
            raise RuntimeError(secret)
        except RuntimeError:
            raise runtime.OnlineMigrationError(
                "Migration role privileges rejected" if known else secret,
                failed_checks=("foreign_column_write", secret),
            ) from None

    monkeypatch.setattr(runtime, "setup", fail)
    assert runtime.main() == 1
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    diagnostic = json.loads(captured.err.splitlines()[0])
    assert diagnostic == {
        "code": "PRIVILEGE_POLICY_REJECTED" if known else "MIGRATION_REJECTED",
        "failed_checks": ["foreign_column_write"],
    }
    assert "details suppressed" in captured.err


def test_native_compose_lifecycle_and_offline_build():
    compose = (ROOT / "integration/compose.yaml").read_text()
    launch = (ROOT / "integration/run_compose.sh").read_text()
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "service_completed_successfully" in compose and "service_healthy" in compose
    assert "internal: true" in compose and "ports:" not in compose
    assert "container_name:" not in compose and "external:" not in compose
    assert "type: tmpfs" in compose and "PGDATA: /var/lib/postgresql/data" in compose
    assert "FROM python:3.12-slim" in dockerfile
    assert "pip install --no-cache-dir '.[dev]'" in dockerfile
    assert "pip check" in dockerfile and "pip freeze --all" in dockerfile
    assert "wheels/" not in dockerfile and "requirements-b6.lock" not in dockerfile
    assert launch.index("check_compose.py preflight") < launch.index(
        "create --no-build"
    )
    assert launch.index("check_compose.py inspect") < launch.index("up -d")
    assert "--no-recreate" in launch and "trap cleanup EXIT" in launch
    assert "down --volumes" in launch and "prune" not in launch
    assert "--env-file integration/compose.env" in launch


def test_real_cases_use_no_http_overrides_or_postgresql_doubles():
    for name in (
        "persistence_cases.py",
        "authentication_cases.py",
        "functional_cases.py",
    ):
        source = (ROOT / "integration" / name).read_text()
        assert "dependency_overrides" not in source
        assert "TestClient" not in source
        assert "monkeypatch" not in source
        assert "unittest.mock" not in source


def test_build_tls_uses_secret_and_temporary_combined_trust():
    dockerfile = (ROOT / "Dockerfile").read_text()
    installation = dockerfile.split("RUN --mount=type=secret", 1)[1].split("\nCOPY", 1)[
        0
    ]
    assert "id=corporate_ca,target=/run/secrets/corporate_ca" in installation
    assert "--mount=type=tmpfs,target=/run/build-tls" in installation
    assert (
        "cat /etc/ssl/certs/ca-certificates.crt > /run/build-tls/ca-bundle.pem"
        in installation
    )
    assert (
        "cat /run/secrets/corporate_ca >> /run/build-tls/ca-bundle.pem" in installation
    )
    for variable in ("PIP_CERT", "REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
        assert f"{variable}=/run/build-tls/ca-bundle.pem" in installation
        assert not any(
            line.startswith("ENV") and variable in line
            for line in dockerfile.splitlines()
        )
    assert installation.index("export PIP_CERT") < installation.index("pip install")
    assert "ssl.create_default_context(cafile=" in installation
    assert 'load_verify_locations(cafile="/run/secrets/corporate_ca")' in installation
    assert not any(
        line.startswith(("COPY", "ADD")) and "corporate_ca" in line
        for line in dockerfile.splitlines()
    )
    for unsafe in ("--trusted-host", "CERT_NONE", "PYTHONHTTPSVERIFY=0", "http://pypi"):
        assert unsafe not in dockerfile


def test_combined_bundle_retains_public_roots_and_verification(tmp_path):
    # Real OpenSSL parsing, no sockets: a synthetic CA models the IT-provided PEM.
    public = Path(ssl.get_default_verify_paths().cafile).read_bytes()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "B6 ephemeral test CA")])
    now = datetime.now(UTC)
    ca = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    bundle = tmp_path / "combined.pem"
    bundle.write_bytes(public + b"\n" + ca.public_bytes(serialization.Encoding.PEM))
    context = ssl.create_default_context(cafile=str(bundle))
    normal = ssl.create_default_context(cafile=ssl.get_default_verify_paths().cafile)
    trusted = set(context.get_ca_certs(binary_form=True))
    assert set(normal.get_ca_certs(binary_form=True)).issubset(trusted)
    assert ca.public_bytes(serialization.Encoding.DER) in trusted
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_preparation_retains_tmpfs_mounts_between_jobs(monkeypatch):
    ready, release = Event(), Event()
    monkeypatch.setattr(runtime, "prepare", ready.set)
    monkeypatch.setattr(runtime, "Event", lambda: release)
    worker = Thread(target=runtime.prepare_and_hold)
    worker.start()
    try:
        assert ready.wait(timeout=5)
        assert worker.is_alive()
    finally:
        release.set()
        worker.join(timeout=5)
    assert not worker.is_alive()


def test_prepared_health_requires_completed_generation(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "KEYS", tmp_path)
    monkeypatch.setattr(runtime, "require_tmpfs", lambda path: None)
    with pytest.raises(RuntimeError, match="not prepared"):
        runtime.prepared()
    (tmp_path / ".prepared").write_text("ready")
    runtime.prepared()


@pytest.mark.parametrize("fail_migration", [False, True, "security"])
def test_setup_uses_shared_sql_then_coordinator_and_marks_ready_last(
    monkeypatch, fail_migration
):
    admin = dict(
        run_id=RUN_ID, password="a" * 40, migrator_password="m" * 40, marker="n" * 40
    )
    app = dict(run_id=RUN_ID, username=f"identity_app_{RUN_ID}", password="p" * 40)
    test = dict(run_id=RUN_ID, username=f"identity_test_{RUN_ID}", password="t" * 40)
    documents = {runtime.ADMIN: admin, runtime.APPLICATION: app, runtime.TESTING: test}
    bootstrap = dict(
        run_id=RUN_ID, username=f"identity_bootstrap_{RUN_ID}", password="b" * 40
    )

    def load_document(path):
        return bootstrap if path.name == "bootstrap.json" else documents[path.parent]

    monkeypatch.setattr(runtime, "document", load_document)
    events = []
    statements = []

    class Connection:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            events.append(
                ("connect", self.options["dbname"], self.options["autocommit"])
            )
            return self

        def __exit__(self, exc_type, *args):
            events.append("rollback" if exc_type else "commit-close")

        def execute(self, statement, bindings=()):
            if isinstance(statement, str) and "server_version_num" in statement:
                row = (
                    170007,
                    self.options["dbname"],
                    self.options["user"],
                    self.options["user"],
                )
            elif isinstance(statement, str) and "log_statement" in statement:
                row = ("none", "0", "0", "panic", "terse", "-1", "-1", "0")
            else:
                events.append("sql")
                statements.append(statement.as_string())
                row = ()
            return SimpleNamespace(fetchone=lambda: row)

    def connect(**options):
        return Connection({"autocommit": False, **options})

    monkeypatch.setattr(psycopg, "connect", connect)

    class Engine:
        def connect(self):
            return Connection(
                dict(dbname="migration", user="migrator", autocommit=False)
            )

        def dispose(self):
            events.append("dispose")

    monkeypatch.setattr(runtime, "engine", lambda credentials: Engine())

    def migration(conn, settings, target, operation):
        events.append(operation)
        assert target.run_id == RUN_ID
        assert target.database == f"identity_b6_test_{RUN_ID}"
        if fail_migration is True:
            raise RuntimeError("synthetic migration failure")

    monkeypatch.setattr(runtime, "run_migration", migration)

    def security(*args):
        events.append("security")
        assert "ready" not in events and "privileges" not in events
        assert not any("CREATE ROLE" in s and "identity_app_" in s for s in statements)
        if fail_migration == "security":
            raise runtime.SecurityCheckError("table_insert", "RESTORE")

    monkeypatch.setattr(runtime, "run_security_checks", security)
    monkeypatch.setattr(runtime, "catalog_snapshot", lambda conn: ("stable",))
    monkeypatch.setattr(
        runtime, "validate_identity_storage", lambda conn: {"catalog_checked": True}
    )
    monkeypatch.setattr(
        runtime, "validate_catalog", lambda conn: events.append("catalog")
    )
    monkeypatch.setattr(runtime, "check_server", lambda *args: events.append("server"))
    monkeypatch.setattr(
        runtime,
        "validate_application_privileges",
        lambda conn: events.append("privileges"),
    )
    monkeypatch.setattr(runtime, "write_new", lambda *args: events.append("ready"))
    if fail_migration == "security":
        with pytest.raises(runtime.SecurityCheckError):
            runtime.setup()
        assert "ready" not in events and "privileges" not in events
        assert events[-1] == "dispose"
    elif fail_migration:
        with pytest.raises(RuntimeError, match="synthetic migration failure"):
            runtime.setup()
        assert "ready" not in events
        assert "rollback" in events and events[-1] == "dispose"
    else:
        runtime.setup()
        assert events[-1] == "ready"
        operations = [e for e in events if isinstance(e, runtime.MigrationOperation)]
        assert operations == [
            runtime.MigrationOperation.UPGRADE,
            runtime.MigrationOperation.CURRENT,
            runtime.MigrationOperation.CHECK,
            runtime.MigrationOperation.UPGRADE,
        ]
        assert events.index("privileges") < events.index("ready")
        assert events.index("catalog") > events.index("security")
        assert (
            f'GRANT DELETE ON identity.user_roles TO "{app["username"]}"' in statements
        )
        assert (
            f'GRANT SELECT ON identity.users TO "{bootstrap["username"]}"' in statements
        )
        assert (
            f'GRANT SELECT, INSERT ON identity.user_roles TO "{bootstrap["username"]}"'
            in statements
        )


@pytest.mark.parametrize(
    "mutation",
    [None, "table", "owner", "null-owner", "version", "foreign", "toast", "index"],
)
def test_storage_metadata_validation_is_read_only_and_fails_closed(mutation):
    # Synthetic result rows test validation, never real PostgreSQL catalogs.
    tables = [
        ("alembic_version", "r", True, 1),
        ("user_roles", "r", True, 2),
        ("users", "r", True, 3),
    ]
    versions = [("identity",)]
    auxiliaries = [(20, 2, "t"), (21, 2, "i"), (30, 3, "t"), (31, 3, "i")]
    foreign = [(20,), (21,), (30,), (31,)]
    if mutation == "table":
        tables.append(("unexpected-sensitive-name", "r", True, 4))
    elif mutation in ("owner", "null-owner"):
        tables[2] = ("users", "r", None if mutation == "null-owner" else False, 3)
    elif mutation == "version":
        versions.append(("public",))
    elif mutation == "foreign":
        foreign.append((99,))
    elif mutation in ("toast", "index"):
        auxiliaries.pop(0 if mutation == "toast" else 1)
        foreign = [(row[0],) for row in auxiliaries]
    results = iter([tables, versions, auxiliaries, foreign])
    statements = []

    def execute(statement):
        statements.append(str(statement))
        return SimpleNamespace(all=lambda: next(results))

    connection = SimpleNamespace(execute=execute)
    if mutation is None:
        assert runtime.validate_identity_storage(connection) == {
            "identity_tables": 3,
            "version_in_identity": True,
            "toast_tables": 2,
            "toast_indexes": 2,
            "unexpected_foreign_owned_relations": 0,
        }
    else:
        with pytest.raises(RuntimeError) as error:
            runtime.validate_identity_storage(connection)
        assert "unexpected-sensitive-name" not in str(error.value)
    assert all(sql.lstrip().startswith(("SELECT", "WITH")) for sql in statements)
