"""R-01 orchestration/result regressions, not PostgreSQL ACL evidence."""

import re
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.infrastructure.db.migration_config import MigrationTarget
from app.infrastructure.db.migration_online import (
    MigrationOperation,
    OnlineMigrationError,
)
from integration import coordinator_security_checks as security


def target():
    return MigrationTarget(
        "postgres-integration",
        5432,
        "identity_b6_test_" + "a" * 32,
        "identity_migrator_" + "a" * 32,
        "identity_fixture_" + "a" * 32,
        "a" * 32,
        SecretStr("synthetic-private"),
    )


def test_matrix_is_explicit_and_covers_dispatches_without_cartesian_duplicates():
    assert len(security.CASES) == 24
    assert len({c.name for c in security.CASES}) == 24
    assert {c.operation for c in security.CASES} == set(MigrationOperation)
    assert sum(c.operation is MigrationOperation.CURRENT for c in security.CASES) == 21
    assert {
        c.name for c in security.CASES if c.code != "PRIVILEGE_POLICY_REJECTED"
    } == {
        "marker_nonce",
        "marker_empty",
        "marker_absent",
        "marker_table_owner",
        "marker_schema_owner",
    }
    assert {flag for case in security.CASES for flag in case.flags} == {
        "foreign_table_write",
        "foreign_column_write",
        "foreign_sequence_write",
        "foreign_relation_owner",
        "memberships",
    }
    for case in security.CASES:
        assert bool(case.prepare) == bool(case.restore)
        assert case.effect.startswith("SELECT ")


@pytest.mark.parametrize(
    "failure", [None, "prepare", "effect", "reject", "state", "restore", "baseline"]
)
def test_case_effect_then_rejection_and_unconditional_restore(monkeypatch, failure):
    events = []
    calls = 0

    def snapshot(*args):
        nonlocal calls
        calls += 1
        events.append("snapshot")
        return (
            ("base" if calls in (1, 4) else "perturbed")
            if not (
                failure == "state"
                and calls == 3
                or failure == "baseline"
                and calls == 4
            )
            else "changed"
        )

    def change(admin, statements, *args):
        stage = "prepare" if statements == security.CASES[0].prepare else "restore"
        events.append(stage)
        if failure == stage:
            raise RuntimeError("synthetic-private")

    def effect(*args):
        events.append("effect")
        if failure == "effect":
            raise RuntimeError("synthetic-private")

    def negative(*args):
        events.append("reject")
        if failure == "reject":
            raise RuntimeError("synthetic-private")

    monkeypatch.setattr(security, "_snapshot", snapshot)
    monkeypatch.setattr(security, "_change", change)
    monkeypatch.setattr(security, "_effect", effect)
    monkeypatch.setattr(security, "_negative", negative)
    monkeypatch.setattr(security, "_positive", lambda *args: events.append("positive"))
    # Failure before post-probe snapshot changes the ordinal of baseline capture.
    if failure in ("prepare", "effect", "reject"):
        values = (
            ["base", "perturbed", "base"] if failure != "prepare" else ["base", "base"]
        )
        monkeypatch.setattr(security, "_snapshot", lambda *args: values.pop(0))
    if failure:
        with pytest.raises(security.SecurityCheckError) as error:
            security._case(None, None, None, target(), security.CASES[0], {})
        expected = {
            "prepare": "PREPARE",
            "effect": "EFFECT",
            "reject": "REJECTION",
            "state": "STATE",
            "restore": "RESTORE",
            "baseline": "RESTORE",
        }
        assert error.value.diagnostic() == {
            "code": "R01_SECURITY_FAILURE",
            "case": "table_insert",
            "stage": expected[failure],
        }
        assert "synthetic-private" not in str(error.value)
    else:
        security._case(None, None, None, target(), security.CASES[0], {})
        assert events.index("prepare") < events.index("effect") < events.index("reject")
    assert ("restore" in events) is (failure != "prepare")
    if failure not in ("restore", "baseline"):
        assert events[-1] == "positive"


@pytest.mark.parametrize(
    "mode",
    [
        "correct",
        "wrong_code",
        "wrong_flag",
        "generic",
        "no_rejection",
        "open_transaction",
        "dispatch",
    ],
)
def test_rejection_requires_specific_code_idle_connection_and_no_dispatch(
    monkeypatch, mode
):
    listeners = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def in_transaction(self):
            return mode == "open_transaction"

    class Engine:
        def connect(self):
            return Connection()

    def migrate(*args):
        if mode == "no_rejection":
            return
        if mode == "dispatch":
            listeners[0](
                None,
                None,
                "SET LOCAL search_path TO pg_catalog, identity",
                None,
                None,
                None,
            )
        if mode == "generic":
            raise RuntimeError("synthetic-private")
        raise OnlineMigrationError(
            "Migration fixture marker rejected"
            if mode == "wrong_code"
            else "Migration role privileges rejected",
            failed_checks=[] if mode == "wrong_flag" else ["foreign_table_write"],
        )

    monkeypatch.setattr(security.event, "listen", lambda c, n, f: listeners.append(f))
    monkeypatch.setattr(security.event, "remove", lambda c, n, f: listeners.remove(f))
    monkeypatch.setattr(security, "run_migration", migrate)
    if mode == "correct":
        security._negative(Engine(), None, target(), security.CASES[0], {})
    else:
        with pytest.raises(RuntimeError):
            security._negative(Engine(), None, target(), security.CASES[0], {})
    assert listeners == []


def test_changes_are_committed_as_an_atomic_administrative_unit():
    events = []

    class Admin:
        autocommit = False
        info = SimpleNamespace(transaction_status=security.TransactionStatus.IDLE)

        @contextmanager
        def transaction(self):
            events.append("begin")
            yield
            events.append("commit")

        def execute(self, statement, bindings):
            events.append((statement.as_string(), bindings))

    security._change(
        Admin(), security.CASES[0].prepare, {"migrator": "synthetic-role"}, target()
    )
    assert events == [
        "begin",
        ('GRANT INSERT ON events.probe TO "synthetic-role"', ()),
        "commit",
    ]


@pytest.mark.parametrize("observed", [False, True])
def test_positive_dispatch_calibrates_the_same_observer_as_negatives(
    monkeypatch, observed
):
    listeners = []

    class Engine:
        @contextmanager
        def connect(self):
            yield SimpleNamespace(in_transaction=lambda: False)

    def migrate(*args):
        if observed:
            listeners[0](
                None,
                None,
                "SET LOCAL search_path TO pg_catalog, identity",
                None,
                None,
                None,
            )

    monkeypatch.setattr(security.event, "listen", lambda c, n, f: listeners.append(f))
    monkeypatch.setattr(security.event, "remove", lambda c, n, f: listeners.remove(f))
    monkeypatch.setattr(security, "run_migration", migrate)
    if observed:
        security._positive_dispatch(
            Engine(), None, target(), MigrationOperation.CURRENT
        )
    else:
        with pytest.raises(RuntimeError):
            security._positive_dispatch(
                Engine(), None, target(), MigrationOperation.CURRENT
            )
    assert listeners == []


@pytest.mark.parametrize("value", [True, False, None, 1])
@pytest.mark.parametrize("flag", [True, False, None, "missing"])
def test_effect_requires_true_boolean_and_actual_forbidden_signal(value, flag):
    class Engine:
        @contextmanager
        def connect(self):
            yield Connection()

    class Connection:
        @contextmanager
        def begin(self):
            yield

        def execute(self, statement, bindings=None):
            flags = {} if flag == "missing" else {"foreign_table_write": flag}
            return SimpleNamespace(
                scalar_one=lambda: value,
                mappings=lambda: SimpleNamespace(one=lambda: flags),
            )

    def execute():
        security._effect(
            Engine(), target(), security.CASES[0], {"group": "group", "decoy": "decoy"}
        )

    if value is True and flag is True:
        execute()
    else:
        with pytest.raises(RuntimeError):
            execute()


def test_diagnostics_filter_forged_case_and_stage():
    error = security.SecurityCheckError("synthetic-private", "synthetic-private")
    assert error.diagnostic() == {
        "code": "R01_SECURITY_FAILURE",
        "case": "baseline",
        "stage": "BASELINE",
    }


@pytest.mark.parametrize("failure", [None, "case", "scaffold_cleanup", "positive"])
def test_setup_matrix_stops_after_failure_never_emits_false_summary(
    monkeypatch, capsys, failure
):
    events = []
    subject = target()

    class Admin:
        autocommit = False
        info = SimpleNamespace(transaction_status=security.TransactionStatus.IDLE)

        @contextmanager
        def transaction(self):
            yield

        def execute(self, statement):
            if statement.startswith("SELECT NOT EXISTS"):
                return SimpleNamespace(fetchone=lambda: (True,))
            row = (
                (
                    170012,
                    subject.database,
                    "identity_admin_" + subject.run_id,
                    "identity_admin_" + subject.run_id,
                )
                if "server_version_num" in statement
                else ("none", "0", "0", "panic", "terse", "-1", "-1", "0")
            )
            return SimpleNamespace(fetchone=lambda: row)

    class Engine:
        @contextmanager
        def connect(self):
            yield SimpleNamespace(in_transaction=lambda: False)

    def change(admin, statements, *args):
        stage = "drop" if statements[0].startswith("DROP") else "scaffold"
        events.append(stage)
        if failure == "scaffold_cleanup" and stage == "drop":
            raise RuntimeError("synthetic-private")

    def case(admin, engine, settings, target, case, names):
        events.append(case.name)
        if failure == "case":
            raise security.SecurityCheckError(case.name, "RESTORE")

    def positive(*args):
        events.append("positive")
        if failure == "positive":
            raise RuntimeError("synthetic-private")

    monkeypatch.setattr(security, "CASES", security.CASES[:2])
    monkeypatch.setattr(security, "_change", change)
    monkeypatch.setattr(security, "_snapshot", lambda *args: "baseline")
    monkeypatch.setattr(security, "_case", case)
    monkeypatch.setattr(security, "_positive", positive)
    monkeypatch.setattr(
        security, "_positive_dispatch", lambda *args: events.append(args[-1])
    )
    monkeypatch.setattr(
        security, "run_migration", lambda *args: events.append(args[-1])
    )
    if failure:
        with pytest.raises(security.SecurityCheckError):
            security.run_security_checks(Admin(), Engine(), None, subject)
    else:
        security.run_security_checks(Admin(), Engine(), None, subject)
    output = capsys.readouterr().out
    assert "synthetic-private" not in output
    assert ("R01_SECURITY_PASSED" in output) is (failure is None)
    if failure == "case":
        assert "table_update" not in events
    if failure == "positive":
        assert "table_insert" not in events
    assert "drop" in events


class SnapshotAdmin:
    """Recording transport double; executes _snapshot's real SQL construction.

    It does not parse or execute PostgreSQL. ACL row normalization models the
    documented strict SRF/NULL contract; real catalog semantics still need PG17.
    """

    def __init__(self, acl=None, fail=None):
        self.acl = acl
        self.fail = fail
        self.calls = []
        self.events = []

    @contextmanager
    def transaction(self):
        self.events.append("begin")
        try:
            yield
        except Exception:
            self.events.append("rollback")
            raise
        else:
            self.events.append("commit")

    def execute(self, statement, bindings=()):
        query = statement if isinstance(statement, str) else statement.as_string()
        query = " ".join(query.split())
        self.calls.append((query, bindings))
        if "FROM pg_attribute a" in query:
            stage = "SNAPSHOT_COLUMNS"
            # Guard the exact regression that a constant snapshot double missed.
            assert "aclexplode(a.attacl)" in query
            assert "COALESCE(a.attacl" not in query
            rows = [("identity", "users", 1, "email", 25, True, 100, self.acl or [])]
        elif "FROM pg_constraint k" in query:
            stage, rows = "SNAPSHOT_CONSTRAINTS", [("identity", "users", "pk", "p")]
        elif "FROM pg_auth_members m" in query:
            stage, rows = "SNAPSHOT_MEMBERSHIPS", []
        elif "FROM pg_class c JOIN pg_namespace n" in query:
            stage, rows = "SNAPSHOT_RELATIONS", [("identity", "users", "r", 1, 2, [])]
            assert "acldefault(" in query
        elif "FROM pg_namespace" in query:
            stage, rows = "SNAPSHOT_SCHEMAS", [("identity", 1, None)]
        else:
            stage, rows = "SNAPSHOT_DATA", [("synthetic-private-row",)]
        if stage == self.fail:
            raise RuntimeError("synthetic-private-SQL-DSN-password")
        exists = not (bindings and bindings[0] == "identity_fixture.r01_marker_held")
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: (exists,))


def test_snapshot_queries_handle_null_and_explicit_acls_without_exposing_rows(
    capsys,
):
    names = {"migrator": target().username}
    no_acl, empty_acl = SnapshotAdmin(), SnapshotAdmin(acl=[])
    explicit_acl = SnapshotAdmin(acl=["(1,2,UPDATE,false)"])
    baseline = security._snapshot(no_acl, names)
    assert baseline == security._snapshot(empty_acl, names)
    assert baseline != security._snapshot(explicit_acl, names)
    assert isinstance(baseline, bytes) and len(baseline) == 32
    assert no_acl.events == ["begin", "commit"]
    assert len(no_acl.calls) == 22
    queries = [q for q, _ in no_acl.calls]
    assert all(q.startswith("SELECT ") for q in queries)
    assert sum("row_to_json(t)" in q for q in queries) == 8
    assert any('FROM "identity_fixture"."marker" t' in q for q in queries)
    assert any(b == (names["migrator"],) for _, b in no_acl.calls)
    assert any(b == ("identity_fixture.r01_marker_held",) for _, b in no_acl.calls)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "stage",
    [
        "SNAPSHOT_RELATIONS",
        "SNAPSHOT_SCHEMAS",
        "SNAPSHOT_COLUMNS",
        "SNAPSHOT_CONSTRAINTS",
        "SNAPSHOT_MEMBERSHIPS",
        "SNAPSHOT_DATA",
        "SNAPSHOT_HASH",
    ],
)
def test_snapshot_failure_reports_exact_stage_and_discards_raw_exception(
    stage, monkeypatch
):
    admin = SnapshotAdmin(fail=stage)
    if stage == "SNAPSHOT_HASH":

        def broken_hash(value):
            raise ValueError("synthetic-private-fingerprint")

        monkeypatch.setattr(security.hashlib, "sha256", broken_hash)
    with pytest.raises(security.SecurityCheckError) as error:
        security._snapshot(admin, {"migrator": target().username}, "table_insert")
    assert error.value.diagnostic() == {
        "code": "R01_SECURITY_FAILURE",
        "case": "table_insert",
        "stage": stage,
    }
    assert error.value.__context__ is None and error.value.__cause__ is None
    assert "synthetic-private" not in str(error.value.diagnostic())
    assert admin.events[-1] == ("commit" if stage == "SNAPSHOT_HASH" else "rollback")


def test_case_initial_snapshot_keeps_case_and_stops_before_perturbation(monkeypatch):
    def forbidden(*args):
        pytest.fail("Failed initial snapshot must not start a perturbation")

    monkeypatch.setattr(security, "_change", forbidden)
    with pytest.raises(security.SecurityCheckError) as error:
        security._case(
            SnapshotAdmin(fail="SNAPSHOT_COLUMNS"),
            None,
            None,
            target(),
            security.CASES[0],
            {"migrator": target().username},
        )
    assert error.value.case == "table_insert"
    assert error.value.stage == "SNAPSHOT_COLUMNS"
    assert error.value.__context__ is None


@pytest.mark.parametrize("stage", sorted(security.STAGES))
def test_all_allowed_stages_survive_closed_diagnostic_projection(stage):
    assert security.SecurityCheckError("table_insert", stage).diagnostic() == {
        "code": "R01_SECURITY_FAILURE",
        "case": "table_insert",
        "stage": stage,
    }


@pytest.mark.parametrize("operation", list(MigrationOperation))
@pytest.mark.parametrize("failure", ["command", "postcondition"])
def test_positive_dispatch_names_the_operation_even_when_postconditions_fail(
    monkeypatch, operation, failure
):
    class Engine:
        @contextmanager
        def connect(self):
            yield SimpleNamespace(in_transaction=lambda: False)

    @contextmanager
    def observer(connection):
        yield []

    def migrate(*args):
        if failure == "command":
            raise RuntimeError("synthetic-private-positive")

    monkeypatch.setattr(security, "_dispatch_observer", observer)
    monkeypatch.setattr(security, "run_migration", migrate)
    with pytest.raises(security.SecurityCheckError) as error:
        security._positive_dispatch(Engine(), None, target(), operation)
    assert error.value.stage == "POSITIVE_" + operation.name
    assert error.value.__context__ is None
    assert "synthetic-private" not in str(error.value.diagnostic())


@pytest.mark.parametrize("mode", ["required", "forbidden", "query"])
def test_baseline_flags_failures_are_classified_without_changing_checks(mode):
    class Connection:
        def begin(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, statement):
            if mode == "query":
                raise RuntimeError("synthetic-private-catalog")
            flags = {
                **dict.fromkeys(security._REQUIRED_PRIVILEGES, True),
                **dict.fromkeys(security._FORBIDDEN_PRIVILEGES, False),
            }
            flags["canlogin" if mode == "required" else "memberships"] = (
                mode != "required"
            )
            return SimpleNamespace(mappings=lambda: SimpleNamespace(one=lambda: flags))

    with pytest.raises(security.SecurityCheckError) as error:
        security._positive(SimpleNamespace(connect=Connection), None, target(), ())
    assert error.value.stage == "BASELINE_FLAGS"
    assert error.value.__context__ is None


@pytest.mark.parametrize(
    "failed_index,stage",
    list(
        enumerate(
            [
                "SCAFFOLD_ROLE",
                "SCAFFOLD_SEQUENCE",
                "SCAFFOLD_OWNER",
                "SCAFFOLD_ACL",
            ]
        )
    ),
)
def test_scaffold_errors_preserve_stage_and_rollback_atomic_unit(failed_index, stage):
    events = []

    class Admin:
        @contextmanager
        def transaction(self):
            try:
                yield
            except Exception:
                events.append("rollback")
                raise

        def execute(self, statement, bindings):
            query = statement.as_string()
            if len(events) == failed_index:
                raise RuntimeError("synthetic-private-scaffold")
            events.append(query)

    stages = ("SCAFFOLD_ROLE", "SCAFFOLD_SEQUENCE", "SCAFFOLD_OWNER", "SCAFFOLD_ACL")
    statements = (
        "CREATE ROLE {group}",
        "CREATE SEQUENCE events.r01_sequence",
        "ALTER SEQUENCE events.r01_sequence OWNER TO {decoy}",
        "REVOKE ALL ON SEQUENCE events.r01_sequence FROM PUBLIC",
    )
    with pytest.raises(security.SecurityCheckError) as error:
        security._change(
            Admin(),
            statements,
            {"group": "synthetic_group", "decoy": "synthetic_owner"},
            target(),
            stages,
        )
    assert error.value.stage == stage
    assert error.value.__context__ is None
    assert events[-1] == "rollback"


@pytest.mark.parametrize("restore_fails", [False, True])
def test_precise_snapshot_error_survives_case_but_restore_still_has_priority(
    monkeypatch, restore_fails
):
    snapshots = 0

    def snapshot(*args):
        nonlocal snapshots
        snapshots += 1
        if snapshots == 2:
            raise security.SecurityCheckError("table_insert", "SNAPSHOT_COLUMNS")
        return b"baseline"

    def change(admin, statements, *args):
        if restore_fails and statements == security.CASES[0].restore:
            raise RuntimeError("synthetic-private-restore")

    monkeypatch.setattr(security, "_snapshot", snapshot)
    monkeypatch.setattr(security, "_change", change)
    monkeypatch.setattr(security, "_positive", lambda *args: None)
    with pytest.raises(security.SecurityCheckError) as error:
        security._case(None, None, None, target(), security.CASES[0], {})
    assert error.value.case == "table_insert"
    assert error.value.stage == ("RESTORE" if restore_fails else "SNAPSHOT_COLUMNS")


def test_powershell_stage_filter_matches_the_closed_python_diagnostic_contract():
    document = (
        Path(__file__).resolve().parents[2] / "docs/b6-coordinator-review.md"
    ).read_text()
    stages = re.search(r"\$R01Stages = @\(([^\n]+)\)", document).group(1)
    assert set(re.findall(r"'([^']+)'", stages)) == security.STAGES
    assert "$Record.stage -in $R01Stages" in document
