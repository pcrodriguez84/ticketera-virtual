"""B7 real PostgreSQL + TCP HTTP + operator CLI; inspected disposable B6 only.

The observer resets ADMIN assignments in this synthetic database between cases,
preserving CUSTOMER. This fixture preparation is not administrative API evidence.
No Docker client, JWT private key, dependency overrides or PostgreSQL doubles.
"""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app.application.administration import AuditContext, RoleAdministration
from app.application.errors import PersistenceError
from app.domain.user import Role
from app.infrastructure.db.models import UserModel, UserRoleModel
from app.infrastructure.db.unit_of_work import SQLAlchemyUnitOfWork
from app.infrastructure.diagnostics import project_record
from app.infrastructure.tokens import Principal
from integration.compose_runtime import (
    APPLICATION,
    TESTING,
    connection_url,
    document,
    engine,
)
from integration.diagnostic_support import (
    CliResult,
    IntegrationFailure,
    require_application_rejection,
    require_cli,
)
from integration.persistence_cases import persistence_runtime as persistence_runtime

BASE = "http://identity:8001"


def cli(target, credentials=None):
    credentials = credentials or document(TESTING / "bootstrap.json")
    env = dict(os.environ)
    env["IDENTITY_SERVICE_BOOTSTRAP_DATABASE_URL"] = connection_url(
        credentials
    ).render_as_string(hide_password=False)
    env["IDENTITY_SERVICE_BOOTSTRAP_OPERATOR_ID"] = document(
        TESTING / "bootstrap.json"
    )["operator_id"]
    try:
        result = subprocess.run(
            [sys.executable, "-m", "app.cli.bootstrap_admin", str(target)],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        # TimeoutExpired retains env/output; never format or forward it.
        raise IntegrationFailure("CLI_TIMEOUT") from None
    if credentials["password"] in result.stdout + result.stderr:
        raise IntegrationFailure("CLI_SENSITIVE_OUTPUT")
    diagnostics = []
    for line in result.stderr.splitlines():
        try:
            record = project_record(json.loads(line))
        except (ValueError, TypeError):
            continue
        if record is not None:
            diagnostics.append(record)
    try:
        records = [json.loads(line) for line in result.stdout.splitlines()]
        code = records[-1]["code"]
        if type(code) is not str or code not in {
            "APPLIED",
            "NO_CHANGE",
            "BOOTSTRAP_ALREADY_INITIALIZED",
            "USER_NOT_FOUND",
            "VALIDATION_ERROR",
            "INTERNAL_ERROR",
        }:
            raise ValueError()
    except (ValueError, TypeError, KeyError, IndexError):
        raise IntegrationFailure("CLI_OUTPUT", diagnostics=diagnostics) from None
    return CliResult(result.returncode, code, records[:-1], diagnostics)


def register(client):
    password = f"synthetic-b7-{uuid4().hex}"
    response = client.post(
        "/v1/auth/register",
        json={
            "email": f"b7-{uuid4().hex}@example.com",
            "password": password,
            "displayName": "B7 synthetic",
        },
    )
    assert response.status_code == 201
    assert response.json()["roles"] == ["CUSTOMER"]
    return response.json(), password


def login(client, account):
    profile, password = account
    response = client.post(
        "/v1/auth/login", json={"email": profile["email"], "password": password}
    )
    assert response.status_code == 200
    return response.json()["accessToken"]


def auth(token):
    return {"Authorization": "Bearer " + token, "X-Correlation-ID": "b7-real"}


def path(profile, role=None):
    return f"/v1/admin/users/{profile['id']}/roles" + (f"/{role}" if role else "")


@pytest.fixture
def clean_admins(persistence_runtime):
    # This account can manipulate synthetic fixture data only inside this run.
    # Restore at least CUSTOMER before removing baseline/previous-test ADMIN.
    with persistence_runtime.session_factory() as session:
        session.execute(
            sa.text("""
            INSERT INTO identity.user_roles(user_id, role)
            SELECT user_id, 'CUSTOMER' FROM identity.user_roles WHERE role='ADMIN'
            ON CONFLICT (user_id, role) DO NOTHING
        """)
        )
        session.execute(sa.delete(UserRoleModel).where(UserRoleModel.role == "ADMIN"))
        session.commit()
    with httpx.Client(base_url=BASE, timeout=30, trust_env=False) as client:
        yield client


@pytest.fixture
def administrator(clean_admins):
    account = register(clean_admins)
    require_cli(cli(account[0]["id"]), 0, "APPLIED", "fixture.administrator")
    return clean_admins, account, login(clean_admins, account)


def test_bootstrap_real_first_repeat_reject_missing_and_invalid(clean_admins):
    first, second = register(clean_admins), register(clean_admins)
    require_cli(cli("invalid"), 1, "VALIDATION_ERROR", "bootstrap.invalid_target")
    require_cli(cli(uuid4()), 1, "USER_NOT_FOUND", "bootstrap.missing_target")
    result = require_cli(cli(first[0]["id"]), 0, "APPLIED", "bootstrap.initial")
    assert result[2][0]["actorType"] == "OPERATOR"
    assert result[2][0]["result"] == "APPLIED"
    require_cli(cli(first[0]["id"]), 0, "NO_CHANGE", "bootstrap.repeat")
    require_cli(
        cli(second[0]["id"]),
        1,
        "BOOTSTRAP_ALREADY_INITIALIZED",
        "bootstrap.second_target",
    )


def test_bootstrap_concurrent_real(clean_admins):
    accounts = [register(clean_admins), register(clean_admins)]
    barrier = Barrier(2)

    def run(index):
        barrier.wait(timeout=10)
        result = cli(accounts[index][0]["id"])
        if result[:2] not in ((0, "APPLIED"), (1, "BOOTSTRAP_ALREADY_INITIALIZED")):
            require_cli(result, 0, "APPLIED", "bootstrap.concurrent")
        return result.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, range(2))) == [
            "APPLIED",
            "BOOTSTRAP_ALREADY_INITIALIZED",
        ]


def test_bootstrap_rejects_application_account(clean_admins):
    # Independent positive control: no login/JWT dependency for this ACL case.
    known = register(clean_admins)
    require_cli(cli(known[0]["id"]), 0, "APPLIED", "bootstrap.initial")
    account = register(clean_admins)
    require_application_rejection(
        cli(account[0]["id"], document(APPLICATION / "credentials.json"))
    )


def test_role_http_identity_jwt_and_precedence(administrator, persistence_runtime):
    client, admin, token = administrator
    target = register(client)
    old = login(client, target)
    claims_before = jwt.decode(old, options={"verify_signature": False})
    with persistence_runtime.session_factory() as session:
        before = session.execute(
            sa.select(UserModel.__table__).where(UserModel.id == UUID(target[0]["id"]))
        ).one()
    h = auth(token)
    assert client.get(path(target[0]), headers=h).json()["roles"] == ["CUSTOMER"]
    for _ in range(2):
        response = client.put(path(target[0], "EVENT_OWNER"), headers=h)
        assert response.status_code == 200 and response.json()["roles"] == [
            "CUSTOMER",
            "EVENT_OWNER",
        ]
    assert client.delete(path(target[0], "ADMIN"), headers=h).status_code == 200
    assert client.delete(path(target[0], "EVENT_OWNER"), headers=h).status_code == 200
    assert (
        client.delete(path(target[0], "CUSTOMER"), headers=h).json()["code"]
        == "USER_REQUIRES_ROLE"
    )
    assert (
        client.delete(path(admin[0], "ADMIN"), headers=h).json()["code"]
        == "LAST_ADMIN_REQUIRED"
    )
    assert client.put(path(target[0], "ADMIN"), headers=h).status_code == 200
    assert client.get(path(admin[0]), headers=auth(old)).status_code == 403
    new = login(client, target)
    jwk = client.get("/.well-known/jwks.json").json()["keys"][0]
    claims = jwt.decode(
        new,
        jwt.PyJWK.from_dict(jwk).key,
        algorithms=["RS256"],
        issuer="ticketera-identity",
        audience="ticketera-api",
    )
    assert claims["roles"] == ["ADMIN", "CUSTOMER"]
    assert jwt.decode(old, options={"verify_signature": False}) == claims_before
    assert client.get("/v1/users/me", headers=auth(old)).json()["roles"] == [
        "ADMIN",
        "CUSTOMER",
    ]
    assert client.delete(path(target[0], "ADMIN"), headers=h).status_code == 200
    assert client.get(path(admin[0]), headers=auth(new)).status_code == 403
    assert client.put(path(target[0], "EVENT_OWNER"), headers=h).status_code == 200
    owner_token = login(client, target)
    assert client.get(path(admin[0]), headers=auth(owner_token)).status_code == 403
    invalid = "/v1/admin/users/bad-uuid/roles/bad-role"
    assert client.put(invalid).status_code == 401
    assert client.put(invalid, headers=auth(old)).status_code == 403
    assert client.put(invalid, headers=h).status_code == 422
    assert client.get(f"/v1/admin/users/{uuid4()}/roles", headers=h).status_code == 404
    with persistence_runtime.session_factory() as session:
        after = session.execute(
            sa.select(UserModel.__table__).where(UserModel.id == UUID(target[0]["id"]))
        ).one()
    assert before == after


def test_real_both_invariants_prioritize_last_admin(administrator):
    client, admin, token = administrator
    h = auth(token)
    assert client.delete(path(admin[0], "CUSTOMER"), headers=h).status_code == 200
    response = client.delete(path(admin[0], "ADMIN"), headers=h)
    assert response.status_code == 409
    assert response.json()["code"] == "LAST_ADMIN_REQUIRED"


@pytest.mark.parametrize("scenario", ["duplicate", "last-role", "cross", "self"])
def test_http_concurrency_real(administrator, persistence_runtime, scenario):
    client, first, first_token = administrator
    second = register(client)
    assert (
        client.put(path(second[0], "ADMIN"), headers=auth(first_token)).status_code
        == 200
    )
    second_token = login(client, second)
    target = register(client)
    if scenario == "last-role":
        assert (
            client.put(
                path(target[0], "EVENT_OWNER"), headers=auth(first_token)
            ).status_code
            == 200
        )
    barrier = Barrier(2)

    def run(index):
        token = (first_token, second_token)[index]
        if scenario == "duplicate":
            url, method = path(target[0], "ADMIN"), "put"
        elif scenario == "last-role":
            url, method = path(target[0], ("CUSTOMER", "EVENT_OWNER")[index]), "delete"
        else:
            targets = (second, first) if scenario == "cross" else (first, second)
            url, method = path(targets[index][0], "ADMIN"), "delete"
        barrier.wait(timeout=10)
        with httpx.Client(base_url=BASE, timeout=30, trust_env=False) as c:
            response = getattr(c, method)(url, headers=auth(token))
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(run, range(2)))
    assert results == (
        [200, 200]
        if scenario == "duplicate"
        else [200, 403]
        if scenario == "cross"
        else [200, 409]
    )
    with persistence_runtime.session_factory() as session:
        assert (
            session.execute(
                sa.select(sa.func.count())
                .select_from(UserRoleModel)
                .where(UserRoleModel.role == "ADMIN")
            ).scalar_one()
            >= 1
        )
        if scenario == "duplicate":
            assert (
                session.execute(
                    sa.select(sa.func.count())
                    .select_from(UserRoleModel)
                    .where(
                        UserRoleModel.user_id == UUID(target[0]["id"]),
                        UserRoleModel.role == "ADMIN",
                    )
                ).scalar_one()
                == 1
            )


def test_real_role_write_failure_rolls_back(administrator, persistence_runtime):
    client, account, token = administrator
    target = register(client)
    app_engine = engine(document(APPLICATION / "credentials.json"))
    events = []

    def invalid_role(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO identity.user_roles"):
            parameters = {**parameters, "role": "INVALID_ROLE"}
        return statement, parameters

    event.listen(app_engine, "before_cursor_execute", invalid_role, retval=True)
    try:

        def factory():
            return SQLAlchemyUnitOfWork(sessionmaker(bind=app_engine))

        principal = Principal(
            UUID(account[0]["id"]), frozenset({Role.ADMIN, Role.CUSTOMER})
        )
        sink = type("Audit", (), {"emit": lambda self, e: events.append(e)})()
        with pytest.raises(PersistenceError):
            RoleAdministration(factory, sink).execute(
                principal,
                target[0]["id"],
                "EVENT_OWNER",
                "ROLE_ASSIGN",
                AuditContext(principal.user_id, "USER", "b7-rollback"),
            )
        assert events[-1].result == "ERROR"
        with persistence_runtime.session_factory() as session:
            roles = (
                session.execute(
                    sa.select(UserRoleModel.role).where(
                        UserRoleModel.user_id == UUID(target[0]["id"])
                    )
                )
                .scalars()
                .all()
            )
        assert roles == ["CUSTOMER"]
    finally:
        app_engine.dispose()
