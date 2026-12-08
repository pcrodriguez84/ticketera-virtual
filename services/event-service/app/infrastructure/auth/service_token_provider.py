from concurrent.futures import Future
from threading import Lock
from time import time

import httpx

from app.application.ports.service_token_provider import ServiceToken
from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier

MARGIN = 30


def unavailable() -> AppError:
    return AppError(
        503, "SERVICE_AUTH_UNAVAILABLE", "Service authentication unavailable"
    )


class IdentityTokenProvider:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client,
        verifier: JWTVerifier,
        clock=time,
    ):
        self.settings = settings
        self.client = client
        self.verifier = verifier
        self.clock = clock
        self._lock = Lock()
        self._cached: ServiceToken | None = None
        self._flight: Future[ServiceToken | None] | None = None

    def get_token(self, correlation_id: str) -> ServiceToken:
        with self._lock:
            if self._cached and self._cached.expires_at > self.clock() + MARGIN:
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
                # Never publish remote errors (request headers/body) to waiters.
                pass
            finally:
                with self._lock:
                    self._cached = result
                    flight.set_result(result)
                    self._flight = None
        try:
            token = flight.result(
                timeout=self.settings.identity_token_timeout_seconds
                + self.settings.jwt_jwks_timeout_seconds
            )
        except TimeoutError:
            raise unavailable() from None
        if token is None or token.expires_at <= self.clock() + MARGIN:
            raise unavailable()
        return token

    def _issue(self, correlation_id: str) -> ServiceToken:
        s = self.settings
        if not s.internal_client_secret or not s.internal_url_allowed(
            s.identity_base_url
        ):
            raise unavailable()
        response = self.client.post(
            s.identity_base_url.rstrip("/") + "/internal/v1/auth/service-token",
            json={
                "clientId": "event-service",
                "clientSecret": s.internal_client_secret.get_secret_value(),
            },
            headers={"X-Correlation-ID": correlation_id},
            timeout=s.identity_token_timeout_seconds,
            follow_redirects=False,
        )
        if response.status_code != 200:
            raise unavailable()
        body = response.json()
        token, ttl = body["accessToken"], body["expiresIn"]
        if (
            not isinstance(token, str)
            or body["tokenType"] != "Bearer"
            or type(ttl) is not int
            or not MARGIN < ttl <= 120
        ):
            raise unavailable()
        claims = self.verifier.verify(
            token, expected_audience=s.jwt_internal_audience
        ).claims
        if (
            claims["sub"] != "event-service"
            or claims["roles"] != ["SERVICE"]
            or type(claims["iat"]) is not int
            or type(claims["exp"]) is not int
            or claims["exp"] - claims["iat"] != ttl
            or claims["exp"] <= self.clock() + MARGIN
        ):
            raise unavailable()
        return ServiceToken(token, claims["exp"])
