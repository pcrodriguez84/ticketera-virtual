"""Opt-in pytest plugin: safe setup/call/teardown metadata, unchanged outcomes.

Load explicitly with -p integration.safe_diagnostics --tb=no --show-capture=no
--disable-warnings -q. Never use --showlocals, -s or a raw traceback for this run.
"""

import json

import pytest

from app.infrastructure.diagnostics import failure_record
from integration.diagnostic_support import IntegrationFailure, project_failure

RECORDS = pytest.StashKey[list]()
CASES = frozenset(
    {
        "test_repository_round_trip_roles_and_email",
        "test_role_failure_rolls_back_user_on_fresh_connection",
        "test_registration_hash_and_uniqueness",
        "test_concurrent_normalized_email_has_one_winner",
        "test_registration_http_contract_with_postgres",
        "test_postgresql_credentials_login_and_current_profile",
        "test_application_sql_permissions_and_decoy_isolation",
        "test_catalog_permissions_and_real_constraints",
        "test_http_end_to_end",
        "test_http_concurrent_normalized_email",
        "test_bootstrap_real_first_repeat_reject_missing_and_invalid",
        "test_bootstrap_concurrent_real",
        "test_bootstrap_rejects_application_account",
        "test_role_http_identity_jwt_and_precedence",
        "test_real_both_invariants_prioritize_last_admin",
        "test_http_concurrency_real",
        "test_real_role_write_failure_rolls_back",
    }
)
SCENARIOS = frozenset({"duplicate", "last-role", "cross", "self"})


def _cleanup_failures(stderr):
    """Keep only our bounded R-04 metadata before discarding raw captures."""
    records = []
    for line in stderr.splitlines():
        if len(line) > 4096:
            continue
        try:
            value = json.loads(line)
        except (ValueError, TypeError, RecursionError):
            continue
        if (
            type(value) is dict
            and value.get("code") == "R04_CLEANUP_FAILURE"
            and value.get("stage")
            in ("DISPOSE", "DECOY_VERIFY", "RESTORE", "STATE_VERIFY")
            and type(value.get("primary_failed")) is bool
        ):
            records.append(
                {
                    "stage": value["stage"],
                    "primary_failed": value["primary_failed"],
                }
            )
            if len(records) == 4:
                break
    return records


def pytest_configure(config):
    config.stash[RECORDS] = []


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not report.failed:
        return
    name = getattr(item, "originalname", None)
    name = name if type(name) is str and name in CASES else "OTHER_TEST"
    scenario = getattr(getattr(item, "callspec", None), "params", {}).get("scenario")
    scenario = scenario if type(scenario) is str and scenario in SCENARIOS else None
    error = call.excinfo.value if call.excinfo else RuntimeError()
    try:
        child = (
            project_failure(error.record) if type(error) is IntegrationFailure else None
        )
        failure = child if child is not None else failure_record(error)
    except Exception:
        # A diagnostic formatter must not turn a test failure into an internal
        # pytest traceback, which could expose captured exception contents.
        failure = {
            "code": "B7_SAFE_DIAGNOSTIC",
            "stage": "UNKNOWN_STAGE",
            "errors": [],
            "failed_checks": {},
        }
    entry = {
        "code": "B7_PYTEST_FAILURE",
        "case": name,
        "scenario": scenario,
        "when": report.when
        if report.when in ("setup", "call", "teardown")
        else "unknown",
        "failure": failure,
    }
    cleanup = _cleanup_failures(report.capstderr)
    if cleanup:
        entry["cleanup_failures"] = cleanup
    item.config.stash[RECORDS].append(entry)
    # Raw pytest assertion representations and captured sections can contain
    # credentials/tokens. Keep FAILED/ERROR and exit status, replace rendering.
    report.longrepr = json.dumps(entry)
    report.sections = []
    report.nodeid = "integration/b7::" + name + (f"[{scenario}]" if scenario else "")
    report.location = ("integration/b7", 0, name)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    for record in config.stash.get(RECORDS, []):
        terminalreporter.write_line("B7_DIAGNOSTIC " + json.dumps(record))
