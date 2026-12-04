"""B4 PostgreSQL cases, explicit collection only; inspected B6 Compose required.

Run only with the documented B6 Compose procedure on fresh disposable resources. The
ordinary suite and existing 19-node migration matrix do not collect this module.
No URL, environment flag or caller assertion opens a connection here.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import event, select

from app.application.errors import DuplicateEmailError, PersistenceError
from app.application.register import RegisterCommand, RegisterCustomer
from app.domain.user import Role, User
from app.infrastructure.db.models import UserModel, UserRoleModel
from app.infrastructure.db.unit_of_work import SQLAlchemyUnitOfWork
from app.infrastructure.passwords import PBKDF2PasswordHasher


@pytest.fixture(scope="module")
def persistence_runtime():
    from integration.compose_runtime import persistence_context

    try:
        with persistence_context() as runtime:
            yield runtime
    except Exception:
        raise pytest.UsageError(
            "B4/B5 PostgreSQL requires inspected B6 Compose"
        ) from None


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


def test_role_failure_rolls_back_user_on_fresh_connection(persistence_runtime):
    subject = User(
        id=uuid4(),
        email=f"rollback-{uuid4().hex}@example.com",
        display_name="Name",
        roles=(Role.CUSTOMER,),
        created_at=datetime.now(UTC),
    )

    # Inject an invalid assignment into a real, test-local ORM session. PostgreSQL
    # executes the INSERT/CHECK and the unchanged repository maps its real error.
    def invalid_role(session, flush_context, instances):
        for entity in session.new:
            if isinstance(entity, UserRoleModel):
                entity.role = "INVALID_ROLE"

    with persistence_runtime.session_factory() as session:
        event.listen(session, "before_flush", invalid_role)
        with pytest.raises(PersistenceError):
            with SQLAlchemyUnitOfWork(lambda: session) as work:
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
    email = f"http-{uuid4().hex}@example.com"
    payload = {
        "email": email.upper(),
        "password": "synthetic-password-only",
        "displayName": "Name",
    }
    with httpx.Client(
        base_url="http://identity:8001", timeout=30, trust_env=False
    ) as client:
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
    with persistence_runtime.unit_of_work() as work:
        assert str(work.users.get_by_email(email).id) == response.json()["id"]
