"""R-04 failure precedence; synthetic exceptions only, never real connections."""

import json
from contextlib import contextmanager

import pytest

from integration import test_migrations_postgres as migrations
from integration.functional_cases import _checked_cleanup


@pytest.mark.parametrize("principal", [False, True])
@pytest.mark.parametrize("dispose_failed", [False, True])
@pytest.mark.parametrize("verify_failed", [False, True])
def test_failure_identity_precedence_independent_cleanup_and_safe_output(
    principal, dispose_failed, verify_failed, capsys
):
    primary = ValueError("synthetic-private-primary-DSN")
    disposed = RuntimeError("synthetic-private-dispose-token")
    verified = AssertionError("synthetic-private-snapshot-SQL")
    events = []

    def dispose():
        events.append("dispose")
        if dispose_failed:
            raise disposed

    def verify():
        events.append("verify")
        if verify_failed:
            raise verified

    expected = primary if principal else disposed if dispose_failed else verified

    def execute():
        with _checked_cleanup(dispose, verify):
            events.append("body")
            if principal:
                raise primary

    if principal or dispose_failed or verify_failed:
        with pytest.raises(type(expected)) as error:
            execute()
        assert error.value is expected
    else:
        execute()
    assert events == ["body", "dispose", "verify"]
    output = capsys.readouterr()
    assert "synthetic-private" not in output.err + output.out
    records = [json.loads(line) for line in output.err.splitlines()]
    assert records == [
        {"code": "R04_CLEANUP_FAILURE", "stage": stage, "primary_failed": principal}
        for stage, failed in (
            ("DISPOSE", dispose_failed),
            ("DECOY_VERIFY", verify_failed),
        )
        if failed
    ]


@pytest.mark.parametrize("sink_failure", [OSError, KeyboardInterrupt])
def test_broken_diagnostic_sink_cannot_replace_primary_or_skip_verification(
    monkeypatch,
    sink_failure,
):
    events = []
    primary = ValueError("synthetic-private")

    class Broken:
        def write(self, value):
            raise sink_failure("synthetic-private")

    def dispose():
        raise RuntimeError("synthetic-private")

    monkeypatch.setattr("integration.functional_cases.sys.stderr", Broken())
    with pytest.raises(ValueError) as error:
        with _checked_cleanup(dispose, lambda: events.append("verified")):
            raise primary
    assert error.value is primary
    assert events == ["verified"]


@pytest.mark.parametrize("failure", [KeyboardInterrupt, SystemExit])
def test_control_flow_exceptions_also_release_independent_resources(failure, capsys):
    events = []
    original = failure()
    with pytest.raises(failure) as error:
        with _checked_cleanup(
            lambda: events.append("disposed"), lambda: events.append("verified")
        ):
            raise original
    assert error.value is original
    assert events == ["disposed", "verified"]
    assert capsys.readouterr().err == ""


def test_autogeneration_primary_survives_restore_and_verification_failures(
    monkeypatch, capsys
):
    original = ValueError("synthetic-private-primary")
    events = []

    class Connection:
        @contextmanager
        def begin(self):
            yield

        def execute(self, statement):
            if "SET NOT NULL" in str(statement):
                events.append("restore")
                raise RuntimeError("synthetic-private-restore")

    def migrate(*args):
        events.append("check")
        if events.count("check") == 2:
            raise original
        if events.count("check") == 3:
            raise RuntimeError("synthetic-private-final-check")

    monkeypatch.setattr(migrations, "_rebuild", lambda *args: None)
    monkeypatch.setattr(migrations, "_seed_synthetic", lambda *args: None)
    monkeypatch.setattr(migrations, "_state", lambda *args: ("state",))
    monkeypatch.setattr(migrations, "_catalog", lambda *args: ("foreign",))
    monkeypatch.setattr(migrations, "_migrate", migrate)
    with pytest.raises(ValueError) as error:
        migrations._autogeneration_divergence(Connection(), None, None)
    assert error.value is original
    assert events == ["check", "check", "restore", "check"]
    output = capsys.readouterr()
    assert "synthetic-private" not in output.err + output.out
    assert [json.loads(line)["stage"] for line in output.err.splitlines()] == [
        "RESTORE",
        "STATE_VERIFY",
    ]
