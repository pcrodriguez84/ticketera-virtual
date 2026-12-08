"""Collection is offline. Real execution needs a future trusted runtime loader."""

from dataclasses import dataclass, field

import pytest

from integration.connections import accredit_run, execute_verification
from integration.contracts import MigratorSecrets, RunManifest


@dataclass(frozen=True, repr=False)
class IntegrationRuntime:
    manifest: RunManifest
    secrets: MigratorSecrets = field(repr=False)

    def verify(self, operation):
        # Data alone does not authorize: accredit_run still requires its trusted
        # inspector, which is unavailable by default.
        capability = accredit_run(self.manifest)
        return execute_verification(capability, self.secrets, operation)


def _load_runtime():
    from integration.runtime import load_runtime

    return load_runtime()


@pytest.fixture(scope="session")
def integration_runtime():
    return _load_runtime()
