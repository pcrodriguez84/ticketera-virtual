from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.api.deps import get_jwt_verifier
from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier
from app.main import app


@pytest.fixture
def rsa_keys():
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
    def __init__(self, public_pem: bytes) -> None:
        self._public_pem = public_pem

    def get_signing_key(self, token: str):
        class Key:
            key = self._public_pem

        return Key()


class FailingJWKSClient:
    def get_signing_key(self, token: str):
        raise AppError(
            status_code=503,
            code="AUTH_UNAVAILABLE",
            message="Authentication provider unavailable",
        )


def _settings() -> Settings:
    return Settings(jwt_jwks_url="https://identity.test/jwks")


def _make_token(
    private_pem: bytes,
    *,
    aud: str = "ticketera-internal",
    roles: list[str] | None = None,
    role: str | None = None,
    sub: str = "event-service",
    exp: datetime | None = None,
    iss: str = "ticketera-identity",
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": sub,
        "iss": iss,
        "aud": aud,
        "exp": int((exp or (now + timedelta(minutes=10))).timestamp()),
        "iat": int(now.timestamp()),
    }
    if roles is not None:
        payload["roles"] = roles
    if role is not None:
        payload["role"] = role
    return jwt.encode(payload, private_pem, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def install_verifier():
    def install(jwks_client) -> None:
        verifier = JWTVerifier(_settings(), jwks_client=jwks_client)
        app.dependency_overrides[get_jwt_verifier] = lambda: verifier

    yield install
    app.dependency_overrides.pop(get_jwt_verifier, None)


@pytest.fixture
def service_verifier(rsa_keys, install_verifier):
    _, public_pem = rsa_keys
    install_verifier(StaticJWKSClient(public_pem))


def test_readiness_rejects_missing_token(db_client) -> None:
    response = db_client.get(f"/internal/v1/events/{uuid4()}/inventory-readiness")

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_rejects_malformed_token(db_client, service_verifier) -> None:
    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": "Bearer not-a-jwt"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_rejects_user_token(db_client, service_verifier, rsa_keys) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-api",
        roles=["EVENT_OWNER"],
        sub=str(uuid4()),
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_rejects_internal_token_without_service_role(
    db_client, service_verifier, rsa_keys
) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        roles=["EVENT_OWNER"],
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_readiness_accepts_service_token(db_client, service_verifier, rsa_keys) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        roles=["SERVICE"],
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["ready"] is False


def test_readiness_rejects_service_token_with_wrong_subject(
    db_client, service_verifier, rsa_keys
) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        roles=["SERVICE"],
        sub="sales-consumer",
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_readiness_rejects_singular_service_role(
    db_client, service_verifier, rsa_keys
) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        role="SERVICE",
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_readiness_rejects_expired_service_token(
    db_client, service_verifier, rsa_keys
) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        roles=["SERVICE"],
        exp=datetime.now(UTC) - timedelta(minutes=1),
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_rejects_wrong_audience(
    db_client, service_verifier, rsa_keys
) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-api",
        roles=["SERVICE"],
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_rejects_wrong_issuer(db_client, service_verifier, rsa_keys) -> None:
    private_pem, _ = rsa_keys
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        roles=["SERVICE"],
        iss="evil",
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_readiness_jwks_failure_returns_503(
    db_client, install_verifier, rsa_keys
) -> None:
    private_pem, _ = rsa_keys
    install_verifier(FailingJWKSClient())
    token = _make_token(
        private_pem,
        aud="ticketera-internal",
        roles=["SERVICE"],
    )

    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "AUTH_UNAVAILABLE"


def test_readiness_rejects_non_exact_subject(
    db_client, service_verifier, rsa_keys
) -> None:
    token = _make_token(rsa_keys[0], roles=["SERVICE"], sub=" event-service ")
    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_readiness_rejects_mixed_audiences(
    db_client, service_verifier, rsa_keys
) -> None:
    token = _make_token(
        rsa_keys[0],
        roles=["SERVICE"],
        aud=["ticketera-internal", "ticketera-api"],
    )
    response = db_client.get(
        f"/internal/v1/events/{uuid4()}/inventory-readiness",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_internal_token_is_not_accepted_as_a_user(
    db_client, service_verifier, rsa_keys
) -> None:
    token = _make_token(rsa_keys[0], roles=["SERVICE"])
    response = db_client.put(
        f"/v1/events/{uuid4()}/inventory",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
