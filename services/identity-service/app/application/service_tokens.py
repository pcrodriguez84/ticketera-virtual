"""Internal service token issuance; client secrets stay in this use case."""

from dataclasses import dataclass, field
from hmac import compare_digest

_PLACEHOLDER_SECRETS = frozenset(
    {
        "change-me",
        "changeme",
        "example",
        "placeholder",
        "replace-me",
        "replace_me",
        "replaceme",
        "your-client-secret",
        "your-secret",
        "your_secret",
    }
)


class InvalidServiceCredentialsError(Exception):
    pass


class ServiceClientDisabledError(Exception):
    pass


class ServiceTokenUnavailableError(Exception):
    pass


def _placeholder_secret(secret: str) -> bool:
    value = secret.strip()
    return (
        not value
        or value.casefold() in _PLACEHOLDER_SECRETS
        or (value.startswith("<") and value.endswith(">"))
    )


@dataclass(frozen=True)
class ServiceClientCredential:
    client_id: str
    secret: str = field(repr=False)
    enabled: bool = True


class IssueServiceToken:
    def __init__(self, clients, tokens):
        self._clients = {client.client_id: client for client in clients}
        if len({client.secret for client in self._clients.values()}) != len(
            self._clients
        ):
            raise ServiceTokenUnavailableError()
        self._tokens = tokens

    @property
    def expires_in(self):
        return self._tokens.internal_ttl_seconds

    def execute(self, client_id, client_secret):
        if not self._clients:
            raise ServiceTokenUnavailableError()
        client = self._clients.get(client_id)
        if client is None:
            raise InvalidServiceCredentialsError()
        if _placeholder_secret(client.secret):
            raise ServiceTokenUnavailableError()
        if not compare_digest(
            client.secret.encode("utf-8"), client_secret.encode("utf-8")
        ):
            raise InvalidServiceCredentialsError()
        if not client.enabled:
            raise ServiceClientDisabledError()
        try:
            return self._tokens.issue_service(client.client_id)
        except Exception:
            raise ServiceTokenUnavailableError() from None
