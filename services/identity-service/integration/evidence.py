"""Bounded, deterministic JSON only; no file I/O, exception strings or raw logs."""

import json
from urllib.parse import quote, quote_plus

from integration.contracts import (
    CaseStatus,
    CheckName,
    ContractError,
    MigratorSecrets,
    RunEvidence,
    revalidate_model,
    validate_json,
)

MAX_EVIDENCE_BYTES = 16384


def _without_secrets(payload: bytes, secrets: MigratorSecrets):
    if type(secrets) is not MigratorSecrets:
        raise ContractError()
    secrets = revalidate_model(MigratorSecrets, secrets)
    for secret in (secrets.password, secrets.fixture_nonce):
        raw = secret.get_secret_value()
        for variant in (
            raw,
            quote(raw, safe=""),
            quote_plus(raw),
            json.dumps(raw)[1:-1],
        ):
            if variant.encode("utf-8") in payload:
                raise ContractError()


def serialize_evidence(evidence: RunEvidence, secrets: MigratorSecrets) -> bytes:
    try:
        evidence = revalidate_model(RunEvidence, evidence)
        if any(
            case.status is CaseStatus.PASSED and set(case.checks) != set(CheckName)
            for case in evidence.cases
        ):
            raise ContractError()
        if evidence.run_id != secrets.run_id:
            raise ContractError()
        raw = evidence.model_dump_json(warnings="error").encode("utf-8")
        validated = validate_json(RunEvidence, raw, MAX_EVIDENCE_BYTES)
        payload = json.dumps(
            validated.model_dump(mode="json"),
            sort_keys=True,
            ensure_ascii=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        if len(payload) > MAX_EVIDENCE_BYTES:
            raise ContractError()
        _without_secrets(payload, secrets)
        return payload
    except Exception:
        pass
    raise ContractError()


def parse_evidence(payload: bytes, secrets: MigratorSecrets) -> RunEvidence:
    try:
        evidence = validate_json(RunEvidence, payload, MAX_EVIDENCE_BYTES)
        if evidence.run_id != secrets.run_id:
            raise ContractError()
        _without_secrets(payload, secrets)
        serialize_evidence(evidence, secrets)
        return evidence
    except Exception:
        pass
    raise ContractError()
