"""Bounded runtime wire contracts; validation never accredits provenance."""

from typing import Literal

from pydantic import Field, SecretStr, model_validator

from integration.contracts import (
    ClosedModel,
    ContractError,
    DockerId,
    MigratorSecrets,
    RunManifest,
    validate_json,
)
from integration.fixture import FixtureScenario

MAX_INPUT_BYTES = 12288


class PlanRequest(ClosedModel):
    """Public selection only; no credentials or authorization capabilities."""

    schema_version: Literal["identity-b3b-runtime-v1"]
    manifest: RunManifest
    scenario: FixtureScenario


def _migrator_secrets(request):
    return MigratorSecrets(
        run_id=request.manifest.run_id,
        password=SecretStr(request.password),
        fixture_nonce=SecretStr(request.fixture_nonce),
    )


def _validate_migrator_secrets(request):
    _migrator_secrets(request)
    public = request.model_dump_json(warnings="error")
    if any(value in public for value in (request.password, request.fixture_nonce)):
        raise ContractError()
    return request


class RunnerRequest(PlanRequest):
    """Migrator process: migrator password and marker nonce only."""

    password: str = Field(min_length=32, max_length=128, repr=False, exclude=True)
    fixture_nonce: str = Field(min_length=32, max_length=128, repr=False, exclude=True)

    @model_validator(mode="after")
    def private_secrets(self):
        return _validate_migrator_secrets(self)

    def secrets(self):
        return _migrator_secrets(self)


class SetupRequest(PlanRequest):
    """Setup: admin login, migrator password for role DDL, nonce for marker DML.

    Shares only public fields with RunnerRequest, never a secret-bearing base.
    """

    password: str = Field(min_length=32, max_length=128, repr=False, exclude=True)
    fixture_nonce: str = Field(min_length=32, max_length=128, repr=False, exclude=True)
    administrator_password: str = Field(
        min_length=32, max_length=128, repr=False, exclude=True
    )
    setup_id: DockerId
    cluster_system_identifier: str = Field(pattern=r"^[0-9]{1,20}$")
    cluster_database: Literal["postgres"]

    @model_validator(mode="after")
    def private_administrator(self):
        _validate_migrator_secrets(self)
        raw = self.administrator_password
        if (
            any(not 33 <= ord(c) <= 126 for c in raw)
            or raw in (self.password, self.fixture_nonce)
            or raw in self.model_dump_json(warnings="error")
            or self.setup_id
            in (
                self.manifest.resources.runner_id,
                self.manifest.resources.postgres_id,
                self.manifest.resources.network_id,
            )
        ):
            raise ContractError()
        return self

    def secrets(self):
        """Only the pair needed by BootstrapPlan, never the admin login."""
        return _migrator_secrets(self)


def read_request(stream, command="run"):
    # One bounded UTF-8 JSON document followed by EOF. No paths or environment input.
    models = {"plan": PlanRequest, "run": RunnerRequest, "bootstrap": SetupRequest}
    if type(command) is not str or command not in models:
        raise ContractError()
    payload = stream.read(MAX_INPUT_BYTES + 1)
    return validate_json(models[command], payload, MAX_INPUT_BYTES)


def check_output(payload, request):
    """Scan all secrets held by this process, including the setup login."""
    from integration.evidence import _without_secrets

    if type(request) in (RunnerRequest, SetupRequest):
        _without_secrets(payload, request.secrets())
        if type(request) is SetupRequest:
            _without_secrets(
                payload,
                MigratorSecrets(
                    run_id=request.manifest.run_id,
                    password=SecretStr(request.administrator_password),
                    fixture_nonce=SecretStr(request.fixture_nonce),
                ),
            )
