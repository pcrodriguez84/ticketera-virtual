"""Single-request pytest runtime, closed order and sanitized factory results."""

from contextvars import ContextVar

from integration.connections import IntegrationError, accredit_run, execute_verification
from integration.contracts import (
    CaseName,
    CaseStatus,
    ContractError,
    ErrorCode,
    VerificationResult,
    revalidate_model,
)
from integration.runtime_contracts import RunnerRequest

_runtime = ContextVar("identity_runner_runtime", default=None)


class Runtime:
    def __init__(self, request, nodes):
        request = revalidate_model(RunnerRequest, request)
        self.manifest = request.manifest
        self.secrets = request.secrets()
        self.nodes = nodes
        self.operations = tuple(op for n in nodes for op in n.operations)
        self.results = []
        self.stopped = False

    def verify(self, operation):
        if (
            self.stopped
            or len(self.results) >= len(self.operations)
            or operation is not self.operations[len(self.results)]
        ):
            self.stopped = True
            raise ContractError()
        try:
            result = execute_verification(
                accredit_run(self.manifest), self.secrets, operation
            )
        except IntegrationError as error:
            self.stopped = True
            result = VerificationResult(
                name=CaseName[operation.name],
                status=CaseStatus.FAILED,
                code=error.code,
                duration_ms=0,
                checks=(),
                assertions=(),
            )
        self.results.append(result)
        if result.status is not CaseStatus.PASSED:
            self.stopped = True
        return result

    def finish(self):
        if len(self.results) != len(self.operations):
            self.stopped = True
        for op in self.operations[len(self.results) :]:
            self.results.append(
                VerificationResult(
                    name=CaseName[op.name],
                    status=CaseStatus.BLOCKED,
                    code=ErrorCode.VERIFICATION_FAILED,
                    duration_ms=0,
                    checks=(),
                    assertions=(),
                )
            )
        return tuple(self.results)

    def pytest_collection_modifyitems(self, session, config, items):
        if tuple(item.nodeid for item in items) != tuple(n.path for n in self.nodes):
            raise ContractError()

    def pytest_runtest_logreport(self, report):
        if report.failed or report.skipped:
            self.stopped = True

    def pytest_runtest_setup(self, item):
        if self.stopped:
            raise ContractError()


def load_runtime():
    runtime = _runtime.get()
    if type(runtime) is not Runtime:
        import pytest

        raise pytest.UsageError("B3-B2 BLOCKED: trusted accredited runtime unavailable")
    return runtime
