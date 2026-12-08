import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db_session, get_jwt_verifier
from app.core.config import get_settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier, clear_jwks_cache
from app.main import app


@pytest.fixture
def rsa_keys():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


class StaticJWKSClient:
    def __init__(self, public_pem: bytes):
        self._public_pem = public_pem

    def get_signing_key(self, token: str):
        header = jwt.get_unverified_header(token)
        if header.get("kid") != "test-kid":
            raise AppError(401, "UNAUTHORIZED", "Invalid token")

        class Key:
            key = self._public_pem

        return Key()


@pytest.mark.parametrize("case", ["malformed", "HS256", "missing-kid", "blank-kid"])
def test_invalid_header_never_queries_jwks(rsa_keys, case):
    jwks = Mock()
    verifier = JWTVerifier(get_settings(), jwks_client=jwks)
    if case == "malformed":
        token = "invalid"
    elif case == "HS256":
        token = jwt.encode({}, b"x" * 32, algorithm=case, headers={"kid": "k"})
    else:
        headers = {} if case == "missing-kid" else {"kid": "  "}
        token = jwt.encode({}, rsa_keys[0], algorithm="RS256", headers=headers)
    with pytest.raises(AppError) as err:
        verifier.verify(token, expected_audience="ticketera-api")
    assert err.value.status_code == 401
    jwks.get_signing_key.assert_not_called()


@pytest.fixture
def auth_client(rsa_keys, monkeypatch, migrated_database):
    _, public_pem = rsa_keys
    monkeypatch.setenv("EVENT_SERVICE_JWT_JWKS_URL", "https://identity.test/jwks")
    get_settings.cache_clear()
    settings = get_settings()
    engine = migrated_database["engine"]
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db_session():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    verifier = JWTVerifier(settings, jwks_client=StaticJWKSClient(public_pem))
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    app.dependency_overrides[get_db_session] = override_db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def make_token(
    private_pem: bytes,
    *,
    roles=None,
    role=None,
    sub=None,
    iss="ticketera-identity",
    aud="ticketera-api",
    exp=None,
    kid="test-kid",
    extra=None,
):
    now = datetime.now(UTC)
    payload = {
        "sub": str(sub or uuid4()),
        "iss": iss,
        "aud": aud,
        "exp": int((exp or (now + timedelta(minutes=10))).timestamp()),
        "iat": int(now.timestamp()),
    }
    if roles is not None:
        payload["roles"] = roles
    if role is not None:
        payload["role"] = role
    if extra:
        payload.update(extra)
    headers = {"kid": kid}
    return jwt.encode(payload, private_pem, algorithm="RS256", headers=headers)


def test_valid_user_token_allows_protected_endpoint(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["EVENT_OWNER"])
    resp = auth_client.post(
        "/v1/events",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Concierto",
            "description": "Show",
            "startsAt": "2026-12-01T20:00:00Z",
            "endsAt": "2026-12-01T23:00:00Z",
            "venue": {"name": "Teatro", "city": "Bahia", "address": "Calle 1"},
        },
    )
    assert resp.status_code == 201


def test_expired_token_rejected(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(
        private_pem, roles=["EVENT_OWNER"], exp=datetime.now(UTC) - timedelta(minutes=1)
    )
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_invalid_signature_rejected(auth_client):
    other_private = rsa.generate_private_key(
        public_exponent=65537, key_size=2048
    ).private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    token = make_token(other_private, roles=["EVENT_OWNER"])
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_wrong_issuer_rejected(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["EVENT_OWNER"], iss="evil")
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_wrong_audience_rejected(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["EVENT_OWNER"], aud="ticketera-internal")
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_insufficient_role_rejected(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["CUSTOMER"])
    resp = auth_client.post(
        "/v1/events",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Concierto",
            "startsAt": "2026-12-01T20:00:00Z",
            "endsAt": "2026-12-01T23:00:00Z",
            "venue": {"name": "Teatro", "city": "Bahia"},
        },
    )
    assert resp.status_code == 403


def test_jwks_failure_is_fail_closed(rsa_keys, monkeypatch):
    private_pem, _ = rsa_keys
    monkeypatch.setenv("EVENT_SERVICE_JWT_JWKS_URL", "https://identity.test/jwks")
    get_settings.cache_clear()
    settings = get_settings()

    class FailingJWKS:
        def get_signing_key(self, token: str):
            raise RuntimeError("jwks down")

    verifier = JWTVerifier(settings, jwks_client=FailingJWKS())
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    with TestClient(app) as client:
        token = make_token(private_pem, roles=["EVENT_OWNER"])
        resp = client.get(
            "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
        )
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    assert resp.status_code == 503


def test_user_token_rejected_on_internal_endpoint(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["EVENT_OWNER"], aud="ticketera-api")
    resp = auth_client.get(
        f"/internal/v1/events/{uuid4()}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_service_token_allows_internal_endpoint(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(
        private_pem, roles=["SERVICE"], aud="ticketera-internal", sub="sales-service"
    )
    resp = auth_client.get(
        f"/internal/v1/events/{uuid4()}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 404


def test_missing_token_rejected(auth_client):
    resp = auth_client.post(
        "/v1/events",
        json={
            "title": "Concierto",
            "startsAt": "2026-12-01T20:00:00Z",
            "endsAt": "2026-12-01T23:00:00Z",
            "venue": {"name": "Teatro", "city": "Bahia"},
        },
    )
    assert resp.status_code == 401


@pytest.mark.parametrize(
    ("subject", "roles", "audience", "status"),
    [
        ("event-service", ["SERVICE"], "ticketera-internal", 403),
        (" sales-service ", ["SERVICE"], "ticketera-internal", 403),
        ("sales-service", ["ADMIN"], "ticketera-internal", 403),
        ("sales-service", ["SERVICE"], ["ticketera-api", "ticketera-internal"], 401),
    ],
)
def test_internal_authorization(
    auth_client, rsa_keys, subject, roles, audience, status
):
    token = make_token(rsa_keys[0], sub=subject, roles=roles, aud=audience)
    response = auth_client.get(
        f"/internal/v1/events/{uuid4()}", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == status


def test_other_owner_cannot_patch(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    owner = uuid4()
    owner_token = make_token(private_pem, roles=["EVENT_OWNER"], sub=owner)
    created = auth_client.post(
        "/v1/events",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={
            "title": "Concierto",
            "startsAt": "2026-12-01T20:00:00Z",
            "endsAt": "2026-12-01T23:00:00Z",
            "venue": {"name": "Teatro", "city": "Bahia"},
        },
    )
    assert created.status_code == 201
    event_id = created.json()["id"]

    other_token = make_token(private_pem, roles=["EVENT_OWNER"], sub=uuid4())
    resp = auth_client.patch(
        f"/v1/events/{event_id}",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"title": "Hack"},
    )
    assert resp.status_code == 403


def test_unknown_kid_rejected_as_401(monkeypatch, rsa_keys):
    private_pem, public_pem = rsa_keys
    public_key = serialization.load_pem_public_key(public_pem)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(public_key))
    monkeypatch.setattr(
        "app.infrastructure.auth.jwt._TrustedKeySet.fetch_data",
        lambda self: {"keys": [dict(jwk, kid="test-kid")]},
    )
    monkeypatch.setenv("EVENT_SERVICE_JWT_JWKS_URL", "https://identity.test/jwks")
    clear_jwks_cache()
    token = make_token(private_pem, roles=["EVENT_OWNER"], kid="wrong-kid")
    with pytest.raises(AppError) as err:
        JWTVerifier(get_settings()).verify(token, expected_audience="ticketera-api")
    assert err.value.status_code == 401


def test_malformed_token_rejected_as_401(auth_client):
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert resp.status_code == 401


def test_jwks_connection_failure_returns_503(rsa_keys, monkeypatch):
    from app.infrastructure.auth.jwt import JWKSClient, clear_jwks_cache

    private_pem, _ = rsa_keys
    monkeypatch.setenv("EVENT_SERVICE_JWT_JWKS_URL", "https://identity.test/jwks")
    clear_jwks_cache()
    get_settings.cache_clear()
    settings = get_settings()

    class FailingClient:
        def get_signing_key_from_jwt(self, token: str):
            raise jwt.exceptions.PyJWKClientConnectionError("jwks down")

    jwks = JWKSClient(settings)
    monkeypatch.setattr(jwks, "_get_client", lambda: FailingClient())
    verifier = JWTVerifier(settings, jwks_client=jwks)
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    with TestClient(app) as client:
        token = make_token(private_pem, roles=["EVENT_OWNER"])
        resp = client.get(
            "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
        )
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    clear_jwks_cache()
    assert resp.status_code == 503


def test_service_token_with_non_uuid_sub_allowed_on_internal_endpoint(
    auth_client, rsa_keys
):
    private_pem, _ = rsa_keys
    token = make_token(
        private_pem,
        roles=["SERVICE"],
        sub="sales-service",
        aud="ticketera-internal",
    )
    resp = auth_client.get(
        f"/internal/v1/events/{uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_user_token_with_non_uuid_sub_rejected(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["EVENT_OWNER"], sub="not-a-uuid")
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401


def test_user_token_with_service_role_rejected(auth_client, rsa_keys):
    private_pem, _ = rsa_keys
    token = make_token(private_pem, roles=["SERVICE"])
    resp = auth_client.get(
        "/v1/events?mine=true", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401
