from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db_session, get_jwt_verifier
from app.core.config import get_settings
from app.infrastructure.auth.jwt import JWTVerifier
from app.main import app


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


def _token(private_pem, *, aud, roles=None, sub=None):
    now = datetime.now(UTC)
    payload = {
        "sub": str(sub or uuid4()),
        "iss": "ticketera-identity",
        "aud": aud,
        "exp": int((now + timedelta(minutes=10)).timestamp()),
        "iat": int(now.timestamp()),
    }
    if roles is not None:
        payload["roles"] = roles
    return jwt.encode(payload, private_pem, algorithm="RS256", headers={"kid": "k1"})


def test_internal_event_requires_service_token(migrated_database, monkeypatch):
    private_pem, public_pem = _rsa_pair()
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
        owner_token = _token(private_pem, aud="ticketera-api", roles=["EVENT_OWNER"])
        created = client.post(
            "/v1/events",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "title": "Concierto",
                "startsAt": "2026-12-01T20:00:00Z",
                "endsAt": "2026-12-01T23:00:00Z",
                "venue": {"name": "Teatro", "city": "Bahia"},
            },
        )
        event_id = created.json()["id"]

        no_auth = client.get(f"/internal/v1/events/{event_id}")
        assert no_auth.status_code == 401

        user_token = _token(private_pem, aud="ticketera-api", roles=["EVENT_OWNER"])
        user_resp = client.get(
            f"/internal/v1/events/{event_id}",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        assert user_resp.status_code == 401

        service_token = _token(
            private_pem,
            aud="ticketera-internal",
            roles=["SERVICE"],
            sub="sales-service",
        )
        ok = client.get(
            f"/internal/v1/events/{event_id}",
            headers={"Authorization": f"Bearer {service_token}"},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["id"] == event_id
        assert "status" in body
        assert "ownerId" in body

    app.dependency_overrides.clear()
    get_settings.cache_clear()
