"""Closed CLI; no operation can bypass the unavailable trusted inspectors."""

import contextlib
import json
import os
import sys
from importlib.metadata import version

from integration.connections import IntegrationError, accredit_run
from integration.contracts import ErrorCode, RunEvidence, RuntimeVersions
from integration.evidence import serialize_evidence
from integration.runtime_contracts import check_output, read_request
from integration.selection import select_nodes


def versions():
    result = RuntimeVersions(
        python=".".join(map(str, sys.version_info[:3])),
        alembic=version("alembic"),
        sqlalchemy=version("sqlalchemy"),
        psycopg=version("psycopg"),
    )
    if (
        result.alembic,
        result.sqlalchemy,
        result.psycopg,
        version("psycopg-binary"),
    ) != ("1.20.1", "2.1.9", "3.3.9", "3.3.9"):
        raise ValueError()
    return result


def _run(request, nodes):
    import pytest

    from integration.runtime import Runtime, _runtime

    # Preflight before invoking pytest. This remains blocked in production.
    versions()
    accredit_run(request.manifest)
    if os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") != "1" or any(
        k in os.environ for k in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")
    ):
        raise IntegrationError(ErrorCode.UNSAFE_ENVIRONMENT)
    runtime = Runtime(request, nodes)
    token = _runtime.set(runtime)
    try:
        with (
            open(os.devnull, "w") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
        ):
            status = pytest.main(
                [
                    "-x",
                    "-q",
                    "--tb=no",
                    "-p",
                    "no:cacheprovider",
                    "-o",
                    "addopts=",
                    *(n.path for n in nodes),
                ],
                plugins=[runtime],
            )
        cases = runtime.finish()
        m, r = request.manifest, request.manifest.resources
        evidence = RunEvidence(
            schema_version="identity-b3b-evidence-v1",
            run_id=m.run_id,
            correlation_id=m.correlation_id,
            source_sha256=m.source_sha256,
            postgres_id=r.postgres_id,
            runner_id=r.runner_id,
            network_id=r.network_id,
            versions=versions(),
            cases=cases,
        )
        return serialize_evidence(
            evidence, runtime.secrets
        ), 0 if status == 0 and not runtime.stopped and len(cases) == len(
            runtime.operations
        ) else 4
    finally:
        _runtime.reset(token)
        runtime.secrets = None


def main(argv=None, source=None, output=None):
    argv = sys.argv[1:] if argv is None else argv
    source = sys.stdin.buffer if source is None else source
    output = sys.stdout.buffer if output is None else output
    code = None
    request = None
    try:
        if len(argv) != 1 or argv[0] not in ("describe", "plan", "bootstrap", "run"):
            raise ValueError()
        command = argv[0]
        if command == "describe":
            payload = versions().model_dump_json().encode()
        else:
            request = read_request(source, command=command)
            nodes = select_nodes(request.manifest, request.scenario)
            if command == "plan":
                payload = json.dumps(
                    {"nodes": [n.path for n in nodes]}, separators=(",", ":")
                ).encode()
            elif command == "bootstrap":
                from integration.bootstrap import bootstrap

                bootstrap(request)
                payload = b'{"status":"prepared"}'
            else:
                payload, status = _run(request, nodes)
                output.write(payload + b"\n")
                return status
        if request is not None:
            check_output(payload, request)
        output.write(payload + b"\n")
        return 0
    except IntegrationError as error:
        code = error.code
    except (Exception, KeyboardInterrupt):
        code = ErrorCode.INVALID_CONTRACT
    payload = json.dumps({"code": code.value}, separators=(",", ":")).encode()
    if request is not None:
        try:
            check_output(payload, request)
        except Exception:
            payload = b'{"code":"invalid_contract"}'
    try:
        output.write(payload + b"\n")
    except Exception:
        return 5
    return 3 if code is ErrorCode.PROVENANCE_UNAVAILABLE else 2


if __name__ == "__main__":
    sys.exit(main())
