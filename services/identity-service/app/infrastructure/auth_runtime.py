from threading import Lock

from app.application.auth import Login
from app.application.service_tokens import IssueServiceToken, ServiceClientCredential
from app.infrastructure.passwords import PBKDF2PasswordHasher
from app.infrastructure.tokens import TokenService


class AuthRuntime:
    """Load external configuration once, fail closed; no generated default keys."""

    def __init__(self, settings, unit_of_work):
        self._settings = settings
        self._unit_of_work = unit_of_work
        self._tokens = None
        self._login = None
        self._service_token = None
        self._lock = Lock()

    def tokens(self):
        with self._lock:
            if self._tokens is None:
                self._tokens = TokenService.from_settings(self._settings)
            return self._tokens

    def login(self):
        tokens = self.tokens()
        with self._lock:
            if self._login is None:
                self._login = Login(self._unit_of_work, PBKDF2PasswordHasher(), tokens)
            return self._login

    def service_token(self):
        tokens = self.tokens()
        with self._lock:
            if self._service_token is None:
                clients = [
                    ServiceClientCredential(
                        client_id,
                        config.client_secret.get_secret_value(),
                        config.enabled,
                    )
                    for client_id, config in self._settings.internal_clients.items()
                ]
                self._service_token = IssueServiceToken(clients, tokens)
            return self._service_token
