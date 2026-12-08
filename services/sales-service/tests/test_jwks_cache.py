import io
import json
import ssl
import urllib.request
from time import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.exceptions import PyJWKClientConnectionError

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import (
    JWKSClient,
    JWTVerifier,
    _get_cached_jwk_client,
    _TrustedKeySet,
    clear_jwks_cache,
)


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def clean_cache():
    clear_jwks_cache()
    yield
    clear_jwks_cache()


def settings(ttl=300):
    return Settings(
        jwt_jwks_url="https://identity.test/jwks",
        jwt_jwks_cache_ttl_seconds=ttl,
    )


def token(key, kid="sales-key"):
    now = int(time())
    return jwt.encode(
        {
            "iss": "ticketera-identity",
            "aud": "ticketera-internal",
            "sub": "event-service",
            "roles": ["SERVICE"],
            "iat": now,
            "exp": now + 120,
        },
        key,
        algorithm="RS256",
        headers={"kid": kid},
    )


def jwks(key):
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return {"keys": [dict(public, kid="sales-key", alg="RS256", use="sig")]}


def test_cached_key_survives_jwks_outage(key, monkeypatch):
    monkeypatch.setattr(_TrustedKeySet, "fetch_data", lambda self: jwks(key))
    verifier = JWTVerifier(settings())
    bearer = token(key)
    assert verifier.verify(bearer, expected_audience="ticketera-internal")

    def unavailable(self):
        raise PyJWKClientConnectionError("jwks unavailable")

    monkeypatch.setattr(_TrustedKeySet, "fetch_data", unavailable)
    principal = verifier.verify(bearer, expected_audience="ticketera-internal")
    assert principal.subject == "event-service"


def test_empty_jwks_is_infrastructure_failure(key, monkeypatch):
    monkeypatch.setattr(_TrustedKeySet, "fetch_data", lambda self: {"keys": []})
    with pytest.raises(AppError) as exc:
        JWKSClient(settings()).get_signing_key(token(key))
    assert exc.value.status_code == 503
    assert exc.value.code == "AUTH_UNAVAILABLE"


def test_zero_cache_ttl_is_configuration_failure():
    with pytest.raises(AppError) as exc:
        JWKSClient(settings(ttl=0)).get_signing_key("not-a-jwt")
    assert exc.value.status_code == 503
    assert exc.value.code == "AUTH_UNAVAILABLE"


def test_jwks_transport_disables_env_proxies_and_redirects(key, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid")
    seen = {}
    payload = jwks(key)

    class FakeOpener:
        def open(self, request, timeout):
            seen["url"] = request.full_url
            seen["timeout"] = timeout
            return io.BytesIO(json.dumps(payload).encode())

    def build_opener(*handlers):
        seen["handlers"] = handlers
        return FakeOpener()

    monkeypatch.setattr(
        "app.infrastructure.auth.jwt.urllib.request.build_opener", build_opener
    )
    client = _get_cached_jwk_client("https://identity.test/jwks", 300, 3.0)

    assert client.fetch_data() == payload
    assert seen["url"] == "https://identity.test/jwks"
    assert seen["timeout"] == 3.0

    handlers = seen["handlers"]
    proxy = next(h for h in handlers if isinstance(h, urllib.request.ProxyHandler))
    assert proxy.proxies == {}

    redirect = next(
        h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler)
    )
    assert redirect.redirect_request(None, None, None, None, None, None) is None

    https = next(h for h in handlers if isinstance(h, urllib.request.HTTPSHandler))
    assert https._context.verify_mode == ssl.CERT_REQUIRED
    assert https._context.check_hostname is True
