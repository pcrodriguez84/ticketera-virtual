"""Bounded diagnostic projection. Never format exceptions, SQL, params or locals."""

import json
import sys
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.application.errors import B7StorageError
from app.infrastructure.db.admin_policy import BOOTSTRAP_CHECK_NAMES

DIAGNOSTIC_CODE = "B7_SAFE_DIAGNOSTIC"
STAGES = frozenset(
    (
        "ARGUMENTS CONFIGURATION DATABASE_FACTORY BOOTSTRAP_EXECUTION "
        "DATABASE_CLOSE ADMIN_EXECUTION ADMIN_CONNECTION ADMIN_ISOLATION "
        "ADMIN_LOCK BOOTSTRAP_ACCOUNT BOOTSTRAP_PRIVILEGES_QUERY "
        "BOOTSTRAP_PRIVILEGES_REJECTED BOOTSTRAP_ACCESS_QUERY "
        "BOOTSTRAP_ACCESS_REJECTED UNKNOWN_STAGE"
    ).split()
)
ERROR_TYPES = frozenset(
    (
        "B7StorageError PersistenceError AdministrationError AssertionError "
        "OperationalError ProgrammingError IntegrityError SQLAlchemyError "
        "InvalidRequestError NoResultFound ValueError TypeError KeyError "
        "AttributeError FileNotFoundError PermissionError TimeoutExpired "
        "JSONDecodeError ValidationError OSError RuntimeError TimeoutError "
        "InsufficientPrivilege UndefinedTable UndefinedFunction WrongObjectType "
        "UniqueViolation ForeignKeyViolation CheckViolation NotNullViolation "
        "InvalidSchemaName InvalidCatalogName InvalidPassword QueryCanceled "
        "DeadlockDetected SerializationFailure OTHER_EXCEPTION"
    ).split()
)
SQLSTATES = frozenset(
    (
        "23505 23503 23514 23502 42501 42P01 42703 42883 42809 40001 40P01 "
        "08000 08001 08003 08006 08004 28P01 28000 25001 25000 3F000 3D000 "
        "42601 57014 57P01 53300 53100 53200 55000 XX000 25P02 22023 "
        "22001 22P02 25006 0A000 57P03 53400 42P07 42704 42602 42710 42701 "
        "42804 08007"
    ).split()
)
CHECK_STATES = frozenset("true false null missing unexpected mismatch invalid".split())
CONFIG_FIELDS = frozenset({"database_url", "operator_id"})
CHECK_NAMES = BOOTSTRAP_CHECK_NAMES | CONFIG_FIELDS
SOURCE_FILES = frozenset(
    (
        "app/cli/bootstrap_admin.py app/application/administration.py "
        "app/infrastructure/db/admin_policy.py app/infrastructure/db/database.py "
        "app/infrastructure/db/unit_of_work.py app/infrastructure/db/repository.py "
        "app/api/routes/administration.py integration/administration_cases.py "
        "integration/persistence_cases.py integration/compose_runtime.py "
        "integration/functional_cases.py integration/authentication_cases.py"
    ).split()
)
FUNCTIONS = frozenset(
    (
        "main execute prepare_administration prepare_bootstrap "
        "verify_bootstrap_account unit_of_work _prepare close __enter__ __exit__ "
        "commit assign_role revoke_role _change_role get_by_id _get get_credentials "
        "count_admins cli require_cli register login clean_admins administrator "
        "run OTHER_FUNCTION"
    ).split()
)
ROOT = Path(__file__).resolve().parents[2]


def _locations(error):
    locations = []
    tb = error.__traceback__
    while tb is not None:
        try:
            relative = Path(tb.tb_frame.f_code.co_filename).resolve().relative_to(ROOT)
            name = relative.as_posix()
        except ValueError:
            name = ""
        if name in SOURCE_FILES:
            function = tb.tb_frame.f_code.co_name
            locations.append(
                {
                    "file": name,
                    "function": function if function in FUNCTIONS else "OTHER_FUNCTION",
                    "line": tb.tb_lineno,
                }
            )
        tb = tb.tb_next
    return locations[-4:]


def project_record(record):
    """Treat even a child's JSON as untrusted; select fixed keys and vocabularies."""
    if type(record) is not dict or record.get("code") != DIAGNOSTIC_CODE:
        return None
    stage = record.get("stage")
    stage = stage if type(stage) is str and stage in STAGES else "UNKNOWN_STAGE"
    errors = []
    incoming = record.get("errors", [])
    for error in incoming[:6] if type(incoming) is list else []:
        if type(error) is not dict:
            continue
        kind = error.get("type")
        state = error.get("sqlstate")
        frames = error.get("locations", [])
        locations = []
        for frame in frames[:4] if type(frames) is list else []:
            if type(frame) is not dict:
                continue
            file, function, line = (
                frame.get("file"),
                frame.get("function"),
                frame.get("line"),
            )
            if (
                type(file) is str
                and file in SOURCE_FILES
                and type(function) is str
                and function in FUNCTIONS
                and type(line) is int
                and 0 < line < 100000
            ):
                locations.append({"file": file, "function": function, "line": line})
        errors.append(
            {
                "type": kind
                if type(kind) is str and kind in ERROR_TYPES
                else "OTHER_EXCEPTION",
                "sqlstate": state
                if type(state) is str and state in SQLSTATES
                else None,
                "locations": locations,
            }
        )
    checks = record.get("failed_checks", {})
    failed = (
        {
            key: value
            for key, value in checks.items()
            if type(key) is str
            and key in CHECK_NAMES
            and type(value) is str
            and value in CHECK_STATES
        }
        if type(checks) is dict
        else {}
    )
    return {
        "code": DIAGNOSTIC_CODE,
        "stage": stage,
        "errors": errors,
        "failed_checks": failed,
    }


def failure_record(error, stage="UNKNOWN_STAGE"):
    pending, seen, errors, checks = [error], set(), [], {}
    while pending and len(errors) < 6:
        current = pending.pop(0)
        if not isinstance(current, BaseException) or id(current) in seen:
            continue
        seen.add(id(current))
        if type(current) is B7StorageError:
            stage = current.stage
            checks.update(current.failed_checks)
        if isinstance(current, ValidationError):
            for detail in current.errors(
                include_url=False, include_context=False, include_input=False
            ):
                loc = detail.get("loc", ())
                if loc and type(loc[0]) is str and loc[0] in CONFIG_FIELDS:
                    checks[loc[0]] = (
                        "missing" if detail.get("type") == "missing" else "invalid"
                    )
        original = (
            getattr(current, "orig", None)
            if isinstance(current, SQLAlchemyError)
            else None
        )
        state = getattr(original if original is not None else current, "sqlstate", None)
        errors.append(
            {
                "type": type(current).__name__,
                "sqlstate": state,
                "locations": _locations(current),
            }
        )
        # Inspect suppressed chains too, but never serialize their messages/args.
        pending.extend([current.__cause__, current.__context__, original])
    return project_record(
        {
            "code": DIAGNOSTIC_CODE,
            "stage": stage,
            "errors": errors,
            "failed_checks": checks,
        }
    )


def emit_failure(error, stage):
    try:
        sys.stderr.write(json.dumps(failure_record(error, stage)) + "\n")
        sys.stderr.flush()
    except Exception:
        pass
