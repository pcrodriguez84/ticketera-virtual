"""Application/API tests use transactional memory doubles, never a database."""

import json
import logging
import socket
from datetime import UTC, datetime
from uuid import UUID

import psycopg
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.api.routes.registration import get_registration_service
from app.api.schemas import RegisterRequest
from app.application.errors import (
    DuplicateEmailError,
    InvalidRegistrationError,
    PersistenceError,
)
from app.application.register import RegisterCommand, RegisterCustomer
from app.core.config import Settings
from app.core.logging import LOGGER
from app.domain.user import Role
from app.infrastructure.passwords import PBKDF2PasswordHasher
from app.main import create_app

SECRET = "Private-passphrase-☎"
CREATED = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
USER_ID = UUID("12345678-1234-1234-1234-123456789abc")


@pytest.fixture(autouse=True)
def no_database_or_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Registration offline test attempted database/network access")

    monkeypatch.setattr(sa, "create_engine", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)


class RecordingHasher:
    def __init__(self):
        self.calls = []

    def hash(self, password):
        self.calls.append(password)
        return "synthetic-hash-only"


class MemoryWorkFactory:
    """A double for use-case behavior, NOT evidence of SQL atomicity/concurrency."""

    def __init__(self):
        self.rows = {}
        self.events = []
        self.fail = None

    def __call__(self):
        owner = self

        class Work:
            def __enter__(self):
                owner.events.append("begin")
                self.pending = []
                self.users = self
                self.committed = False
                return self

            def add(self, user, password_hash):
                owner.events.append("add")
                assert type(password_hash) is str
                self.pending.append((user, password_hash))
                if owner.fail == "roles":
                    raise PersistenceError()

            def commit(self):
                owner.events.append("commit")
                if owner.fail == "commit":
                    raise PersistenceError()
                for user, digest in self.pending:
                    if user.email in owner.rows:
                        raise DuplicateEmailError()
                    owner.rows[user.email] = (user, digest)
                self.committed = True

            def __exit__(self, *args):
                if not self.committed:
                    owner.events.append("rollback")
                owner.events.append("close")
                if owner.fail == "close":
                    raise PersistenceError()

        return Work()


def service(factory, hasher=None):
    return RegisterCustomer(
        factory,
        hasher or RecordingHasher(),
        new_id=lambda: USER_ID,
        clock=lambda: CREATED,
    )


def test_registration_normalizes_and_commits_customer_only():
    factory, hasher = MemoryWorkFactory(), RecordingHasher()
    command = RegisterCommand("  New@EXAMPLE.COM ", SECRET, "  Name  ")
    user = service(factory, hasher).execute(command)
    assert user.id == USER_ID and user.created_at == CREATED
    assert user.email == "new@example.com" and user.display_name == "  Name  "
    assert user.roles == (Role.CUSTOMER,)
    assert factory.events == ["begin", "add", "commit", "close"]
    assert factory.rows[user.email][1] == "synthetic-hash-only"
    assert hasher.calls == [SECRET]
    assert SECRET not in repr(command)


@pytest.mark.parametrize(
    "email,password,name",
    [
        ("bad", SECRET, "Name"),
        ("a@example.com", "short", "Name"),
        ("a@example.com", "x" * 129, "Name"),
        ("a@example.com", SECRET, ""),
        ("a@example.com", SECRET, "x" * 121),
        ("a@example.com", "x" * 7 + "\ud800", "Name"),
    ],
)
def test_invalid_command_precedes_hashing_or_transaction(email, password, name):
    factory, hasher = MemoryWorkFactory(), RecordingHasher()
    with pytest.raises(InvalidRegistrationError):
        service(factory, hasher).execute(RegisterCommand(email, password, name))
    assert not factory.events and not hasher.calls and not factory.rows


@pytest.mark.parametrize("failure", ["roles", "commit", "close"])
def test_failed_work_never_returns_success(failure):
    factory = MemoryWorkFactory()
    factory.fail = failure
    with pytest.raises(PersistenceError):
        service(factory).execute(RegisterCommand("new@example.com", SECRET, "Name"))
    assert factory.events[-1] == "close"
    if failure != "close":
        assert not factory.rows and "rollback" in factory.events


@pytest.fixture
def api():
    factory = MemoryWorkFactory()
    application = create_app(Settings(environment="test"))
    application.dependency_overrides[get_registration_service] = lambda: service(
        factory
    )
    with TestClient(application) as client:
        yield client, factory


def body(**changes):
    return {
        "email": " New@EXAMPLE.COM ",
        "password": SECRET,
        "displayName": "Name",
        **changes,
    }


def test_contractual_201_and_normalized_conflict(api):
    client, factory = api
    response = client.post(
        "/v1/auth/register", json=body(), headers={"X-Correlation-ID": "registration-1"}
    )
    assert response.status_code == 201
    assert response.json() == {
        "id": str(USER_ID),
        "email": "new@example.com",
        "displayName": "Name",
        "roles": ["CUSTOMER"],
        "createdAt": "2026-11-26T12:00:00Z",
    }
    assert response.headers["X-Correlation-ID"] == "registration-1"
    conflict = client.post("/v1/auth/register", json=body(email="NEW@example.com"))
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "EMAIL_ALREADY_REGISTERED"
    assert conflict.json()["correlationId"] == conflict.headers["X-Correlation-ID"]
    assert len(factory.rows) == 1
    assert SECRET not in response.text + conflict.text


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "x" * 8},
        {"password": "x" * 128},
        {"displayName": "x" * 120},
        {"displayName": " "},
        {"password": "🔐" * 128},
    ],
)
def test_contract_boundary_values_accepted(api, changes):
    client, _ = api
    assert client.post("/v1/auth/register", json=body(**changes)).status_code == 201


@pytest.mark.parametrize(
    "changes",
    [
        {"roles": ["ADMIN"]},
        {"roles": ["EVENT_OWNER"]},
        {"id": str(USER_ID)},
        {"password_hash": SECRET},
        {"email": "bad"},
        {"email": 42},
        {"password": "x" * 7},
        {"password": "x" * 129},
        {"password": 12345678},
        {"password": None},
        {"displayName": ""},
        {"displayName": "x" * 121},
        {"displayName": 1},
        {"display_name": "ignored"},
    ],
)
def test_contract_invalid_or_privileged_fields_rejected(api, changes):
    client, factory = api
    response = client.post("/v1/auth/register", json=body(**changes))
    assert response.status_code == 422
    assert set(response.json()) == {"code", "message", "correlationId"}
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert SECRET not in response.text
    assert not factory.events and not factory.rows


@pytest.mark.parametrize("field", ["email", "password", "displayName"])
def test_required_fields(api, field):
    client, factory = api
    payload = body()
    del payload[field]
    assert client.post("/v1/auth/register", json=payload).status_code == 422
    assert not factory.events


def test_hash_can_be_verified_and_never_returned(api):
    client, factory = api
    client.app.dependency_overrides[get_registration_service] = lambda: service(
        factory, PBKDF2PasswordHasher()
    )
    response = client.post("/v1/auth/register", json=body())
    assert response.status_code == 201
    digest = factory.rows["new@example.com"][1]
    assert PBKDF2PasswordHasher().verify(SECRET, digest)
    assert digest != SECRET and digest not in response.text
    request = RegisterRequest.model_validate(body())
    assert SECRET not in repr(request) + request.model_dump_json()


def test_sensitive_errors_and_logs_remain_sanitized(api):
    client, factory = api
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = Capture()
    LOGGER.addHandler(handler)
    try:
        invalid = client.post("/v1/auth/register", json=body(extra=SECRET))
        assert invalid.status_code == 422

        def fail(_):
            raise RuntimeError(SECRET + " private-hash-value")

        client.app.dependency_overrides[get_registration_service] = lambda: type(
            "FailingService", (), {"execute": staticmethod(fail)}
        )()
        response = client.post(
            "/v1/auth/register", json=body(), headers={"X-Correlation-ID": "error-1"}
        )
        assert response.status_code == 500
        assert response.json() == {
            "code": "INTERNAL_ERROR",
            "message": "Internal server error",
            "correlationId": "error-1",
        }
        text = response.text + invalid.text + "".join(records)
        assert SECRET not in text and "private-hash-value" not in text
        assert any(
            json.loads(item).get("exception_type") == "RuntimeError" for item in records
        )
        assert not factory.rows
    finally:
        LOGGER.removeHandler(handler)


def test_generated_openapi_matches_registration_contract(api):
    client, _ = api
    document = client.get("/openapi.json").json()
    operation = document["paths"]["/v1/auth/register"]["post"]
    assert operation["operationId"] == "registerCustomer"
    assert set(operation["responses"]) == {"201", "409", "422"}
    assert operation["parameters"][0]["name"] == "X-Correlation-ID"
    schemas = document["components"]["schemas"]
    request = schemas["RegisterRequest"]
    assert request["additionalProperties"] is False
    assert set(request["required"]) == {"email", "password", "displayName"}
    assert request["properties"]["password"]["writeOnly"] is True
    assert request["properties"]["password"]["minLength"] == 8
    assert request["properties"]["password"]["maxLength"] == 128
    assert set(schemas["UserResponse"]["properties"]) == {
        "id",
        "email",
        "displayName",
        "roles",
        "createdAt",
    }


def test_default_app_missing_database_fails_without_connection():
    with TestClient(
        create_app(Settings(environment="test", database_url=None))
    ) as client:
        assert client.get("/health").status_code == 200
        assert client.post("/v1/auth/register", json=body()).status_code == 500
