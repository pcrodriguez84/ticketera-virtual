"""Administrative phase lifecycle verified only with in-memory doubles."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from psycopg.pq import TransactionStatus
from test_integration_connections import forbid_network as forbid_network
from test_integration_connections import manifest as manifest
from test_integration_connections import secrets as secrets
from test_integration_runner import request_for

from integration import bootstrap as b
from integration.connections import IntegrationError
from integration.contracts import ErrorCode
from integration.fixture import AdminPhase as P


@pytest.mark.parametrize(
    "fail", [None, P.ROLES, P.DATABASE, P.HARDEN, "validate", "close"]
)
def test_admin_lifecycle_and_partial_failure(manifest, secrets, monkeypatch, fail):
    request = request_for(manifest, secrets, setup=True)
    events = []
    clients = []

    class Connection:
        def __init__(self, database, autocommit):
            self.database = database
            self.autocommit = autocommit
            self.active = False
            self.info = SimpleNamespace(transaction_status=TransactionStatus.IDLE)

        @contextmanager
        def transaction(self):
            assert not self.autocommit and not self.active
            self.active = True
            events.append((self, "begin"))
            try:
                yield
            except BaseException:
                events.append((self, "rollback"))
                raise
            else:
                events.append((self, "commit"))
            finally:
                self.active = False

        def close(self):
            events.append((self, "close"))
            if fail == "close":
                raise RuntimeError(request.administrator_password)

    def connect(r, database, autocommit=False):
        client = Connection(database, autocommit)
        clients.append(client)
        return client

    def validate(client, r, database):
        events.append((client, "validate"))
        if fail == "validate":
            raise RuntimeError(request.password)

    def steps(client, steps, r):
        for step in steps:
            events.append((client, step.phase))
            assert client.autocommit is (step.phase is P.DATABASE)
            assert client.active is (step.phase is not P.DATABASE)
            if fail is step.phase:
                raise RuntimeError(request.password)

    monkeypatch.setattr(b, "_accredit_setup", lambda r: None)
    monkeypatch.setattr(b, "_client_environment", lambda: None)
    monkeypatch.setattr(b, "_connect", connect)
    monkeypatch.setattr(b, "_validate", validate)
    monkeypatch.setattr(b, "_steps", steps)
    if fail is None:
        b.bootstrap(request)
        role_clients = {id(c) for c, phase in events if phase is P.ROLES}
        assert role_clients == {id(clients[0])}
        assert events.index((clients[0], "commit")) < events.index(
            (clients[1], P.DATABASE)
        )
        assert clients[2].database == request.manifest.destination.database
        assert clients[2] is not clients[0]
    else:
        with pytest.raises(IntegrationError) as caught:
            b.bootstrap(request)
        assert request.password not in str(caught.value)
        assert caught.value.__context__ is None
        if fail == "close":
            assert caught.value.code is ErrorCode.CLEANUP_FAILED
        if fail is P.ROLES:
            assert len(clients) == 1
            assert (clients[0], "rollback") in events
        if fail is P.HARDEN:
            assert (clients[2], "rollback") in events
    assert sum(phase == "close" for _, phase in events) == len(clients)


def test_default_admin_inspector_blocked(manifest, secrets, monkeypatch):
    monkeypatch.setattr(b, "_connect", lambda *a, **k: pytest.fail("connector reached"))
    with pytest.raises(IntegrationError) as error:
        b.bootstrap(request_for(manifest, secrets, setup=True))
    assert error.value.code is ErrorCode.PROVENANCE_UNAVAILABLE


@pytest.mark.parametrize(
    "mismatch",
    [None, "hostaddr", "server", "database", "administrator", "cluster", "logging"],
)
def test_actual_identity_and_logging_queries(manifest, secrets, mismatch):
    request = request_for(manifest, secrets, setup=True)
    admin = f"identity_admin_{manifest.run_id}"
    row = ["postgres", admin, admin, 170000, "12345"]
    if mismatch == "server":
        row[3] = 160000
    if mismatch == "database":
        row[0] = "shared_database"
    if mismatch == "administrator":
        row[2] = "another_admin"
    if mismatch == "cluster":
        row[4] = "99999"
    settings = {
        "log_statement": "none",
        "log_parameter_max_length": "0",
        "log_parameter_max_length_on_error": "0",
        "log_min_duration_statement": "-1",
        "log_min_duration_sample": "-1",
        "log_transaction_sample_rate": "0",
        "log_min_error_statement": "panic",
        "shared_preload_libraries": "",
        "session_preload_libraries": "",
        "local_preload_libraries": "",
    }
    if mismatch == "logging":
        settings["log_statement"] = "all"
    queries = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query):
            queries.append(query)

        def fetchone(self):
            return tuple(row)

        def fetchall(self):
            return settings.items()

    info = SimpleNamespace(
        host=manifest.destination.host,
        hostaddr="10.99.99.99" if mismatch == "hostaddr" else manifest.destination.host,
        port=5432,
        dbname="postgres",
        user=admin,
    )
    connection = SimpleNamespace(info=info, cursor=Cursor)
    if mismatch is None:
        b._validate(connection, request, "postgres")
        assert len(queries) == 2
    else:
        with pytest.raises(IntegrationError):
            b._validate(connection, request, "postgres")
    assert all(
        request.password not in q and request.administrator_password not in q
        for q in queries
    )


def test_step_materialization_uses_existing_plan_and_checks_expiry(manifest, secrets):
    from integration.fixture import build_bootstrap_plan

    request = request_for(manifest, secrets, setup=True)
    plan = build_bootstrap_plan(request.manifest, request.secrets())
    executed = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query, bindings):
            executed.append((query, bindings))

    b._steps(SimpleNamespace(cursor=Cursor), plan.steps, request)
    assert len(executed) == len(plan.steps)
    assert any(request.fixture_nonce in bindings for _, bindings in executed)
    assert all(not isinstance(query, str) for query, _ in executed)
