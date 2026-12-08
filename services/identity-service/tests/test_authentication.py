"""Real RSA/PBKDF2, memory persistence; no PostgreSQL or network."""

import importlib.util
import json
import logging
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from time import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.auth import get_tokens, require_roles
from app.api.routes.authentication import get_login, get_profile
from app.application.auth import Credentials, GetProfile, InvalidCredentialsError, Login
from app.application.errors import PersistenceError
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import LOGGER
from app.domain.user import Role, User
from app.infrastructure.passwords import PBKDF2PasswordHasher
from app.infrastructure.tokens import InvalidTokenError, TokenService
from app.main import create_app


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Authentication tests must be offline")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)


@pytest.fixture(scope="module")
def keys():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    public.pop("key_ops", None)
    public.update(kid="b5-test", use="sig", alg="RS256")
    return private, pem, {"keys": [public]}


@pytest.fixture
def tokens(keys):
    return TokenService(keys[1], keys[2], "b5-test")


@pytest.fixture
def user():
    return User(
        id=uuid4(),
        email="person@example.com",
        display_name="Current profile",
        roles=(Role.CUSTOMER,),
        created_at=datetime.now(UTC),
    )


class MemoryWork:
    def __init__(self, user, digest):
        self.user, self.digest = user, digest
        self.fail = None
        self.closed = False

    def __call__(self):
        return self

    def __enter__(self):
        self.users = self
        return self

    def __exit__(self, *args):
        self.closed = True
        if self.fail == "close":
            raise PersistenceError()

    def get_credentials(self, email):
        if self.fail == "read":
            raise PersistenceError()
        return Credentials(self.user, self.digest) if self.user else None

    def get_by_id(self, user_id):
        assert self.user is None or self.user.id == user_id
        return self.user


def claims(user):
    now = int(time())
    return dict(
        iss="ticketera-identity",
        aud="ticketera-api",
        sub=str(user.id),
        roles=["CUSTOMER"],
        iat=now,
        exp=now + 900,
    )


def sign(keys, payload, **headers):
    return jwt.encode(
        payload, keys[0], algorithm="RS256", headers={"kid": "b5-test", **headers}
    )


def test_real_login_and_dummy_verification(tokens, user):
    hasher = PBKDF2PasswordHasher()
    digest = hasher.hash("correct-password")
    work = MemoryWork(user, digest)
    spy = Mock(wraps=hasher)
    service = Login(work, spy, tokens)
    token = service.execute("PERSON@EXAMPLE.COM", "correct-password")
    assert work.closed
    assert tokens.verify(token).user_id == user.id
    assert spy.verify.call_args.args == ("correct-password", digest)
    with pytest.raises(InvalidCredentialsError):
        service.execute(user.email, "wrong")
    work.user = None
    with pytest.raises(InvalidCredentialsError):
        service.execute(user.email, "")
    assert spy.verify.call_count == 3
    assert spy.verify.call_args.args[1].startswith("pbkdf2_sha256$600000$")
    assert spy.verify.call_args.args[1] != digest


@pytest.mark.parametrize("failure", ["read", "close", "verify"])
def test_failure_never_issues(tokens, user, failure):
    work = MemoryWork(user, "digest")
    hasher = Mock(hash=lambda _: "dummy", verify=Mock(return_value=True))
    issuer = Mock()
    service = Login(work, hasher, issuer)
    work.fail = failure
    if failure == "verify":
        hasher.verify.side_effect = RuntimeError("private")
    with pytest.raises((PersistenceError, RuntimeError)):
        service.execute(user.email, "secret")
    issuer.issue.assert_not_called()


def test_minimal_real_signed_token(tokens, user, keys):
    token = tokens.issue(user)
    decoded = jwt.decode(
        token,
        keys[0].public_key(),
        algorithms=["RS256"],
        issuer="ticketera-identity",
        audience="ticketera-api",
    )
    assert set(decoded) == {"iss", "aud", "sub", "roles", "iat", "exp"}
    assert decoded["exp"] - decoded["iat"] == 900
    assert jwt.get_unverified_header(token)["kid"] == "b5-test"
    assert tokens.verify(token).roles == {Role.CUSTOMER}


@pytest.mark.parametrize(
    "field,value",
    [
        ("iss", "other"),
        ("aud", "other"),
        ("aud", ["ticketera-api"]),
        ("exp", 1),
        ("exp", True),
        ("exp", "9999999999"),
        ("iat", "future"),
        ("iat", False),
        ("sub", "not-uuid"),
        ("sub", "12345678123412341234123456789ABC"),
        ("roles", []),
        ("roles", ["ROOT"]),
        ("roles", "ADMIN"),
        ("roles", [None]),
    ],
)
def test_invalid_claims(tokens, keys, user, field, value):
    payload = claims(user)
    if value == "future":
        value = int(time()) + 120
    payload[field] = value
    with pytest.raises(InvalidTokenError):
        tokens.verify(sign(keys, payload))


@pytest.mark.parametrize("field", ["iss", "aud", "sub", "iat", "exp", "roles"])
def test_missing_claims(tokens, keys, user, field):
    payload = claims(user)
    del payload[field]
    with pytest.raises(InvalidTokenError):
        tokens.verify(sign(keys, payload))


@pytest.mark.parametrize(
    "header",
    [
        {"kid": "unknown"},
        {"kid": ""},
        {"jku": "https://evil.test"},
        {"jwk": {}},
        {"x5u": "https://evil.test"},
        {"crit": ["custom"]},
    ],
)
def test_untrusted_headers(tokens, keys, user, header):
    with pytest.raises(InvalidTokenError):
        tokens.verify(sign(keys, claims(user), **header))


def test_signature_algorithm_and_leeway(tokens, keys, user):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    invalid = [
        "broken",
        jwt.encode(claims(user), other, algorithm="RS256", headers={"kid": "b5-test"}),
        jwt.encode(
            claims(user), "secret" * 8, algorithm="HS256", headers={"kid": "b5-test"}
        ),
        jwt.encode(claims(user), "", algorithm="none"),
    ]
    for token in invalid:
        with pytest.raises(InvalidTokenError):
            tokens.verify(token)
    payload = claims(user)
    payload.update(iat=int(time()) - 900, exp=int(time()) - 10)
    assert tokens.verify(sign(keys, payload)).user_id == user.id
    payload["exp"] = int(time()) - 60
    with pytest.raises(InvalidTokenError):
        tokens.verify(sign(keys, payload))


def test_key_configuration_rotation_and_public_only(keys, tokens, user, tmp_path):
    assert set(tokens.jwks()["keys"][0]) == {"kty", "kid", "use", "alg", "n", "e"}
    copy = tokens.jwks()
    copy["keys"][0]["kid"] = "changed"
    assert tokens.jwks()["keys"][0]["kid"] == "b5-test"
    second = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(second.public_key()))
    public.pop("key_ops", None)
    public.update(kid="new", alg="RS256", use="sig")
    pem = second.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    rotated = TokenService(pem, {"keys": keys[2]["keys"] + [public]}, "new")
    assert rotated.verify(tokens.issue(user)).user_id == user.id
    assert rotated.verify(rotated.issue(user)).user_id == user.id
    for material, jwks, kid in [
        (keys[1], {"keys": [public]}, "new"),
        (keys[1], keys[2], "absent"),
        (keys[1], {"keys": [dict(keys[2]["keys"][0], d="private")]}, "b5-test"),
        (keys[1], {"keys": keys[2]["keys"] * 2}, "b5-test"),
        (b"invalid-private-pem", keys[2], "b5-test"),
    ]:
        with pytest.raises(ValueError, match="Invalid JWT key configuration"):
            TokenService(material, jwks, kid)
    private_path, jwks_path = tmp_path / "key.pem", tmp_path / "jwks.json"
    private_path.write_bytes(keys[1])
    jwks_path.write_text(json.dumps(keys[2]))
    settings = Settings(
        jwt_private_key_path=str(private_path),
        jwt_jwks_path=str(jwks_path),
        jwt_active_kid="b5-test",
    )
    assert (
        TokenService.from_settings(settings).verify(tokens.issue(user)).user_id
        == user.id
    )


@pytest.fixture
def api(tokens, user):
    app = create_app(Settings(environment="test"))
    hasher = PBKDF2PasswordHasher()
    work = MemoryWork(user, hasher.hash("correct-password"))
    service = Login(work, hasher, tokens)
    app.dependency_overrides[get_tokens] = lambda: tokens
    app.dependency_overrides[get_login] = lambda: service
    app.dependency_overrides[get_profile] = lambda: GetProfile(work)
    with TestClient(app) as client:
        yield app, client, work


def test_api_login_profile_jwks_contract(api, tokens, user):
    app, client, work = api
    response = client.post(
        "/v1/auth/login",
        json={"email": "PERSON@example.com", "password": "correct-password"},
    )
    assert response.status_code == 200
    assert set(response.json()) == {"accessToken", "tokenType", "expiresIn"}
    assert response.json()["tokenType"] == "Bearer"
    token = response.json()["accessToken"]
    headers = {"Authorization": "Bearer " + token}
    profile = client.get("/v1/users/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["displayName"] == "Current profile"
    work.user = User(
        id=user.id,
        email=user.email,
        display_name="Updated",
        roles=(Role.ADMIN,),
        created_at=user.created_at,
    )
    assert client.get("/v1/users/me", headers=headers).json()["roles"] == ["ADMIN"]
    work.user = None
    assert client.get("/v1/users/me", headers=headers).status_code == 401
    assert client.get("/.well-known/jwks.json").json() == tokens.jwks()
    spec = app.openapi()
    assert spec["paths"]["/v1/users/me"]["get"]["security"] == [{"bearerAuth": []}]
    assert spec["paths"]["/v1/auth/login"]["post"]["operationId"] == "login"
    assert (
        "minLength"
        not in spec["components"]["schemas"]["LoginRequest"]["properties"]["password"]
    )
    assert (
        "maxLength"
        not in spec["components"]["schemas"]["LoginRequest"]["properties"]["password"]
    )


def test_api_uniform_errors_sanitized_logs(api, user):
    _, client, work = api
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = Capture()
    LOGGER.addHandler(handler)
    try:
        bad = client.post(
            "/v1/auth/login",
            json={"email": user.email, "password": "private-wrong"},
            headers={"X-Correlation-ID": "b5-correlation"},
        )
        work.user = None
        missing = client.post(
            "/v1/auth/login",
            json={"email": user.email, "password": "private-wrong"},
            headers={"X-Correlation-ID": "b5-correlation"},
        )
        assert bad.status_code == missing.status_code == 401
        assert bad.json() == missing.json()
        assert bad.json()["correlationId"] == "b5-correlation"
        for password in ("", "x", "x" * 129):
            assert (
                client.post(
                    "/v1/auth/login", json={"email": user.email, "password": password}
                ).status_code
                == 401
            )
        assert (
            client.post(
                "/v1/auth/login", json={"email": "invalid", "password": "private-wrong"}
            ).status_code
            == 422
        )
        for auth in (None, "Basic private", "Bearer broken"):
            response = client.get(
                "/v1/users/me", headers={"Authorization": auth} if auth else {}
            )
            assert response.status_code == 401
        assert "private-wrong" not in bad.text + missing.text + "".join(records)
        assert work.digest not in bad.text + missing.text + "".join(records)
        assert "BEGIN PRIVATE KEY" not in "".join(records)
    finally:
        LOGGER.removeHandler(handler)


@pytest.mark.parametrize("role", list(Role))
def test_role_authorization_no_hierarchy(api, keys, user, role):
    app, client, _ = api

    # Test-only routes exercise reusable dependencies, never production endpoints.
    @app.get("/test-owner", dependencies=[Depends(require_roles(Role.EVENT_OWNER))])
    def owner():
        return {"ok": True}

    payload = claims(user)
    payload["roles"] = [role.value]
    response = client.get(
        "/test-owner", headers={"Authorization": "Bearer " + sign(keys, payload)}
    )
    assert response.status_code == (200 if role == Role.EVENT_OWNER else 403)
    assert client.get("/test-owner").status_code == 401


def test_event_existing_verifier_offline(tokens, user):
    # Load the unmodified source under an isolated name; its Settings annotation
    # is postponed, and its AppError dependency has the same constructor.
    path = Path(__file__).parents[2] / "event-service/app/infrastructure/auth/jwt.py"
    spec = importlib.util.spec_from_file_location("event_jwt_b5_compat", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        public = jwt.PyJWK.from_dict(tokens.jwks()["keys"][0])
        settings = SimpleNamespace(
            jwt_algorithms=("RS256",),
            jwt_issuer="ticketera-identity",
            jwt_user_audience="ticketera-api",
        )
        verifier = module.JWTVerifier(
            settings, jwks_client=SimpleNamespace(get_signing_key=lambda token: public)
        )
        principal = verifier.verify(
            tokens.issue(user), expected_audience="ticketera-api"
        )
        assert principal.user_id == user.id
        assert principal.roles == {"CUSTOMER"}
        with pytest.raises(AppError):
            verifier.verify(tokens.issue(user), expected_audience="ticketera-internal")
    finally:
        del sys.modules[spec.name]


def test_missing_kid_and_small_rsa_rejected(tokens, keys, user):
    token = jwt.encode(claims(user), keys[0], algorithm="RS256")
    with pytest.raises(InvalidTokenError):
        tokens.verify(token)
    weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    pem = weak.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    with pytest.raises(ValueError, match="Invalid JWT key configuration"):
        TokenService(pem, keys[2], "b5-test")


def test_login_worker_does_not_block_health(api):
    app, client, _ = api
    entered, release = Event(), Event()

    class SlowLogin:
        def execute(self, *args):
            entered.set()
            assert release.wait(10)
            raise InvalidCredentialsError()

    app.dependency_overrides[get_login] = lambda: SlowLogin()
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(
            client.post,
            "/v1/auth/login",
            json={"email": "person@example.com", "password": "x"},
        )
        try:
            assert entered.wait(10)
            assert client.get("/health").status_code == 200
        finally:
            release.set()
        assert pending.result().status_code == 401


def test_tokens_absent_from_logs_and_failure_responses(api, tokens, user):
    _, client, work = api
    token = tokens.issue(user)
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = Capture()
    LOGGER.addHandler(handler)
    try:
        work.user = None
        response = client.get(
            "/v1/users/me", headers={"Authorization": "Bearer " + token}
        )
        assert response.status_code == 401
        assert token not in response.text + "".join(records)
        work.fail = "read"
        response = client.post(
            "/v1/auth/login",
            json={"email": user.email, "password": "private-request-password"},
        )
        assert response.status_code == 500
        assert "private-request-password" not in response.text + "".join(records)
        assert work.digest not in response.text + "".join(records)
    finally:
        LOGGER.removeHandler(handler)


@pytest.mark.parametrize(
    "roles",
    [
        ["CUSTOMER", "CUSTOMER"],
        ["ADMIN", "CUSTOMER", "ADMIN"],
        ["CUSTOMER", "UNKNOWN"],
        [],
        [1],
        [True],
        [None],
        [["ADMIN"]],
        [{"role": "ADMIN"}],
        "ADMIN",
        {"role": "ADMIN"},
        None,
    ],
)
def test_strict_roles_real_rs256(tokens, keys, user, roles):
    payload = claims(user)
    payload["roles"] = roles
    with pytest.raises(InvalidTokenError):
        tokens.verify(sign(keys, payload))


@pytest.mark.parametrize(
    "roles",
    [
        (Role.ADMIN,),
        (Role.EVENT_OWNER,),
        (Role.CUSTOMER,),
        (Role.ADMIN, Role.EVENT_OWNER),
        (Role.CUSTOMER, Role.ADMIN),
        (Role.EVENT_OWNER, Role.CUSTOMER),
        tuple(Role),
    ],
)
def test_valid_role_combinations_real_rs256(tokens, user, roles):
    principal = tokens.verify(tokens.issue(replace(user, roles=roles)))
    assert principal.roles == frozenset(roles)


@pytest.mark.parametrize(
    "bits,exponent,invalid_part",
    [
        (1024, 65537, "private"),
        (2048, 3, "private"),
        (1024, 65537, "public"),
        (2048, 3, "public"),
    ],
)
def test_rsa_size_and_exponent_rejected(keys, bits, exponent, invalid_part):
    invalid = rsa.generate_private_key(public_exponent=exponent, key_size=bits)
    pem = invalid.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(invalid.public_key()))
    public.pop("key_ops", None)
    public.update(kid="invalid", use="sig", alg="RS256")
    # Public failures use a valid matching active pair plus invalid overlap key.
    # This independently exercises the trusted/public-key validation path.
    material = pem if invalid_part == "private" else keys[1]
    jwks = (
        keys[2] if invalid_part == "private" else {"keys": keys[2]["keys"] + [public]}
    )
    with pytest.raises(ValueError, match="^Invalid JWT key configuration$") as caught:
        TokenService(material, jwks, "b5-test")
    assert "BEGIN" not in str(caught.value)
    assert public["n"] not in str(caught.value)


@pytest.mark.parametrize("authorization", [None, "Basic absent", "Bearer", "Bearer "])
def test_me_without_bearer_needs_no_jwt_configuration(monkeypatch, authorization):
    settings = Settings(
        environment="test",
        jwt_private_key_path=None,
        jwt_jwks_path=None,
        jwt_active_kid=None,
    )
    app = create_app(settings)

    def forbidden():
        pytest.fail("Missing Bearer must be rejected before loading keys or DB")

    monkeypatch.setattr(app.state.auth_runtime, "tokens", forbidden)
    monkeypatch.setattr(app.state.database, "unit_of_work", forbidden)
    with TestClient(app) as client:
        response = client.get(
            "/v1/users/me",
            headers=(
                {"Authorization": authorization} if authorization is not None else {}
            ),
        )
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"
        assert response.json()["correlationId"] == response.headers["X-Correlation-ID"]


@pytest.mark.parametrize(
    "ttl,leeway",
    [
        (0, 0),
        (-1, 0),
        (901, 30),
        (900, -1),
        (900, 31),
        (30, 30),
        (1, 1),
        (True, 0),
        (900, False),
        (900.0, 30),
        (900, 0.5),
        ("900.0", "30"),
        ("900", "invalid"),
    ],
)
def test_invalid_timing_configuration(keys, ttl, leeway):
    with pytest.raises(ValidationError):
        Settings(jwt_ttl_seconds=ttl, jwt_leeway_seconds=leeway)
    with pytest.raises(ValueError, match="Invalid JWT timing configuration"):
        TokenService(
            keys[1], keys[2], "b5-test", ttl_seconds=ttl, leeway_seconds=leeway
        )


@pytest.mark.parametrize("ttl,leeway", [(900, 30), (300, 10), (1, 0)])
def test_configured_timing_http_and_signed_claims(
    keys, user, monkeypatch, tmp_path, ttl, leeway
):
    monkeypatch.setenv("IDENTITY_SERVICE_JWT_TTL_SECONDS", str(ttl))
    monkeypatch.setenv("IDENTITY_SERVICE_JWT_LEEWAY_SECONDS", str(leeway))
    pem_path, jwks_path = tmp_path / "key.pem", tmp_path / "jwks.json"
    pem_path.write_bytes(keys[1])
    jwks_path.write_text(json.dumps(keys[2]))
    settings = Settings(
        environment="test",
        jwt_private_key_path=str(pem_path),
        jwt_jwks_path=str(jwks_path),
        jwt_active_kid="b5-test",
    )
    assert settings.jwt_ttl_seconds == ttl
    assert settings.jwt_leeway_seconds == leeway
    # Fixed clock makes 1-second TTL deterministic even on a slow filesystem.
    import app.infrastructure.tokens as token_module

    now = int(time())
    monkeypatch.setattr(token_module, "time", lambda: now)
    tokens = TokenService.from_settings(settings)
    hasher = PBKDF2PasswordHasher()
    work = MemoryWork(user, hasher.hash("correct-password"))
    app = create_app(settings)
    monkeypatch.setattr(app.state.auth_runtime, "_unit_of_work", work)
    with TestClient(app) as client:
        response = client.post(
            "/v1/auth/login", json={"email": user.email, "password": "correct-password"}
        )
    assert response.status_code == 200
    payload = jwt.decode(
        response.json()["accessToken"],
        keys[0].public_key(),
        algorithms=["RS256"],
        audience="ticketera-api",
        issuer="ticketera-identity",
        options={"verify_exp": False},
    )
    assert payload["iat"] == now
    assert payload["exp"] - payload["iat"] == response.json()["expiresIn"] == ttl
    # A fixed expired timestamp tests the configured verification tolerance.
    payload = claims(user)
    payload.update(iat=int(time()) - 900, exp=int(time()) - 5)
    if leeway >= 10:
        assert tokens.verify(sign(keys, payload)).user_id == user.id
    else:
        with pytest.raises(InvalidTokenError):
            tokens.verify(sign(keys, payload))


def test_timing_defaults():
    settings = Settings(_env_file=None)
    assert settings.jwt_ttl_seconds == 900
    assert settings.jwt_leeway_seconds == 30
