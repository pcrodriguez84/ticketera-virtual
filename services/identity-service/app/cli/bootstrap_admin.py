"""python -m app.cli.bootstrap_admin <user UUID>. Secrets only via environment."""

import json
import sys
from uuid import UUID, uuid4

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.application.administration import AuditContext, BootstrapAdmin, target_uuid
from app.application.errors import AdministrationError
from app.infrastructure.audit import JsonAudit
from app.infrastructure.db.database import Database
from app.infrastructure.diagnostics import emit_failure


class BootstrapSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="IDENTITY_SERVICE_BOOTSTRAP_",
        extra="ignore",
        hide_input_in_errors=True,
    )
    database_url: SecretStr
    operator_id: UUID


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    code, exit_code = "INTERNAL_ERROR", 1
    stage = "ARGUMENTS"
    try:
        # Never echo invalid arguments (including mistakenly supplied DSNs).
        if len(args) != 1:
            raise AdministrationError("VALIDATION_ERROR")
        target = target_uuid(args[0])
        stage = "CONFIGURATION"
        settings = BootstrapSettings()
        context = AuditContext(settings.operator_id, "OPERATOR", str(uuid4()))
        stage = "DATABASE_FACTORY"
        database = Database(settings.database_url)
        try:
            stage = "BOOTSTRAP_EXECUTION"
            result = BootstrapAdmin(database.unit_of_work, JsonAudit()).execute(
                target, context
            )
            code = result.result
            stage = "DATABASE_CLOSE"
        finally:
            database.close()
        exit_code = 0
    except AdministrationError as error:
        code = error.code
    except Exception as error:
        code = "INTERNAL_ERROR"
        emit_failure(error, stage)
    try:
        sys.stdout.write(json.dumps({"code": code}) + "\n")
        sys.stdout.flush()
    except Exception:
        return 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
