"""B7 diagnostics with synthetic errors/CLI output; no PostgreSQL or Docker."""

import json
import os
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import ProgrammingError, SQLAlchemyError
from test_administration_storage import Connection, Session

from app.application.errors import B7StorageError, PersistenceError
from app.infrastructure.db.admin_policy import (
    BOOTSTRAP_ACCESS_SQL,
    verify_bootstrap_account,
)
from app.infrastructure.db.unit_of_work import SQLAlchemyUnitOfWork
from app.infrastructure.diagnostics import (
    DIAGNOSTIC_CODE,
    emit_failure,
    failure_record,
    project_record,
)
from integration import administration_cases as cases
from integration.diagnostic_support import (
    CliResult,
    IntegrationFailure,
    project_failure,
    require_application_rejection,
    require_cli,
)

SECRET = "synthetic-password-token-dsn-private-key"


def test_policy_query_error_keeps_safe_stage_sqlstate_and_original_type():
    connection = Connection()
    original_execute = connection.execute

    def execute(statement, params=None):
        if statement is BOOTSTRAP_ACCESS_SQL:
            original = Exception(SECRET)
            original.sqlstate = "42501"
            raise ProgrammingError("SQL " + SECRET, {"password": SECRET}, original)
        return original_execute(statement, params)

    connection.execute = execute
    with pytest.raises(B7StorageError) as error:
        verify_bootstrap_account(connection)
    record = failure_record(error.value, "BOOTSTRAP_EXECUTION")
    assert record["stage"] == "BOOTSTRAP_ACCESS_QUERY"
    assert any(
        e["type"] == "ProgrammingError" and e["sqlstate"] == "42501"
        for e in record["errors"]
    )
    assert SECRET not in json.dumps(record)
    assert project_record(record) == record


@pytest.mark.parametrize(
    "key,value,expected",
    [
        ("users_write", True, "true"),
        ("roles_read", None, "null"),
        ("roles_insert", "missing", "missing"),
        ("foreign_data_read", 0, "unexpected"),
        ("login_user", SECRET, "mismatch"),
    ],
)
def test_policy_rejections_identify_only_internal_checks(key, value, expected):
    connection = Connection()
    if value == "missing":
        del connection.access[key]
    else:
        connection.access[key] = value
    with pytest.raises(B7StorageError) as error:
        verify_bootstrap_account(connection)
    record = failure_record(error.value)
    assert record["stage"] == "BOOTSTRAP_ACCESS_REJECTED"
    assert record["failed_checks"][key] == expected
    assert SECRET not in json.dumps(record)


def test_uow_preserves_policy_rejection_and_rolls_back():
    session = Session()
    session.conn.flags["memberships"] = True
    with pytest.raises(B7StorageError) as error:
        with SQLAlchemyUnitOfWork(lambda: session) as work:
            work.prepare_bootstrap()
    assert failure_record(error.value)["failed_checks"] == {"memberships": "true"}
    assert session.events[-2:] == ["rollback", "close"]
    assert "commit" not in session.events


@pytest.mark.parametrize("part", ["connection", "isolation", "lock"])
def test_transaction_preparation_has_distinct_safe_stage(part):
    session = Session()
    if part == "connection":

        def broken(**kwargs):
            raise SQLAlchemyError(SECRET)

        session.connection = broken
    elif part == "isolation":
        session.conn.isolation = "REPEATABLE READ"
    else:
        session.conn.fail = True
    with pytest.raises(PersistenceError) as error:
        with SQLAlchemyUnitOfWork(lambda: session) as work:
            work.prepare_bootstrap()
    record = failure_record(error.value)
    assert record["stage"] == "ADMIN_" + part.upper()
    assert SECRET not in json.dumps(record)


def test_untrusted_error_metadata_is_filtered_and_cycles_are_bounded(capsys):
    error_type = type(SECRET, (Exception,), {})
    error = error_type(SECRET)
    error.__context__ = error
    record = failure_record(error, SECRET)
    assert record["stage"] == "UNKNOWN_STAGE"
    assert record["errors"][0]["type"] == "OTHER_EXCEPTION"
    assert len(record["errors"]) == 1
    forged = {
        "code": DIAGNOSTIC_CODE,
        "stage": SECRET,
        "errors": [
            {
                "type": SECRET,
                "sqlstate": SECRET,
                "message": SECRET,
                "locations": [{"file": SECRET, "function": SECRET, "line": 1}],
            }
        ],
        "failed_checks": {SECRET: "true", "users_write": SECRET},
        "password": SECRET,
    }
    assert SECRET not in json.dumps(project_record(forged))
    emit_failure(error, SECRET)
    output = capsys.readouterr()
    assert SECRET not in output.err + output.out


def test_generic_internal_error_cannot_prove_application_rejection():
    result = CliResult(1, "INTERNAL_ERROR", [], [])
    with pytest.raises(IntegrationFailure) as error:
        require_application_rejection(result)
    assert error.value.record["reason"] == "WRONG_REJECTION_REASON"
    rejection = failure_record(
        B7StorageError("BOOTSTRAP_ACCESS_REJECTED", {"users_write": "true"})
    )
    require_application_rejection(CliResult(1, "INTERNAL_ERROR", [], [rejection]))
    with pytest.raises(IntegrationFailure) as failure:
        require_cli(result, 0, "APPLIED", "fixture.administrator")
    assert project_failure(failure.value.record) == failure.value.record
    assert failure.value.record["phase"] == "fixture.administrator"


def test_negative_case_requires_positive_control_before_app_credential(monkeypatch):
    calls = []
    monkeypatch.setattr(
        cases, "register", lambda client: ({"id": str(uuid4())}, "synthetic")
    )

    def broken_cli(target):
        calls.append(target)
        return CliResult(1, "INTERNAL_ERROR", [], [])

    def forbidden_document(path):
        pytest.fail("Must not test app credential before a working bootstrap")

    monkeypatch.setattr(cases, "cli", broken_cli)
    monkeypatch.setattr(cases, "document", forbidden_document)
    with pytest.raises(IntegrationFailure) as error:
        cases.test_bootstrap_rejects_application_account(object())
    assert len(calls) == 1
    assert error.value.record["phase"] == "bootstrap.initial"


@pytest.mark.parametrize("output", ["diagnostic", "malformed", "secret", "timeout"])
def test_cli_transport_never_forwards_child_output(monkeypatch, output):
    credentials = {
        "run_id": "d" * 32,
        "username": "identity_bootstrap_" + "d" * 32,
        "password": SECRET,
        "operator_id": str(uuid4()),
    }
    monkeypatch.setattr(cases, "document", lambda path: credentials)
    diagnostic = failure_record(
        B7StorageError("BOOTSTRAP_ACCESS_REJECTED", {"users_write": "true"})
    )

    def child(command, **kwargs):
        assert all(SECRET not in str(arg) for arg in command)
        if output == "timeout":
            raise subprocess.TimeoutExpired(command, 30, output=SECRET, stderr=SECRET)
        stdout = json.dumps({"code": "INTERNAL_ERROR"})
        if output == "malformed":
            stdout = "not-json"
        if output == "secret":
            stdout = SECRET
        return SimpleNamespace(
            returncode=1, stdout=stdout, stderr=json.dumps(diagnostic)
        )

    monkeypatch.setattr(cases.subprocess, "run", child)
    if output == "diagnostic":
        result = cases.cli(uuid4())
        assert result.diagnostics == [diagnostic]
        with pytest.raises(IntegrationFailure) as error:
            require_cli(result, 0, "APPLIED", "bootstrap.initial")
        assert (
            error.value.record["diagnostics"][0]["stage"] == "BOOTSTRAP_ACCESS_REJECTED"
        )
    else:
        with pytest.raises(IntegrationFailure) as error:
            cases.cli(uuid4())
    assert SECRET not in str(error.value)


def test_pytest_plugin_keeps_failures_and_fixture_errors_without_secrets(tmp_path):
    # Synthetic child tests deliberately leak into captures, messages and IDs.
    source = tmp_path / "test_safe.py"
    source.write_text(
        "import pytest, warnings, json, sys\n"
        f"SECRET = {SECRET!r}\n"
        "@pytest.fixture\n"
        "def broken():\n"
        "    print(SECRET)\n"
        "    raise RuntimeError(SECRET)\n"
        "def test_fixture(broken): pass\n"
        "@pytest.mark.parametrize('value', [SECRET], ids=[SECRET])\n"
        "def test_assertion(value):\n"
        "    print(value)\n"
        "    sys.stderr.write(json.dumps({'code':'R04_CLEANUP_FAILURE', "
        "'stage':'DISPOSE','primary_failed':True,'sql':SECRET})+'\\n')\n"
        "    sys.stderr.write(json.dumps({'code':'R04_CLEANUP_FAILURE', "
        "'stage':SECRET,'primary_failed':True})+'\\n')\n"
        "    sys.stderr.write('['*1500+'0'+']'*1500+'\\n')\n"
        "    warnings.warn(value)\n"
        "    assert value == 'other'\n"
        "class DamagedError(Exception):\n"
        "    @property\n"
        "    def sqlstate(self): raise RuntimeError(SECRET)\n"
        "def test_formaterror(): raise DamagedError(SECRET)\n"
    )
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-o",
            "addopts=",
            "-q",
            "--tb=no",
            "--show-capture=no",
            "--disable-warnings",
            "-p",
            "no:cacheprovider",
            "-p",
            "integration.safe_diagnostics",
            str(source),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    assert SECRET not in result.stdout + result.stderr
    assert "2 failed" in result.stdout and "1 error" in result.stdout
    lines = [
        line.split("B7_DIAGNOSTIC ", 1)[1]
        for line in result.stdout.splitlines()
        if line.startswith("B7_DIAGNOSTIC ")
    ]
    records = [json.loads(line) for line in lines]
    assert {r["when"] for r in records} == {"setup", "call"}
    assert all(r["case"] == "OTHER_TEST" for r in records)
    assert [r["cleanup_failures"] for r in records if "cleanup_failures" in r] == [
        [{"stage": "DISPOSE", "primary_failed": True}]
    ]
