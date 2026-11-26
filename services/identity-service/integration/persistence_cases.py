"""B4 PostgreSQL cases, explicit collection only; no operational fixture yet.

Run only after the reviewed disposable Compose fixture is implemented. The
ordinary suite and existing 19-node migration matrix do not collect this module.
No URL, environment flag or caller assertion opens a connection here.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes.registration import get_registration_service
from app.application.errors import DuplicateEmailError, PersistenceError
from app.application.register import RegisterCommand, RegisterCustomer
from app.core.config import Settings
from app.domain.user import Role, User
from app.infrastructure.db import repository
from app.infrastructure.db.models import UserModel
from app.infrastructure.passwords import PBKDF2PasswordHasher
from app.main import create_app


@pytest.fixture(scope="module")
def persistence_runtime():
    raise pytest.UsageError(
        "B4 PostgreSQL BLOCKED: reviewed disposable Compose fixture unavailable"
    )


def test_repository_round_trip_roles_and_email(persistence_runtime):
    for roles in ((Role.ADMIN,), (Role.ADMIN, Role.EVENT_OWNER), (Role.CUSTOMER,)):
        subject = User(
            id=uuid4(),
            email=f"RoundTrip-{uuid4().hex}@example.com",
            display_name="Name",
            roles=roles,
            created_at=datetime.now(UTC),
        )
        with persistence_runtime.unit_of_work() as work:
            work.users.add(subject, "synthetic-opaque-hash-only")
            work.commit()
        with persistence_runtime.unit_of_work() as work:
            loaded = work.users.get_by_id(subject.id)
            assert loaded.id == subject.id and loaded.email == subject.email
            assert loaded.created_at == subject.created_at and set(loaded.roles) == set(
                roles
            )
            assert (
                work.users.get_by_email(" " + subject.email.upper() + " ").id
                == subject.id
            )


def test_role_failure_rolls_back_user_on_fresh_connection(
    persistence_runtime, monkeypatch
):
    subject = User(
        id=uuid4(),
        email=f"rollback-{uuid4().hex}@example.com",
        display_name="Name",
        roles=(Role.CUSTOMER,),
        created_at=datetime.now(UTC),
    )
    original = repository.UserRoleModel

    def invalid_role(**values):
        return original(user_id=values["user_id"], role="INVALID_ROLE")

    with monkeypatch.context() as scoped:
        scoped.setattr(repository, "UserRoleModel", invalid_role)
        with pytest.raises(PersistenceError):
            with persistence_runtime.unit_of_work() as work:
                work.users.add(subject, "synthetic-opaque-hash-only")
                work.commit()
    with persistence_runtime.unit_of_work() as work:
        assert work.users.get_by_id(subject.id) is None
        assert work.users.get_by_email(subject.email) is None


def test_registration_hash_and_uniqueness(persistence_runtime):
    service = RegisterCustomer(persistence_runtime.unit_of_work, PBKDF2PasswordHasher())
    email = f"registration-{uuid4().hex}@example.com"
    subject = service.execute(
        RegisterCommand(email.upper(), "synthetic-password-only", "Name")
    )
    assert subject.email == email and subject.roles == (Role.CUSTOMER,)
    with persistence_runtime.session_factory() as session:
        stored = session.execute(
            select(UserModel.password_hash).where(UserModel.id == subject.id)
        ).scalar_one()
    assert PBKDF2PasswordHasher().verify("synthetic-password-only", stored)
    assert stored != "synthetic-password-only"
    with pytest.raises(DuplicateEmailError):
        service.execute(
            RegisterCommand(" " + email + " ", "synthetic-password-only", "Name")
        )


def test_concurrent_normalized_email_has_one_winner(persistence_runtime):
    email = f"concurrent-{uuid4().hex}@example.com"
    barrier = Barrier(2)

    def create(index):
        service = RegisterCustomer(
            persistence_runtime.unit_of_work, PBKDF2PasswordHasher()
        )
        barrier.wait(timeout=10)
        try:
            service.execute(
                RegisterCommand(
                    email.upper() if index else email, "synthetic-password-only", "Name"
                )
            )
            return "created"
        except DuplicateEmailError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(create, range(2))) == ["conflict", "created"]
    with persistence_runtime.unit_of_work() as work:
        assert work.users.get_by_email(email).roles == (Role.CUSTOMER,)


def test_registration_http_contract_with_postgres(persistence_runtime):
    application = create_app(Settings(environment="test", database_url=None))
    application.dependency_overrides[get_registration_service] = lambda: (
        RegisterCustomer(persistence_runtime.unit_of_work, PBKDF2PasswordHasher())
    )
    email = f"http-{uuid4().hex}@example.com"
    payload = {
        "email": email.upper(),
        "password": "synthetic-password-only",
        "displayName": "Name",
    }
    with TestClient(application) as client:
        response = client.post("/v1/auth/register", json=payload)
        assert response.status_code == 201
        assert response.json()["email"] == email and response.json()["roles"] == [
            "CUSTOMER"
        ]
        assert set(response.json()) == {
            "id",
            "email",
            "displayName",
            "roles",
            "createdAt",
        }
        assert client.post("/v1/auth/register", json=payload).status_code == 409
