"""B7 application/API/RSA tests. Persistence and locks here are memory doubles."""

import copy
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from threading import Barrier, RLock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.api.auth import get_tokens
from app.api.routes.authentication import get_login
from app.application.administration import (
    AuditContext,
    BootstrapAdmin,
    RoleAdministration,
)
from app.application.auth import Credentials, Login
from app.application.errors import AdministrationError, PersistenceError
from app.core.config import Settings
from app.domain.user import Role, User
from app.infrastructure.audit import JsonAudit
from app.infrastructure.passwords import PBKDF2PasswordHasher
from app.infrastructure.tokens import Principal, TokenService
from app.main import create_app


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("B7 offline tests cannot open sockets")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)


def user(*roles):
    identity = uuid4()
    return User(
        id=identity,
        email=f"{identity.hex}@example.com",
        display_name="Unchanged",
        created_at=datetime.now(UTC),
        roles=roles or (Role.CUSTOMER,),
    )


class Store:
    def __init__(self, *users):
        self.data = {u.id: u for u in users}
        self.lock = RLock()
        self.events = []
        self.audit = []
        self.failure = None

    def work(self):
        return Work(self)

    def emit(self, event):
        self.events.append("audit")
        self.audit.append(event)


class Work:
    def __init__(self, store):
        self.store = store
        self.users = self
        self.committed = False
        self.locked = False
        self.outcome_unknown = False

    def __enter__(self):
        self.store.events.append("begin")
        return self

    def prepare_administration(self, *, mutate):
        if self.store.failure == "prepare":
            raise PersistenceError()
        if mutate:
            self.store.lock.acquire()
            self.locked = True
        self.store.events.append("lock" if mutate else "read")
        self.backup = copy.copy(self.store.data)

    def prepare_bootstrap(self):
        self.prepare_administration(mutate=True)

    def __exit__(self, *args):
        try:
            if not self.committed and hasattr(self, "backup"):
                self.store.data = self.backup
                self.store.events.append("rollback")
            self.store.events.append("close")
            if self.store.failure == "close":
                self.outcome_unknown = True
                raise PersistenceError()
        finally:
            if self.locked:
                self.store.lock.release()

    def get_by_id(self, identity):
        self.store.events.append("lookup")
        if self.store.failure == "read":
            raise PersistenceError()
        return self.store.data.get(identity)

    def count_admins(self):
        self.store.events.append("count")
        if self.store.failure == "count":
            raise PersistenceError()
        return sum(Role.ADMIN in u.roles for u in self.store.data.values())

    def get_credentials(self, email):
        match = next((u for u in self.store.data.values() if u.email == email), None)
        return Credentials(match, self.store.digest) if match else None

    def assign_role(self, identity, role):
        self.store.events.append("assign")
        if self.store.failure == "write":
            raise PersistenceError()
        u = self.store.data[identity]
        self.store.data[identity] = replace(u, roles=tuple(sorted((*u.roles, role))))

    def revoke_role(self, identity, role):
        self.store.events.append("revoke")
        if self.store.failure == "write":
            raise PersistenceError()
        u = self.store.data[identity]
        self.store.data[identity] = replace(
            u, roles=tuple(r for r in u.roles if r != role)
        )

    def commit(self):
        self.store.events.append("commit")
        if self.store.failure == "commit":
            raise PersistenceError()
        self.committed = True


def execute(store, actor, target, role=None, action="ROLE_READ", claims=None):
    principal = Principal(
        actor.id, frozenset(actor.roles if claims is None else claims)
    )
    context = AuditContext(actor.id, "USER", "b7-unit")
    return RoleAdministration(store.work, store).execute(
        principal, str(target), role, action, context
    )


def test_roles_no_hierarchy_idempotence_identity_and_commit_order():
    admin, target = user(Role.ADMIN), user()
    store = Store(admin, target)
    assert execute(store, admin, admin.id).roles == (Role.ADMIN,)
    added = execute(store, admin, target.id, "EVENT_OWNER", "ROLE_ASSIGN")
    assert added.roles == (Role.CUSTOMER, Role.EVENT_OWNER)
    assert (
        execute(store, admin, target.id, "EVENT_OWNER", "ROLE_ASSIGN").result
        == "NO_CHANGE"
    )
    assert (
        execute(store, admin, target.id, "ADMIN", "ROLE_REVOKE").result == "NO_CHANGE"
    )
    assert execute(store, admin, target.id, "EVENT_OWNER", "ROLE_REVOKE").roles == (
        Role.CUSTOMER,
    )
    assert store.data[target.id] == target
    assert store.events[-3:] == ["commit", "close", "audit"]
    assert store.events.index("lock") < store.events.index("assign")


@pytest.mark.parametrize("role", [Role.CUSTOMER, Role.EVENT_OWNER])
def test_non_admin_cannot_validate_or_discover_targets(role):
    actor = user(role)
    store = Store(actor)
    with pytest.raises(AdministrationError) as error:
        execute(store, actor, "sensitive-invalid", "INVALID", "ROLE_ASSIGN")
    assert error.value.code == "FORBIDDEN"
    assert store.events.count("lookup") == 1
    assert store.audit[-1].target_id is None


@pytest.mark.parametrize("missing", [False, True])
def test_revoked_or_deleted_actor_precedes_target_validation(missing):
    actor = user(Role.CUSTOMER)
    store = Store() if missing else Store(actor)
    with pytest.raises(AdministrationError) as error:
        execute(store, actor, "bad", claims=(Role.ADMIN,))
    assert error.value.code == ("UNAUTHORIZED" if missing else "FORBIDDEN")


def test_new_admin_requires_new_token():
    actor = user(Role.ADMIN, Role.CUSTOMER)
    with pytest.raises(AdministrationError) as error:
        execute(Store(actor), actor, "bad", claims=(Role.CUSTOMER,))
    assert error.value.code == "FORBIDDEN"


@pytest.mark.parametrize(
    "target,role,code",
    [
        ("bad", "ADMIN", "VALIDATION_ERROR"),
        (str(uuid4()), "SERVICE", "VALIDATION_ERROR"),
        (str(uuid4()), "ADMIN", "USER_NOT_FOUND"),
    ],
)
def test_validation_then_lookup(target, role, code):
    actor = user(Role.ADMIN)
    with pytest.raises(AdministrationError) as error:
        execute(Store(actor), actor, target, role, "ROLE_ASSIGN")
    assert error.value.code == code


def test_last_admin_priority_last_role_and_self_administration():
    actor, customer = user(Role.ADMIN), user()
    store = Store(actor, customer)
    for target, role, code in (
        (actor.id, "ADMIN", "LAST_ADMIN_REQUIRED"),
        (customer.id, "CUSTOMER", "USER_REQUIRES_ROLE"),
    ):
        with pytest.raises(AdministrationError) as error:
            execute(store, actor, target, role, "ROLE_REVOKE")
        assert error.value.code == code
        assert store.audit[-1].result == "CONFLICT"
    second = user(Role.ADMIN, Role.CUSTOMER)
    store.data[second.id] = second
    execute(store, actor, actor.id, "CUSTOMER", "ROLE_ASSIGN")
    assert execute(store, actor, actor.id, "ADMIN", "ROLE_REVOKE").roles == (
        Role.CUSTOMER,
    )
    with pytest.raises(AdministrationError) as error:
        execute(store, actor, second.id)
    assert error.value.code == "FORBIDDEN"


@pytest.mark.parametrize("failure", ["prepare", "read", "write", "commit", "close"])
def test_failures_are_not_authorization_denials_and_audit_uncertainty(failure):
    actor, target = user(Role.ADMIN), user()
    store = Store(actor, target)
    store.failure = failure
    with pytest.raises(PersistenceError):
        execute(store, actor, target.id, "EVENT_OWNER", "ROLE_ASSIGN")
    assert store.audit[-1].result == (
        "UNKNOWN" if failure in ("commit", "close") else "ERROR"
    )
    assert all(e.result != "APPLIED" for e in store.audit)
    if failure != "close":
        assert store.data[target.id] == target


def test_count_error_rolls_back_and_audit_sink_failure_never_retries():
    a, b = user(Role.ADMIN, Role.CUSTOMER), user(Role.ADMIN)
    store = Store(a, b)
    store.failure = "count"
    with pytest.raises(PersistenceError):
        execute(store, a, b.id, "ADMIN", "ROLE_REVOKE")
    assert store.data[b.id] == b
    store.failure = None

    class BrokenAudit:
        def emit(self, event):
            raise OSError("sensitive-stream-message")

    service = RoleAdministration(store.work, BrokenAudit())
    principal = Principal(a.id, frozenset(a.roles))
    assert (
        service.execute(
            principal,
            str(a.id),
            "EVENT_OWNER",
            "ROLE_ASSIGN",
            AuditContext(a.id, "USER", "b7"),
        ).result
        == "APPLIED"
    )
    assert store.events.count("assign") == 1


def bootstrap(store, target):
    return BootstrapAdmin(store.work, store).execute(
        str(target), AuditContext(uuid4(), "OPERATOR", "bootstrap-test")
    )


def test_bootstrap_first_repeat_second_invalid_and_missing():
    a, b = user(), user()
    store = Store(a, b)
    assert bootstrap(store, a.id).roles == (Role.ADMIN, Role.CUSTOMER)
    assert bootstrap(store, a.id).result == "NO_CHANGE"
    for target, code in (
        (b.id, "BOOTSTRAP_ALREADY_INITIALIZED"),
        (uuid4(), "USER_NOT_FOUND"),
        ("bad", "VALIDATION_ERROR"),
    ):
        with pytest.raises(AdministrationError) as error:
            bootstrap(store, target)
        assert error.value.code == code
    assert store.audit[0].context.actor_type == "OPERATOR"


@pytest.mark.parametrize(
    "failure", ["prepare", "read", "count", "write", "commit", "close"]
)
def test_bootstrap_failures_never_emit_false_success(failure):
    target = user()
    store = Store(target)
    store.failure = failure
    with pytest.raises(PersistenceError):
        bootstrap(store, target.id)
    assert store.audit[-1].result == (
        "UNKNOWN" if failure in ("commit", "close") else "ERROR"
    )
    assert store.audit[-1].action == "ADMIN_BOOTSTRAP"
    if failure != "close":
        assert store.data[target.id] == target


@pytest.mark.parametrize(
    "scenario", ["duplicate", "roles", "cross", "self", "bootstrap"]
)
def test_serialized_memory_races_do_not_replace_postgres_evidence(scenario):
    a, b, target = (
        user(Role.ADMIN, Role.CUSTOMER),
        user(Role.ADMIN, Role.CUSTOMER),
        user(Role.CUSTOMER, Role.EVENT_OWNER),
    )
    store = Store(a, b, target)
    if scenario == "bootstrap":
        store = Store(user(), user())
        a, b = store.data.values()
    barrier = Barrier(2)

    def run(index):
        barrier.wait(timeout=5)
        try:
            if scenario == "bootstrap":
                return bootstrap(store, (a, b)[index].id).result
            if scenario == "duplicate":
                return execute(store, a, target.id, "ADMIN", "ROLE_ASSIGN").result
            if scenario == "roles":
                return execute(
                    store,
                    a,
                    target.id,
                    ("CUSTOMER", "EVENT_OWNER")[index],
                    "ROLE_REVOKE",
                ).result
            actor = (a, b)[index]
            other = (b, a)[index] if scenario == "cross" else actor
            return execute(store, actor, other.id, "ADMIN", "ROLE_REVOKE").result
        except AdministrationError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    expected = {
        "duplicate": ["APPLIED", "NO_CHANGE"],
        "roles": ["APPLIED", "USER_REQUIRES_ROLE"],
        "cross": ["APPLIED", "FORBIDDEN"],
        "self": ["APPLIED", "LAST_ADMIN_REQUIRED"],
        "bootstrap": ["APPLIED", "BOOTSTRAP_ALREADY_INITIALIZED"],
    }
    assert sorted(results) == sorted(expected[scenario])
    assert all(u.roles for u in store.data.values())
    assert any(Role.ADMIN in u.roles for u in store.data.values())


@pytest.fixture(scope="module")
def tokens():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.pop("key_ops", None)
    public.update(kid="b7-test", use="sig", alg="RS256")
    return TokenService(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
        {"keys": [public]},
        "b7-test",
    )


@pytest.fixture
def api(tokens):
    actor, target = user(Role.ADMIN, Role.CUSTOMER), user()
    store = Store(actor, target)
    app = create_app(Settings(environment="test", log_level="WARNING"))
    app.state.administration_service = RoleAdministration(store.work, JsonAudit())
    app.state.database.unit_of_work = store.work
    app.dependency_overrides[get_tokens] = lambda: tokens
    with TestClient(app) as client:
        yield client, store, actor, target, tokens


def headers(tokens, actor):
    return {
        "Authorization": "Bearer " + tokens.issue(actor),
        "X-Correlation-ID": "b7-api",
    }


@pytest.mark.parametrize("method", ["get", "put", "delete"])
@pytest.mark.parametrize(
    "identity",
    [
        "missing",
        "invalid",
        "customer",
        "owner",
        "revoked",
        "promoted",
        "deleted",
        "admin",
    ],
)
def test_http_precedence_and_safe_errors(api, method, identity, capsys):
    client, store, actor, target, tokens = api
    h = headers(tokens, actor)
    expected = 422
    if identity == "missing":
        h = {}
        expected = 401
    elif identity == "invalid":
        h = {"Authorization": "Bearer sensitive-invalid-token"}
        expected = 401
    elif identity in ("customer", "owner", "promoted"):
        old = replace(
            actor, roles=(Role.EVENT_OWNER if identity == "owner" else Role.CUSTOMER,)
        )
        h = headers(tokens, old)
        expected = 403
    elif identity == "revoked":
        store.data[actor.id] = replace(actor, roles=(Role.CUSTOMER,))
        expected = 403
    elif identity == "deleted":
        del store.data[actor.id]
        expected = 401
    path = "/v1/admin/users/sensitive-invalid-uuid/roles"
    if method != "get":
        path += "/sensitive-invalid-role"
    response = getattr(client, method)(path, headers=h)
    assert response.status_code == expected
    assert set(response.json()) == {"code", "message", "correlationId"}
    assert response.headers["X-Correlation-ID"] == response.json()["correlationId"]
    assert "sensitive-" not in response.text + capsys.readouterr().out


def test_http_crud_jwt_me_audit_and_contract(api, capsys):
    client, store, actor, target, tokens = api
    h = headers(tokens, actor)
    path = f"/v1/admin/users/{target.id}/roles"
    hasher = PBKDF2PasswordHasher()
    store.digest = hasher.hash("synthetic-password")
    login_service = Login(store.work, hasher, tokens)
    client.app.dependency_overrides[get_login] = lambda: login_service
    body = {"email": target.email, "password": "synthetic-password"}
    old_token = client.post("/v1/auth/login", json=body).json()["accessToken"]
    original_claims = jwt.decode(old_token, options={"verify_signature": False})
    assert client.get(path, headers=h).json() == {
        "userId": str(target.id),
        "roles": ["CUSTOMER"],
    }
    for _ in range(2):
        r = client.put(path + "/EVENT_OWNER", headers=h)
        assert r.status_code == 200
        assert r.json() == {
            "userId": str(target.id),
            "roles": ["CUSTOMER", "EVENT_OWNER"],
        }
    assert client.delete(path + "/ADMIN", headers=h).status_code == 200
    assert client.delete(path + "/EVENT_OWNER", headers=h).json()["roles"] == [
        "CUSTOMER"
    ]
    assert (
        client.delete(path + "/CUSTOMER", headers=h).json()["code"]
        == "USER_REQUIRES_ROLE"
    )
    assert (
        client.delete(f"/v1/admin/users/{actor.id}/roles/ADMIN", headers=h).json()[
            "code"
        ]
        == "LAST_ADMIN_REQUIRED"
    )
    assert client.put(path + "/ADMIN", headers=h).status_code == 200
    new_token = client.post("/v1/auth/login", json=body).json()["accessToken"]
    assert tokens.verify(new_token).roles == {Role.ADMIN, Role.CUSTOMER}
    assert jwt.decode(old_token, options={"verify_signature": False}) == original_claims
    assert client.get(
        "/v1/users/me", headers={"Authorization": "Bearer " + old_token}
    ).json()["roles"] == ["ADMIN", "CUSTOMER"]
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {e["result"] for e in events} >= {"READ", "APPLIED", "NO_CHANGE", "CONFLICT"}
    for event in events:
        assert set(event) == {
            "timestamp",
            "actorId",
            "actorType",
            "targetUserId",
            "action",
            "role",
            "result",
            "correlationId",
            "operationId",
        }
        assert event["correlationId"] == "b7-api"


@pytest.mark.parametrize("failure", ["write", "commit", "close"])
def test_http_failed_mutation_and_unknown_audit(api, failure, capsys):
    client, store, actor, target, tokens = api
    store.failure = failure
    r = client.put(
        f"/v1/admin/users/{target.id}/roles/EVENT_OWNER", headers=headers(tokens, actor)
    )
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL_ERROR"
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    audit = [r for r in records if "result" in r]
    assert audit[-1]["result"] == ("ERROR" if failure == "write" else "UNKNOWN")
    assert store.events.count("assign") == 1


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_http_missing_target_and_database_error(api, method):
    client, store, actor, target, tokens = api
    h = headers(tokens, actor)
    path = f"/v1/admin/users/{uuid4()}/roles" + ("/ADMIN" if method != "get" else "")
    assert getattr(client, method)(path, headers=h).status_code == 404
    store.failure = "read"
    response = getattr(client, method)(path, headers=h)
    assert response.status_code == 500 and response.json()["code"] == "INTERNAL_ERROR"


def test_generated_admin_openapi_matches_shapes(api):
    client, _, _, _, _ = api
    spec = client.get("/openapi.json").json()
    for path, methods in (
        ("/v1/admin/users/{userId}/roles", ("get",)),
        ("/v1/admin/users/{userId}/roles/{role}", ("put", "delete")),
    ):
        for method in methods:
            op = spec["paths"][path][method]
            assert op["security"] == [{"bearerAuth": []}]
            assert "requestBody" not in op
            assert {"200", "401", "403", "404", "422", "500"} <= set(op["responses"])
            if method == "delete":
                assert "409" in op["responses"]
            assert (
                next(p for p in op["parameters"] if p["name"] == "userId")["schema"][
                    "format"
                ]
                == "uuid"
            )
    model = spec["components"]["schemas"]["UserRoles"]
    assert model["additionalProperties"] is False
    assert model["properties"]["roles"]["uniqueItems"] is True
    assert model["properties"]["roles"]["minItems"] == 1
