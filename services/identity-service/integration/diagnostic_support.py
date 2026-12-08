"""Allowlisted failure envelopes; never forward child output or HTTP bodies."""

import json
from typing import NamedTuple

from app.infrastructure.diagnostics import project_record

CLI_CODES = frozenset(
    (
        "APPLIED NO_CHANGE BOOTSTRAP_ALREADY_INITIALIZED USER_NOT_FOUND "
        "VALIDATION_ERROR INTERNAL_ERROR INVALID_OUTPUT"
    ).split()
)
PHASES = frozenset(
    (
        "bootstrap.invalid_target bootstrap.missing_target bootstrap.initial "
        "bootstrap.repeat bootstrap.second_target bootstrap.concurrent "
        "bootstrap.reject_application fixture.administrator cli.transport "
        "UNKNOWN_PHASE"
    ).split()
)
REASONS = frozenset(
    (
        "CLI_RESULT CLI_TIMEOUT CLI_OUTPUT CLI_SENSITIVE_OUTPUT "
        "WRONG_REJECTION_REASON UNKNOWN_FAILURE"
    ).split()
)


class CliResult(NamedTuple):
    status: int
    code: str
    audit: list
    diagnostics: list


def _result(value):
    if type(value) is dict:
        status, code = value.get("status"), value.get("code")
    elif type(value) in (list, tuple) and len(value) == 2:
        status, code = value
    else:
        return {"status": "OTHER_STATUS", "code": "INVALID_OUTPUT"}
    return {
        "status": status
        if type(status) is int and status in (0, 1)
        else "OTHER_STATUS",
        "code": code if type(code) is str and code in CLI_CODES else "INVALID_OUTPUT",
    }


def project_failure(record):
    if type(record) is not dict or record.get("code") != "B7_INTEGRATION_FAILURE":
        return None
    phase, reason = record.get("phase"), record.get("reason")
    children = record.get("diagnostics", [])
    diagnostics = []
    for child in children[:4] if type(children) is list else []:
        projected = project_record(child)
        if projected is not None:
            diagnostics.append(projected)
    return {
        "code": "B7_INTEGRATION_FAILURE",
        "phase": phase if type(phase) is str and phase in PHASES else "UNKNOWN_PHASE",
        "reason": reason
        if type(reason) is str and reason in REASONS
        else "UNKNOWN_FAILURE",
        "expected": _result(record.get("expected")),
        "actual": _result(record.get("actual")),
        "diagnostics": diagnostics,
    }


class IntegrationFailure(AssertionError):
    def __init__(
        self,
        reason,
        phase="cli.transport",
        expected=None,
        actual=None,
        diagnostics=None,
    ):
        self.record = project_failure(
            {
                "code": "B7_INTEGRATION_FAILURE",
                "reason": reason,
                "phase": phase,
                "expected": expected,
                "actual": actual,
                "diagnostics": diagnostics or [],
            }
        )
        super().__init__(json.dumps(self.record))


def require_cli(result, status, code, phase):
    if result[:2] != (status, code):
        raise IntegrationFailure(
            "CLI_RESULT", phase, (status, code), result[:2], result.diagnostics
        )
    return result


def require_application_rejection(result):
    require_cli(result, 1, "INTERNAL_ERROR", "bootstrap.reject_application")
    # INTERNAL_ERROR alone also matches an entirely broken CLI, bad URL or lock.
    if not any(
        record["stage"] == "BOOTSTRAP_ACCESS_REJECTED"
        and any(
            record["failed_checks"].get(key) == "true"
            for key in ("users_write", "users_column_write")
        )
        for record in result.diagnostics
    ):
        raise IntegrationFailure(
            "WRONG_REJECTION_REASON",
            "bootstrap.reject_application",
            (1, "INTERNAL_ERROR"),
            result[:2],
            result.diagnostics,
        )
