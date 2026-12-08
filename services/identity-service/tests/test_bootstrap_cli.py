"""CLI output/configuration tests. No database connection is opened."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.application.errors import AdministrationError
from app.cli import bootstrap_admin as cli


@pytest.fixture(autouse=True)
def forbid_database(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("CLI offline test attempted database construction")

    monkeypatch.setattr(cli, "Database", forbidden)


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["bad-secret"],
        [str(uuid4()), "password-secret"],
        ["--dsn", "synthetic-secret"],
    ],
)
def test_invalid_arguments_never_echo_input(args, capsys):
    assert cli.main(args) == 1
    output = capsys.readouterr()
    assert json.loads(output.out) == {"code": "VALIDATION_ERROR"}
    assert "secret" not in output.out + output.err


def test_no_fallback_to_application_or_migration_credentials(monkeypatch, capsys):
    monkeypatch.delenv("IDENTITY_SERVICE_BOOTSTRAP_DATABASE_URL", raising=False)
    monkeypatch.delenv("IDENTITY_SERVICE_BOOTSTRAP_OPERATOR_ID", raising=False)
    monkeypatch.setenv("IDENTITY_SERVICE_DATABASE_URL", "synthetic-secret")
    monkeypatch.setenv("IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL", "synthetic-secret")
    assert cli.main([str(uuid4())]) == 1
    assert json.loads(capsys.readouterr().out) == {"code": "INTERNAL_ERROR"}


def test_invalid_operator_context_is_sanitized(monkeypatch, capsys):
    monkeypatch.setenv("IDENTITY_SERVICE_BOOTSTRAP_DATABASE_URL", "synthetic-secret")
    monkeypatch.setenv("IDENTITY_SERVICE_BOOTSTRAP_OPERATOR_ID", "sensitive-invalid")
    assert cli.main([str(uuid4())]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out) == {"code": "INTERNAL_ERROR"}
    assert "sensitive" not in output.out + output.err


@pytest.mark.parametrize(
    "result",
    [
        "APPLIED",
        "NO_CHANGE",
        "BOOTSTRAP_ALREADY_INITIALIZED",
        "USER_NOT_FOUND",
        "exception",
    ],
)
def test_cli_uses_independent_config_and_safe_output(monkeypatch, capsys, result):
    operator = uuid4()
    monkeypatch.setenv(
        "IDENTITY_SERVICE_BOOTSTRAP_DATABASE_URL", "synthetic-bootstrap-secret"
    )
    monkeypatch.setenv("IDENTITY_SERVICE_BOOTSTRAP_OPERATOR_ID", str(operator))
    calls = []

    class Database:
        def __init__(self, url):
            assert url.get_secret_value() == "synthetic-bootstrap-secret"

        def unit_of_work(self):
            pytest.fail("Service double must not call SQL")

        def close(self):
            calls.append("closed")

    class Service:
        def __init__(self, work, audit):
            pass

        def execute(self, target, context):
            assert context.actor_id == operator and context.actor_type == "OPERATOR"
            if result == "exception":
                raise RuntimeError("synthetic-secret")
            if result in ("BOOTSTRAP_ALREADY_INITIALIZED", "USER_NOT_FOUND"):
                raise AdministrationError(result)
            return SimpleNamespace(result=result)

    monkeypatch.setattr(cli, "Database", Database)
    monkeypatch.setattr(cli, "BootstrapAdmin", Service)
    assert cli.main([str(uuid4())]) == (0 if result in ("APPLIED", "NO_CHANGE") else 1)
    output = capsys.readouterr()
    assert json.loads(output.out) == {
        "code": "INTERNAL_ERROR" if result == "exception" else result
    }
    assert "secret" not in output.out + output.err
    assert calls == ["closed"]
