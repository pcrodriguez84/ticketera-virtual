from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier


def _rsa_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


class StaticJWKSClient:
    def __init__(self, public_pem: bytes):
        self._public_pem = public_pem

    def get_signing_key(self, token: str):
        class Key:
            key = self._public_pem

        return Key()


def _settings() -> Settings:
    return Settings(
        jwt_jwks_url="https://identity.test/jwks",
        jwt_issuer="ticketera-identity",
        jwt_user_audience="ticketera-api",
    )


def _token(
    private_pem,
    *,
    aud="ticketera-api",
    roles=None,
    sub=None,
    exp=None,
    algorithm="RS256",
    kid="k1",
):
    now = datetime.now(UTC)
    payload = {
        "sub": str(sub or uuid4()),
        "iss": "ticketera-identity",
        "aud": aud,
        "exp": int((exp or now + timedelta(minutes=10)).timestamp()),
        "iat": int(now.timestamp()),
    }
    if roles is not None:
        payload["roles"] = roles
    headers = {} if kid is None else {"kid": kid}
    key = private_pem if algorithm == "RS256" else "fixture-hmac-secret-32-bytes-long"
    return jwt.encode(payload, key, algorithm=algorithm, headers=headers)


def test_valid_user_token_is_accepted() -> None:
    private_pem, public_pem = _rsa_pair()
    user_id = uuid4()
    verifier = JWTVerifier(_settings(), jwks_client=StaticJWKSClient(public_pem))

    principal = verifier.verify(
        _token(private_pem, roles=["EVENT_OWNER"], sub=user_id),
        expected_audience="ticketera-api",
    )

    assert principal.user_id == user_id
    assert principal.roles == {"EVENT_OWNER"}


def test_expired_token_is_rejected() -> None:
    private_pem, public_pem = _rsa_pair()
    verifier = JWTVerifier(_settings(), jwks_client=StaticJWKSClient(public_pem))

    with pytest.raises(AppError) as exc:
        verifier.verify(
            _token(
                private_pem,
                roles=["EVENT_OWNER"],
                exp=datetime.now(UTC) - timedelta(minutes=1),
            ),
            expected_audience="ticketera-api",
        )

    assert exc.value.status_code == 401
    assert exc.value.code == "UNAUTHORIZED"


def test_wrong_audience_is_rejected() -> None:
    private_pem, public_pem = _rsa_pair()
    verifier = JWTVerifier(_settings(), jwks_client=StaticJWKSClient(public_pem))

    with pytest.raises(AppError) as exc:
        verifier.verify(
            _token(private_pem, aud="other", roles=["EVENT_OWNER"]),
            expected_audience="ticketera-api",
        )

    assert exc.value.status_code == 401
    assert exc.value.code == "UNAUTHORIZED"


def test_malformed_roles_are_rejected() -> None:
    private_pem, public_pem = _rsa_pair()
    verifier = JWTVerifier(_settings(), jwks_client=StaticJWKSClient(public_pem))

    with pytest.raises(AppError) as exc:
        verifier.verify(
            _token(private_pem, roles="EVENT_OWNER"),
            expected_audience="ticketera-api",
        )

    assert exc.value.status_code == 401
    assert exc.value.code == "UNAUTHORIZED"


def test_missing_jwks_url_fails_closed() -> None:
    private_pem, _ = _rsa_pair()
    verifier = JWTVerifier(Settings(jwt_jwks_url=""))

    with pytest.raises(AppError) as exc:
        verifier.verify(_token(private_pem), expected_audience="ticketera-api")

    assert exc.value.status_code == 503
    assert exc.value.code == "AUTH_UNAVAILABLE"


class RecordingJWKSClient:
    def __init__(self):
        self.calls = 0

    def get_signing_key(self, token):
        self.calls += 1
        raise AssertionError("JWKS must not be queried for an invalid header")


def test_malformed_token_is_rejected_without_querying_jwks() -> None:
    jwks = RecordingJWKSClient()
    verifier = JWTVerifier(_settings(), jwks_client=jwks)

    with pytest.raises(AppError) as exc:
        verifier.verify("not-a-jwt", expected_audience="ticketera-api")

    assert exc.value.status_code == 401
    assert jwks.calls == 0


@pytest.mark.parametrize(
    ("algorithm", "kid"),
    [("HS256", "k1"), ("RS256", None), ("RS256", ""), ("RS256", " ")],
)
def test_invalid_jwt_header_is_rejected_without_querying_jwks(algorithm, kid) -> None:
    private_pem, _ = _rsa_pair()
    jwks = RecordingJWKSClient()
    verifier = JWTVerifier(_settings(), jwks_client=jwks)
    token = _token(private_pem, algorithm=algorithm, kid=kid)

    with pytest.raises(AppError) as exc:
        verifier.verify(token, expected_audience="ticketera-api")

    assert exc.value.status_code == 401
    assert jwks.calls == 0
