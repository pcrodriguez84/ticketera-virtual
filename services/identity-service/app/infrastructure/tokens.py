"""RS256 only. Trust is external configuration, never token header URLs/keys."""

import json
from dataclasses import dataclass
from pathlib import Path
from time import time
from uuid import UUID

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import (
    MAX_INTERNAL_TOKEN_TTL,
    validate_internal_token_ttl,
    validate_jwt_timing,
)
from app.domain.user import Role

ISSUER = "ticketera-identity"
AUDIENCE = "ticketera-api"
INTERNAL_AUDIENCE = "ticketera-internal"
SERVICE_ROLE = "SERVICE"
TTL = 900
LEEWAY = 30
PUBLIC_FIELDS = {"kty", "kid", "use", "alg", "n", "e"}


class InvalidTokenError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    roles: frozenset[Role]


class TokenService:
    def __init__(
        self,
        private_pem: bytes,
        jwks: dict,
        active_kid: str,
        *,
        ttl_seconds: int = TTL,
        leeway_seconds: int = LEEWAY,
        internal_ttl_seconds: int = MAX_INTERNAL_TOKEN_TTL,
    ):
        validate_jwt_timing(ttl_seconds, leeway_seconds)
        validate_internal_token_ttl(internal_ttl_seconds)
        self._ttl_seconds = ttl_seconds
        self._leeway_seconds = leeway_seconds
        self._internal_ttl_seconds = internal_ttl_seconds
        try:
            private = serialization.load_pem_private_key(private_pem, password=None)
            if not isinstance(private, rsa.RSAPrivateKey) or private.key_size < 2048:
                raise ValueError()
            if private.public_key().public_numbers().e != 65537:
                raise ValueError()
            trusted = {}
            public = []
            for entry in jwks["keys"]:
                if set(entry) != PUBLIC_FIELDS:
                    raise ValueError()
                if (
                    entry["kty"] != "RSA"
                    or entry["alg"] != "RS256"
                    or entry["use"] != "sig"
                ):
                    raise ValueError()
                kid = entry["kid"]
                if not isinstance(kid, str) or not kid or kid in trusted:
                    raise ValueError()
                key = jwt.PyJWK.from_dict(entry, algorithm="RS256").key
                if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
                    raise ValueError()
                if key.public_numbers().e != 65537:
                    raise ValueError()
                trusted[kid] = key
                # Construct exclusively from public key numbers, not secrets.
                numbers = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key))
                public.append(
                    dict(
                        kty="RSA",
                        kid=kid,
                        use="sig",
                        alg="RS256",
                        n=numbers["n"],
                        e=numbers["e"],
                    )
                )
            if (
                private.public_key().public_numbers()
                != trusted[active_kid].public_numbers()
            ):
                raise ValueError()
            self._private = private
            self._trusted = trusted
            self._kid = active_kid
            self._public = public
        except Exception:
            raise ValueError("Invalid JWT key configuration") from None

    @classmethod
    def from_settings(cls, settings):
        try:
            return cls(
                Path(settings.jwt_private_key_path).read_bytes(),
                json.loads(Path(settings.jwt_jwks_path).read_text()),
                settings.jwt_active_kid,
                ttl_seconds=settings.jwt_ttl_seconds,
                leeway_seconds=settings.jwt_leeway_seconds,
                internal_ttl_seconds=settings.internal_token_ttl_seconds,
            )
        except Exception:
            raise ValueError("Invalid JWT key configuration") from None

    def jwks(self):
        return {"keys": [dict(key) for key in self._public]}

    @property
    def ttl_seconds(self):
        return self._ttl_seconds

    @property
    def internal_ttl_seconds(self):
        return self._internal_ttl_seconds

    def issue_service(self, client_id):
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("Invalid service client id")
        now = int(time())
        return jwt.encode(
            {
                "iss": ISSUER,
                "aud": INTERNAL_AUDIENCE,
                "sub": client_id,
                "roles": [SERVICE_ROLE],
                "iat": now,
                "exp": now + self._internal_ttl_seconds,
            },
            self._private,
            algorithm="RS256",
            headers={"kid": self._kid},
        )

    def issue(self, user):
        now = int(time())
        return jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "sub": str(user.id),
                "roles": [r.value for r in user.roles],
                "iat": now,
                "exp": now + self._ttl_seconds,
            },
            self._private,
            algorithm="RS256",
            headers={"kid": self._kid},
        )

    def verify(self, token):
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or any(
                key in header for key in ("jku", "jwk", "x5u", "x5c", "crit")
            ):
                raise ValueError()
            kid = header.get("kid")
            if not isinstance(kid, str) or kid not in self._trusted:
                raise ValueError()
            claims = jwt.decode(
                token,
                self._trusted[kid],
                algorithms=["RS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                leeway=self._leeway_seconds,
                options={
                    "require": ["iss", "aud", "sub", "roles", "iat", "exp"],
                    "strict_aud": True,
                },
            )
            subject = UUID(claims["sub"])
            roles = claims["roles"]
            if (
                str(subject) != claims["sub"]
                or not isinstance(roles, list)
                or not roles
            ):
                raise ValueError()
            # Validate before set conversion so duplicates cannot disappear.
            if any(type(role) is not str or role not in Role for role in roles):
                raise ValueError()
            if len(roles) != len(set(roles)):
                raise ValueError()
            if any(type(c) is not int for c in (claims["iat"], claims["exp"])):
                raise ValueError()
            if claims["exp"] <= claims["iat"]:
                raise ValueError()
            return Principal(subject, frozenset(Role(role) for role in roles))
        except Exception:
            raise InvalidTokenError() from None
