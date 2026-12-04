"""B5 real PostgreSQL and real HTTP; only through the disposable B6 Compose."""

from dataclasses import replace
from uuid import uuid4

import httpx
from sqlalchemy import delete, update

from app.application.auth import GetProfile
from app.application.register import RegisterCommand, RegisterCustomer
from app.infrastructure.db.models import UserModel, UserRoleModel
from app.infrastructure.passwords import PBKDF2PasswordHasher
from integration.persistence_cases import persistence_runtime as persistence_runtime


def test_postgresql_credentials_login_and_current_profile(persistence_runtime):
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
    with httpx.Client(
        base_url="http://identity:8001", timeout=30, trust_env=False
    ) as client:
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
