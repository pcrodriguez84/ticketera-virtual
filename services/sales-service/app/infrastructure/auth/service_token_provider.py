"""Acquire and cache Sales service JWTs without exposing credentials."""

from concurrent.futures import Future
from threading import Lock
from time import time

import httpx

from app.application.ports.service_token_provider import ServiceToken
from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier

RENEWAL_MARGIN_SECONDS = 30
MAX_TOKEN_TTL_SECONDS = 120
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


def _unavailable() -> AppError:
    return AppError(
        status_code=503,
        code="EVENT_SERVICE_UNAVAILABLE",
        message="Event service unavailable",
    )


def _placeholder_secret(secret: str) -> bool:
    value = secret.strip()
    return (
        not value
        or value.casefold() in _PLACEHOLDER_SECRETS
        or (value.startswith("<") and value.endswith(">"))
    )


class IdentityTokenProvider:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client,
        verifier: JWTVerifier,
        clock=time,
    ) -> None:
        self._settings = settings
        self._client = client
        self._verifier = verifier
        self._clock = clock
        self._lock = Lock()
        self._cached: ServiceToken | None = None
        self._flight: Future[ServiceToken | None] | None = None

    def get_token(self, correlation_id: str) -> ServiceToken:
        with self._lock:
            if (
                self._cached
                and self._cached.expires_at > self._clock() + RENEWAL_MARGIN_SECONDS
            ):
                return self._cached
            flight = self._flight
            leader = flight is None
            if flight is None:
                self._flight = flight = Future()

        if leader:
            result = None
            try:
                result = self._issue(correlation_id)
            except Exception:
                # Waiters receive only the sanitized public dependency error.
                pass
            finally:
                with self._lock:
                    self._cached = result
                    flight.set_result(result)
                    self._flight = None

        try:
            token = flight.result(
                timeout=self._settings.identity_token_timeout_seconds
                + self._settings.jwt_jwks_timeout_seconds
            )
        except TimeoutError:
            raise _unavailable() from None
        if token is None or token.expires_at <= self._clock() + RENEWAL_MARGIN_SECONDS:
            raise _unavailable()
        return token

    def _issue(self, correlation_id: str) -> ServiceToken:
        settings = self._settings
        if not settings.internal_url_allowed(settings.identity_base_url):
            raise _unavailable()
        configured = settings.internal_client_secret
        secret = configured.get_secret_value() if configured else ""
        if _placeholder_secret(secret):
            raise _unavailable()

        response = self._client.post(
            settings.identity_base_url.rstrip("/") + "/internal/v1/auth/service-token",
            json={"clientId": "sales-service", "clientSecret": secret},
            headers={"X-Correlation-ID": correlation_id},
            timeout=settings.identity_token_timeout_seconds,
            follow_redirects=False,
        )
        if response.status_code != 200:
            raise _unavailable()

        body = response.json()
        token = body["accessToken"]
        ttl = body["expiresIn"]
        if (
            not isinstance(token, str)
            or body["tokenType"] != "Bearer"
            or type(ttl) is not int
            or not RENEWAL_MARGIN_SECONDS < ttl <= MAX_TOKEN_TTL_SECONDS
        ):
            raise _unavailable()

        claims = self._verifier.verify(
            token, expected_audience=settings.jwt_internal_audience
        ).claims
        if (
            claims["sub"] != "sales-service"
            or claims.get("roles") != ["SERVICE"]
            or type(claims["iat"]) is not int
            or type(claims["exp"]) is not int
            or claims["exp"] - claims["iat"] != ttl
            or claims["exp"] <= self._clock() + RENEWAL_MARGIN_SECONDS
        ):
            raise _unavailable()
        return ServiceToken(bearer=token, expires_at=claims["exp"])
