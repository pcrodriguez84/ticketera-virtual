"""Real TCP HTTP to Uvicorn and real PostgreSQL. No dependency overrides."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import selectinload

from app.infrastructure.db.models import UserModel, UserRoleModel
from app.infrastructure.passwords import PBKDF2PasswordHasher
from integration.compose_runtime import (
    APPLICATION,
    connection_url,
    document,
    engine,
    validate_application_privileges,
    validate_catalog,
)
from integration.persistence_cases import persistence_runtime as persistence_runtime

BASE = "http://identity:8001"


@contextmanager
def _checked_cleanup(dispose, verify):
    """Preserve the primary failure; independently attempt both safe cleanups."""
    primary = None
    try:
        yield
    except BaseException as error:
        primary = error
        raise
    finally:
        first = None
        for stage, cleanup in (("DISPOSE", dispose), ("DECOY_VERIFY", verify)):
            try:
                cleanup()
            except BaseException as error:
                if first is None:
                    first = error
                # Fixed metadata only, including when formatting/output fails.
                try:
                    sys.stderr.write(
                        json.dumps(
                            {
                                "code": "R04_CLEANUP_FAILURE",
                                "stage": stage,
                                "primary_failed": primary is not None,
                            }
                        )
                        + "\n"
                    )
                    sys.stderr.flush()
                except BaseException:
                    pass
        if primary is None and first is not None:
            raise first


def decoy_snapshot(session):
    """Read-only observer; these are local B6 fixtures, never external services."""
    objects = session.execute(
        sa.text("""
        SELECT n.nspname, c.relname, c.oid, c.relkind, c.relowner,
               c.relacl::text, a.attname,
               pg_catalog.format_type(a.atttypid, a.atttypmod), a.attnotnull
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
        WHERE n.nspname IN ('events', 'sales')
          AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY n.nspname, c.relname, a.attnum
        """)
    ).all()
    data = []
    for schema in ("events", "sales"):
        # Fixed fixture identifiers only; no user-controlled SQL identifiers.
        for table, order in (("probe", "id"), ("alembic_version", "version_num")):
            rows = session.execute(
                sa.text(f"SELECT * FROM {schema}.{table} ORDER BY {order}")
            ).all()
            data.append((schema, table, tuple(map(tuple, rows))))
    return tuple(map(tuple, objects)), tuple(data)


def test_application_sql_permissions_and_decoy_isolation(persistence_runtime):
    with persistence_runtime.session_factory() as observer:
        before = decoy_snapshot(observer)
    app_engine = engine(document(APPLICATION / "credentials.json"))
    user_id = uuid4()

    def verify():
        with persistence_runtime.session_factory() as observer:
            if decoy_snapshot(observer) != before:
                raise AssertionError("Disposable decoy state changed")

    with _checked_cleanup(app_engine.dispose, verify):
        # Prove allowed INSERT/SELECT with the actual application account, not
        # the more privileged observer. Roll back synthetic data on completion.
        with app_engine.connect() as conn, conn.begin():
            conn.execute(
                sa.insert(UserModel).values(
                    id=user_id,
                    email=f"permissions-{user_id.hex}@example.com",
                    display_name="Permissions",
                    password_hash="synthetic-permission-hash",
                    created_at=sa.func.now(),
                )
            )
            conn.execute(
                sa.insert(UserRoleModel).values(user_id=user_id, role="CUSTOMER")
            )
            assert (
                conn.execute(
                    sa.select(UserModel.id).where(UserModel.id == user_id)
                ).scalar_one()
                == user_id
            )
            assert (
                conn.execute(
                    sa.select(UserRoleModel.role).where(
                        UserRoleModel.user_id == user_id
                    )
                ).scalar_one()
                == "CUSTOMER"
            )
            # B7 deliberately permits DELETE only on role assignments.
            removed = conn.execute(
                sa.delete(UserRoleModel).where(UserRoleModel.user_id == user_id)
            )
            assert removed.rowcount == 1
            conn.rollback()

        denied = [
            "UPDATE identity.users SET display_name = display_name WHERE false",
            "DELETE FROM identity.users WHERE false",
            "UPDATE identity.user_roles SET role = role WHERE false",
            "TRUNCATE identity.users, identity.user_roles",
            "CREATE TABLE identity.b6_forbidden (id integer)",
        ]
        for schema in ("events", "sales"):
            denied.extend(
                [
                    f"SELECT * FROM {schema}.probe",
                    f"INSERT INTO {schema}.probe VALUES (1, 'synthetic-denied')",
                    f"UPDATE {schema}.probe SET payload = 'synthetic-denied'",
                    f"DELETE FROM {schema}.probe",
                    f"SELECT * FROM {schema}.alembic_version",
                    f"CREATE TABLE {schema}.b6_forbidden (id integer)",
                ]
            )
        for statement in denied:
            # Always roll back, even if a forbidden statement unexpectedly works.
            # A fresh transaction prevents one rejection poisoning the next case.
            with app_engine.connect() as conn:
                transaction = conn.begin()
                try:
                    with pytest.raises(DBAPIError) as error:
                        conn.execute(sa.text(statement))
                    assert error.value.orig.sqlstate == "42501"
                finally:
                    transaction.rollback()


@pytest.fixture
def http():
    with httpx.Client(base_url=BASE, timeout=30, trust_env=False) as client:
        yield client


def test_catalog_permissions_and_real_constraints(persistence_runtime):
    app_engine = engine(document(APPLICATION / "credentials.json"))
    try:
        with app_engine.connect() as conn:
            validate_application_privileges(conn)
            expected_db = connection_url(
                document(APPLICATION / "credentials.json")
            ).database
            assert (
                conn.execute(sa.text("SELECT current_database()")).scalar_one()
                == expected_db
            )
    finally:
        app_engine.dispose()
    with persistence_runtime.session_factory() as session:
        validate_catalog(session.connection())
        columns = sa.inspect(session.connection()).get_columns(
            "users", schema="identity"
        )
        fields = {column["name"]: column for column in columns}
        assert isinstance(fields["id"]["type"], sa.UUID)
        assert isinstance(fields["created_at"]["type"], sa.DateTime)
        assert fields["created_at"]["type"].timezone
        assert fields["display_name"]["type"].length == 120
        assert fields["email"]["type"].collation == "C"
        # Savepoints exercise constraints without leaving poisoned transactions.
        row = dict(
            id=uuid4(),
            email=f"constraint-{uuid4().hex}@example.com",
            display_name="Valid",
            password_hash="synthetic-constraint-hash",
            created_at=sa.func.now(),
        )
        session.execute(sa.insert(UserModel).values(**row))
        cases = [
            (sa.insert(UserModel).values(**row), "23505"),
            (sa.insert(UserModel).values(**{**row, "id": uuid4()}), "23505"),
            (
                sa.insert(UserRoleModel).values(user_id=uuid4(), role="CUSTOMER"),
                "23503",
            ),
            (sa.insert(UserRoleModel).values(user_id=row["id"], role="ROOT"), "23514"),
            (
                sa.insert(UserModel).values(**{**row, "id": uuid4(), "email": None}),
                "23502",
            ),
            (
                sa.insert(UserModel).values(
                    **{
                        **row,
                        "id": uuid4(),
                        "email": f"length-{uuid4().hex}@example.com",
                        "display_name": "",
                    }
                ),
                "23514",
            ),
        ]
        for statement, state in cases:
            with pytest.raises(IntegrityError) as error, session.begin_nested():
                session.execute(statement)
            assert error.value.orig.sqlstate == state
        session.rollback()


def test_http_end_to_end(http, persistence_runtime):
    correlation = f"b6-{uuid4().hex}"
    headers = {"X-Correlation-ID": correlation}
    health = http.get("/health", headers=headers)
    assert health.status_code == 200 and health.json() == {"status": "ok"}
    assert health.headers["X-Correlation-ID"] == correlation
    email = f"e2e-{uuid4().hex}@example.com"
    password = f"synthetic-{uuid4().hex}"
    body = {
        "email": " " + email.upper() + " ",
        "password": password,
        "displayName": "B6 HTTP",
    }
    registered = http.post("/v1/auth/register", json=body, headers=headers)
    assert registered.status_code == 201
    profile = registered.json()
    assert profile["email"] == email and profile["roles"] == ["CUSTOMER"]
    assert set(profile) == {"id", "email", "displayName", "roles", "createdAt"}
    assert password not in registered.text
    user_id = UUID(profile["id"])
    with persistence_runtime.session_factory() as session:
        stored = session.get(
            UserModel, user_id, options=[selectinload(UserModel.roles)]
        )
        digest = stored.password_hash
        assert stored.email == email
        assert [r.role for r in stored.roles] == ["CUSTOMER"]
        assert digest != password and PBKDF2PasswordHasher().verify(password, digest)
    duplicate = http.post("/v1/auth/register", json=body, headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.json()["correlationId"] == correlation
    for login_email in (email, f"absent-{uuid4().hex}@example.com"):
        response = http.post(
            "/v1/auth/login",
            json={"email": login_email, "password": "synthetic-wrong"},
            headers=headers,
        )
        assert response.status_code == 401
        if login_email == email:
            failure = response.json()
        else:
            assert response.json() == failure
        assert password not in response.text and digest not in response.text
    logged = http.post(
        "/v1/auth/login",
        json={"email": email.upper(), "password": password},
        headers=headers,
    )
    assert logged.status_code == 200
    assert set(logged.json()) == {"accessToken", "tokenType", "expiresIn"}
    assert logged.json()["tokenType"] == "Bearer"
    token = logged.json()["accessToken"]
    jwks = http.get("/.well-known/jwks.json")
    assert jwks.status_code == 200
    public = jwks.json()["keys"]
    assert public
    for entry in public:
        assert set(entry) == {"kty", "kid", "use", "alg", "n", "e"}
        assert (entry["kty"], entry["use"], entry["alg"]) == ("RSA", "sig", "RS256")
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "RS256"
    entry = next(entry for entry in public if entry["kid"] == header["kid"])
    key = jwt.PyJWK.from_dict(entry).key
    assert key.key_size >= 2048 and key.public_numbers().e == 65537
    claims = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        issuer="ticketera-identity",
        audience="ticketera-api",
        options={"require": ["iat", "exp", "sub", "roles"]},
    )
    assert set(claims) == {"iss", "aud", "sub", "roles", "iat", "exp"}
    assert claims["sub"] == str(user_id) and claims["roles"] == ["CUSTOMER"]
    assert claims["exp"] - claims["iat"] == logged.json()["expiresIn"] == 900
    bearer = {**headers, "Authorization": f"Bearer {token}"}
    me = http.get("/v1/users/me", headers=bearer)
    assert me.status_code == 200 and me.json() == profile
    with persistence_runtime.session_factory() as session:
        session.execute(
            sa.update(UserModel)
            .where(UserModel.id == user_id)
            .values(display_name="Updated through PostgreSQL")
        )
        session.commit()
    assert (
        http.get("/v1/users/me", headers=bearer).json()["displayName"]
        == "Updated through PostgreSQL"
    )
    for auth in ({}, {"Authorization": "Bearer invalid"}):
        denied = http.get("/v1/users/me", headers={**headers, **auth})
        assert denied.status_code == 401
        assert denied.json()["correlationId"] == correlation
        assert all(secret not in denied.text for secret in (password, digest, token))
    invalid = http.post(
        "/v1/auth/register", json={**body, "roles": ["ADMIN"]}, headers=headers
    )
    assert invalid.status_code == 422
    assert password not in invalid.text and digest not in invalid.text


def test_http_concurrent_normalized_email(http, persistence_runtime):
    email = f"race-http-{uuid4().hex}@example.com"
    barrier = Barrier(2)

    def create(index):
        barrier.wait(timeout=10)
        # Separate clients ensure separate actual HTTP requests/connections.
        with httpx.Client(base_url=BASE, timeout=30, trust_env=False) as client:
            return client.post(
                "/v1/auth/register",
                json={
                    "email": email.upper() if index else email,
                    "password": "synthetic-race-password",
                    "displayName": "Race",
                },
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(create, range(2))) == [201, 409]
    with persistence_runtime.session_factory() as session:
        users = (
            session.execute(sa.select(UserModel).where(UserModel.email == email))
            .scalars()
            .all()
        )
        assert len(users) == 1
        roles = (
            session.execute(
                sa.select(UserRoleModel).where(UserRoleModel.user_id == users[0].id)
            )
            .scalars()
            .all()
        )
        assert len(roles) == 1 and roles[0].role == "CUSTOMER"
