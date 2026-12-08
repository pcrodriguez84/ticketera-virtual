from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from uuid import UUID

import httpx
import jwt
from jwt import PyJWKClient, PyJWKClientError
from jwt.exceptions import PyJWKClientConnectionError

from app.core.config import Settings
from app.core.errors import AppError


@dataclass(frozen=True)
class TokenPrincipal:
    user_id: UUID | None
    roles: set[str]
    subject: str
    audience: str | list[str]
    issuer: str
    claims: dict[str, Any]


class _TrustedKeySet(PyJWKClient):
    def get_signing_keys(self, refresh=False):
        # Failure to load usable public keys is infrastructure failure. A
        # missing kid *after* a successful lookup remains a token error.
        try:
            return super().get_signing_keys(refresh)
        except Exception:
            raise AppError(
                503, "AUTH_UNAVAILABLE", "Authentication provider unavailable"
            ) from None


@lru_cache(maxsize=8)
def _get_cached_jwk_client(jwks_url: str, lifespan: int, timeout: float) -> PyJWKClient:
    return _TrustedKeySet(
        jwks_url,
        cache_jwk_set=True,
        lifespan=lifespan,
        timeout=timeout,
    )


def clear_jwks_cache() -> None:
    _get_cached_jwk_client.cache_clear()


class JWKSClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _get_client(self) -> PyJWKClient:
        jwks_url = self._settings.jwt_jwks_url.strip()
        if (
            not self._settings.internal_url_allowed(jwks_url)
            or self._settings.jwt_jwks_cache_ttl_seconds < 1
        ):
            raise AppError(
                status_code=503,
                code="AUTH_UNAVAILABLE",
                message="Authentication configuration unavailable",
            )
        return _get_cached_jwk_client(
            jwks_url,
            self._settings.jwt_jwks_cache_ttl_seconds,
            self._settings.jwt_jwks_timeout_seconds,
        )

    def get_signing_key(self, token: str):
        try:
            return self._get_client().get_signing_key_from_jwt(token)
        except AppError:
            raise
        except PyJWKClientConnectionError as exc:
            raise AppError(
                status_code=503,
                code="AUTH_UNAVAILABLE",
                message="Authentication provider unavailable",
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                status_code=503,
                code="AUTH_UNAVAILABLE",
                message="Authentication provider unavailable",
            ) from exc
        except (PyJWKClientError, jwt.DecodeError) as exc:
            # Unknown kid, malformed JWKS/JWT header, or invalid key material.
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            ) from exc
        except jwt.PyJWTError as exc:
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            ) from exc
        except Exception as exc:  # fail closed
            raise AppError(
                status_code=503,
                code="AUTH_UNAVAILABLE",
                message="Authentication provider unavailable",
            ) from exc


class JWTVerifier:
    def __init__(
        self, settings: Settings, jwks_client: JWKSClient | None = None
    ) -> None:
        self._settings = settings
        self._jwks_client = jwks_client or JWKSClient(settings)

    def verify(self, token: str, *, expected_audience: str) -> TokenPrincipal:
        if not token or not token.strip():
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            )

        try:
            header = jwt.get_unverified_header(token)
            if (
                header.get("alg") != "RS256"
                or not isinstance(header.get("kid"), str)
                or not header["kid"].strip()
            ):
                raise jwt.InvalidTokenError()
            signing_key = self._jwks_client.get_signing_key(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(self._settings.jwt_algorithms),
                audience=expected_audience,
                issuer=self._settings.jwt_issuer,
                options={
                    "require": ["exp", "iss", "aud", "sub"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                    "strict_aud": True,
                },
            )
        except AppError:
            raise
        except jwt.ExpiredSignatureError as exc:
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Token expired"
            ) from exc
        except jwt.InvalidTokenError as exc:
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            ) from exc
        except Exception as exc:  # fail closed
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            ) from exc

        roles = self._extract_roles(claims)
        subject = claims["sub"]
        if not subject.strip():
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            )

        user_id: UUID | None = None
        if expected_audience == self._settings.jwt_user_audience:
            try:
                user_id = UUID(subject)
            except Exception as exc:
                raise AppError(
                    status_code=401, code="UNAUTHORIZED", message="Invalid token"
                ) from exc

        return TokenPrincipal(
            user_id=user_id,
            roles=roles,
            subject=subject,
            audience=claims.get("aud"),
            issuer=str(claims.get("iss")),
            claims=claims,
        )

    @staticmethod
    def _extract_roles(claims: dict[str, Any]) -> set[str]:
        roles_raw = claims.get("roles", [])
        if roles_raw is None:
            roles_raw = []
        if not isinstance(roles_raw, list) or not all(
            isinstance(r, str) for r in roles_raw
        ):
            raise AppError(
                status_code=401, code="UNAUTHORIZED", message="Invalid token"
            )
        roles = set(roles_raw)
        role = claims.get("role")
        if role is not None:
            if not isinstance(role, str):
                raise AppError(
                    status_code=401, code="UNAUTHORIZED", message="Invalid token"
                )
            if role:
                roles.add(role)
        return roles
