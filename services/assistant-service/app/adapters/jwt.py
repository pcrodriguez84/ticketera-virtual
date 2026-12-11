from threading import Lock
from time import monotonic
from uuid import UUID

import httpx
import jwt

from app.domain.errors import ServiceError
from app.infrastructure.config import Settings


class JWTVerifier:
    """Solo RS256, claves del origen configurado y caché por proceso."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.keys = {}
        self.expires = 0.0
        self.refresh_after = 0.0
        self.lock = Lock()

    def _fetch(self, cid):
        with httpx.Client(
            trust_env=False, timeout=self.settings.http_timeout_seconds
        ) as client:
            response = client.get(
                str(self.settings.jwt_jwks_url), headers={"X-Correlation-ID": cid}
            )
            response.raise_for_status()
            keys = jwt.PyJWKSet.from_dict(response.json()).keys
        return {
            k.key_id: k.key
            for k in keys
            if k.key_id
            and k.algorithm_name == "RS256"
            and k.public_key_use in (None, "sig")
            and k.key_type == "RSA"
        }

    def verify(self, token: str, cid: str) -> UUID:
        invalid = ServiceError(401, "UNAUTHORIZED", "Token inválido")
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if (
                header.get("alg") != "RS256"
                or not isinstance(kid, str)
                or not kid.strip()
            ):
                raise invalid
            with self.lock:
                now = monotonic()
                if now >= self.expires or (
                    kid not in self.keys and now >= self.refresh_after
                ):
                    try:
                        keys = self._fetch(cid)
                        if not keys:
                            raise ValueError()
                    except Exception:
                        raise ServiceError(
                            503, "AUTH_UNAVAILABLE", "JWKS no disponible"
                        ) from None
                    self.keys, self.expires, self.refresh_after = (
                        keys,
                        now + 300,
                        now + 1,
                    )
                key = self.keys.get(kid)
            if key is None:
                raise invalid
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_user_audience,
                options={"require": ["iss", "aud", "exp", "sub"], "strict_aud": True},
            )
            subject = UUID(claims["sub"])
            roles, role = claims.get("roles", []), claims.get("role", "")
            if (
                not isinstance(roles, list)
                or not all(isinstance(x, str) for x in roles)
                or not isinstance(role, str)
            ):
                raise invalid
            if "CUSTOMER" not in [*roles, role]:
                raise ServiceError(403, "FORBIDDEN", "Se requiere rol CUSTOMER")
            return subject
        except (jwt.PyJWTError, ValueError, TypeError, RecursionError):
            raise invalid from None
