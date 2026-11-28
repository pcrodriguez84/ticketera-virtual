"""B5 PostgreSQL cases: explicit collection, blocked disposable fixture only."""

import json
from dataclasses import replace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import delete, update

from app.api.auth import get_tokens
from app.api.routes.authentication import get_login, get_profile
from app.application.auth import GetProfile, Login
from app.application.register import RegisterCommand, RegisterCustomer
from app.core.config import Settings
from app.infrastructure.db.models import UserModel, UserRoleModel
from app.infrastructure.passwords import PBKDF2PasswordHasher
from app.infrastructure.tokens import TokenService
from app.main import create_app
from integration.persistence_cases import persistence_runtime as persistence_runtime


@pytest.fixture
def tokens():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    public.pop("key_ops", None)
    public.update(kid="b5-postgres-test", alg="RS256", use="sig")
    return TokenService(pem, {"keys": [public]}, "b5-postgres-test")


def test_postgresql_credentials_login_and_current_profile(persistence_runtime, tokens):
    factory = persistence_runtime.unit_of_work
    hasher = PBKDF2PasswordHasher()
    user = RegisterCustomer(factory, hasher).execute(
        RegisterCommand(
            f"b5-{uuid4().hex}@example.com", "synthetic-password", "Original"
        )
    )
    with factory() as work:
        credentials = work.users.get_credentials(user.email.upper())
    assert credentials.user == user
    assert hasher.verify("synthetic-password", credentials.password_hash)
    assert not hasattr(user, "password_hash")
    service = Login(factory, hasher, tokens)
    app = create_app(Settings(environment="test"))
    app.dependency_overrides[get_tokens] = lambda: tokens
    app.dependency_overrides[get_login] = lambda: service
    app.dependency_overrides[get_profile] = lambda: GetProfile(factory)
    with TestClient(app) as client:
        response = client.post(
            "/v1/auth/login",
            json={"email": user.email.upper(), "password": "synthetic-password"},
        )
        assert response.status_code == 200
        headers = {"Authorization": "Bearer " + response.json()["accessToken"]}
        with persistence_runtime.session_factory() as session:
            session.execute(
                update(UserModel)
                .where(UserModel.id == user.id)
                .values(display_name="Updated")
            )
            session.commit()
        assert (
            client.get("/v1/users/me", headers=headers).json()["displayName"]
            == "Updated"
        )
        assert GetProfile(factory).execute(user.id) == replace(
            user, display_name="Updated"
        )
        with persistence_runtime.session_factory() as session:
            session.execute(
                delete(UserRoleModel).where(UserRoleModel.user_id == user.id)
            )
            session.execute(delete(UserModel).where(UserModel.id == user.id))
            session.commit()
        assert client.get("/v1/users/me", headers=headers).status_code == 401
        assert (
            client.post(
                "/v1/auth/login",
                json={"email": user.email, "password": "synthetic-password"},
            ).status_code
            == 401
        )
