"""P1 internal service token issuance: real RSA, no PostgreSQL or network."""

import json
import logging
import re
import socket
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import MAX_INTERNAL_TOKEN_TTL, Settings
from app.core.logging import LOGGER
from app.domain.user import Role, User
from app.infrastructure.tokens import InvalidTokenError, TokenService
from app.main import create_app

PATH = "/internal/v1/auth/service-token"
CLIENTS = {
    "event-service": {"clientSecret": "event-local-secret"},
    "sales-service": {"clientSecret": "sales-local-secret"},
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Service token tests must be offline")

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
    public.update(kid="p1-test", use="sig", alg="RS256")
    return private, pem, {"keys": [public]}


@pytest.fixture
def settings_factory(tmp_path, keys):
    def make(clients=None, ttl=MAX_INTERNAL_TOKEN_TTL, with_keys=True):
        private_path = tmp_path / "private.pem"
        jwks_path = tmp_path / "jwks.json"
        if with_keys:
            private_path.write_bytes(keys[1])
            jwks_path.write_text(json.dumps(keys[2]))
        return Settings(
            environment="test",
            jwt_private_key_path=str(private_path) if with_keys else None,
            jwt_jwks_path=str(jwks_path) if with_keys else None,
            jwt_active_kid="p1-test" if with_keys else None,
            internal_clients=CLIENTS if clients is None else clients,
            internal_token_ttl_seconds=ttl,
        )

    return make


def issue(settings, body):
    with TestClient(create_app(settings)) as client:
        return client.post(PATH, json=body)


def decode(token, keys):
    return jwt.decode(
        token,
        keys[0].public_key(),
        algorithms=["RS256"],
        issuer="ticketera-identity",
        audience="ticketera-internal",
        options={"verify_exp": False},
    )


def user_token(keys):
    user = User(
        id=uuid4(),
        email="service@example.com",
        display_name="Service caller",
        roles=(Role.CUSTOMER,),
        created_at=datetime.now(UTC),
    )
    return TokenService(keys[1], keys[2], "p1-test").issue(user)


def test_valid_service_token_has_internal_claims(keys, settings_factory):
    body = {
        "clientId": "event-service",
        "clientSecret": "event-local-secret",
    }
    response = issue(settings_factory(), body)

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"accessToken", "tokenType", "expiresIn"}
    assert payload["tokenType"] == "Bearer"
    assert payload["expiresIn"] == MAX_INTERNAL_TOKEN_TTL

    token = payload["accessToken"]
    assert jwt.get_unverified_header(token)["kid"] == "p1-test"
    claims = decode(token, keys)
    assert set(claims) == {"iss", "aud", "sub", "roles", "iat", "exp"}
    assert claims["iss"] == "ticketera-identity"
    assert claims["aud"] == "ticketera-internal"
    assert claims["sub"] == "event-service"
    assert claims["roles"] == ["SERVICE"]
    assert claims["exp"] - claims["iat"] == payload["expiresIn"]


@pytest.mark.parametrize("ttl", [1, 30, MAX_INTERNAL_TOKEN_TTL])
def test_configured_internal_ttl_is_coherent(keys, settings_factory, ttl):
    response = issue(
        settings_factory(ttl=ttl),
        {"clientId": "event-service", "clientSecret": "event-local-secret"},
    )

    assert response.status_code == 200
    body = response.json()
    claims = decode(body["accessToken"], keys)
    assert body["expiresIn"] == ttl
    assert claims["exp"] - claims["iat"] == ttl


def test_correlation_id_is_preserved(settings_factory):
    settings = settings_factory()
    with TestClient(create_app(settings)) as client:
        response = client.post(
            PATH,
            json={"clientId": "event-service", "clientSecret": "event-local-secret"},
            headers={"X-Correlation-ID": "p1-correlation"},
        )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "p1-correlation"


@pytest.mark.parametrize(
    "body",
    [
        {"clientId": "event-service", "clientSecret": "wrong-secret"},
        {"clientId": "sales-service", "clientSecret": "event-local-secret"},
        {"clientId": "unknown-service", "clientSecret": "event-local-secret"},
    ],
)
def test_invalid_service_credentials_return_401(settings_factory, body):
    response = issue(settings_factory(), body)

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert "accessToken" not in response.json()


def test_disabled_client_with_wrong_secret_returns_401(settings_factory):
    clients = {
        "sales-service": {"clientSecret": "sales-local-secret", "enabled": False}
    }
    response = issue(
        settings_factory(clients=clients),
        {"clientId": "sales-service", "clientSecret": "wrong-secret"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert "accessToken" not in response.json()


@pytest.mark.parametrize("sales_enabled", [True, False])
def test_shared_secret_disables_internal_issuance(settings_factory, sales_enabled):
    shared = "shared-fixture-only"
    clients = {
        "event-service": {"clientSecret": shared},
        "sales-service": {"clientSecret": shared, "enabled": sales_enabled},
    }
    with TestClient(create_app(settings_factory(clients=clients))) as client:
        for client_id in clients:
            response = client.post(
                PATH, json={"clientId": client_id, "clientSecret": shared}
            )
            assert response.status_code == 503
            assert response.json()["code"] == "SERVICE_TOKEN_UNAVAILABLE"
            assert "accessToken" not in response.json()
            assert shared not in response.text


def test_disabled_client_returns_403(settings_factory):
    clients = {
        "event-service": {"clientSecret": "event-local-secret"},
        "sales-service": {"clientSecret": "sales-local-secret", "enabled": False},
    }
    response = issue(
        settings_factory(clients=clients),
        {"clientId": "sales-service", "clientSecret": "sales-local-secret"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert "accessToken" not in response.json()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"clientId": "event-service"},
        {"clientSecret": "event-local-secret"},
        {"clientId": "", "clientSecret": "event-local-secret"},
        {"clientId": "event-service", "clientSecret": ""},
        {"clientId": "event-service", "clientSecret": None},
        {"clientId": 1, "clientSecret": "event-local-secret"},
        {
            "clientId": "event-service",
            "clientSecret": "event-local-secret",
            "extra": True,
        },
    ],
)
def test_invalid_service_token_request_returns_422(settings_factory, body):
    response = issue(settings_factory(), body)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "clients",
    [
        {},
        {"event-service": {"clientSecret": ""}},
        {"event-service": {"clientSecret": "<replace-me>"}},
        {"event-service": {"clientSecret": "change-me"}},
    ],
)
def test_missing_or_placeholder_client_config_returns_503(settings_factory, clients):
    response = issue(
        settings_factory(clients=clients),
        {"clientId": "event-service", "clientSecret": "event-local-secret"},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_TOKEN_UNAVAILABLE"
    assert "accessToken" not in response.json()


def test_missing_key_config_returns_503(settings_factory):
    response = issue(
        settings_factory(with_keys=False),
        {"clientId": "event-service", "clientSecret": "event-local-secret"},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_TOKEN_UNAVAILABLE"
    assert "accessToken" not in response.json()


def test_user_bearer_is_not_a_credential(keys, settings_factory):
    headers = {"Authorization": f"Bearer {user_token(keys)}"}
    with TestClient(create_app(settings_factory())) as client:
        missing_credentials = client.post(PATH, json={}, headers=headers)
        wrong_secret = client.post(
            PATH,
            json={"clientId": "event-service", "clientSecret": "wrong-secret"},
            headers=headers,
        )

    assert missing_credentials.status_code == 422
    assert wrong_secret.status_code == 401


def test_secrets_are_not_exposed_in_response_or_logs(settings_factory):
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = Capture()
    LOGGER.addHandler(handler)
    try:
        response = issue(
            settings_factory(),
            {"clientId": "event-service", "clientSecret": "wrong-private-secret"},
        )
    finally:
        LOGGER.removeHandler(handler)

    assert response.status_code == 401
    exposed = response.text + "\n".join(records)
    assert "wrong-private-secret" not in exposed
    assert "event-local-secret" not in exposed


def test_service_role_stays_out_of_user_domain_and_tokens(keys):
    assert "SERVICE" not in {role.value for role in Role}
    claims = jwt.decode(
        user_token(keys),
        keys[0].public_key(),
        algorithms=["RS256"],
        issuer="ticketera-identity",
        audience="ticketera-api",
        options={"verify_exp": False},
    )
    assert claims["roles"] == ["CUSTOMER"]


def test_internal_token_is_not_a_user_token(keys):
    tokens = TokenService(keys[1], keys[2], "p1-test")

    with pytest.raises(InvalidTokenError):
        tokens.verify(tokens.issue_service("event-service"))


def test_invalid_client_config_does_not_expose_secrets(monkeypatch):
    clients = {"event-service": {"enabled": True, "note": "private-config-secret"}}
    monkeypatch.setenv("IDENTITY_SERVICE_INTERNAL_CLIENTS", json.dumps(clients))

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert "private-config-secret" not in str(error.value)


def test_internal_clients_accept_environment_json(monkeypatch):
    clients = {
        "event-service": {"clientSecret": "event-local-secret"},
        "sales-service": {"clientSecret": "sales-local-secret", "enabled": False},
    }
    monkeypatch.setenv("IDENTITY_SERVICE_INTERNAL_CLIENTS", json.dumps(clients))
    settings = Settings(_env_file=None)

    event = settings.internal_clients["event-service"]
    sales = settings.internal_clients["sales-service"]
    assert event.client_secret.get_secret_value() == "event-local-secret"
    assert event.enabled is True
    assert sales.enabled is False


@pytest.mark.parametrize("value", [0, -1, 121, True, 120.0, "121", "1.0"])
def test_invalid_internal_ttl_is_rejected(keys, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, internal_token_ttl_seconds=value)
    with pytest.raises(ValueError):
        TokenService(keys[1], keys[2], "p1-test", internal_ttl_seconds=value)


def test_env_example_has_no_real_service_secrets():
    text = (Path(__file__).resolve().parents[1] / "env.example").read_text()

    assert "IDENTITY_SERVICE_INTERNAL_TOKEN_TTL_SECONDS=120" in text
    for secret in re.findall(r'"clientSecret"\s*:\s*"([^"]*)"', text):
        assert secret == ""
