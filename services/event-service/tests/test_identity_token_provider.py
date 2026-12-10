import json
import runpy
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Barrier, Thread
from time import time
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier, clear_jwks_cache
from app.infrastructure.auth.service_token_provider import IdentityTokenProvider
from app.infrastructure.sales.readiness_http_client import HttpSalesReadinessClient


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def setup(key, monkeypatch):
    clear_jwks_cache()
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    monkeypatch.setattr(
        "app.infrastructure.auth.jwt._TrustedKeySet.fetch_data",
        lambda self: {"keys": [dict(public, kid="k", alg="RS256", use="sig")]},
    )
    settings = Settings(
        identity_base_url="https://id.test",
        jwt_jwks_url="https://id.test/jwks",
        internal_client_secret="fixture-only",
    )
    now = int(time())

    def envelope(ttl=120, **overrides):
        claims = dict(
            iss=settings.jwt_issuer,
            aud="ticketera-internal",
            sub="event-service",
            roles=["SERVICE"],
            iat=now,
            exp=now + ttl,
        )
        claims.update(overrides)
        token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k"})
        return dict(accessToken=token, tokenType="Bearer", expiresIn=ttl)

    clients = []

    def make(handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        clients.append(client)
        return IdentityTokenProvider(settings, client, JWTVerifier(settings))

    yield make, envelope, now
    for client in clients:
        client.close()
    clear_jwks_cache()


def test_acquisition_cache_and_renewal_boundary(setup):
    make, envelope, now = setup
    calls = []

    def identity(request):
        calls.append(request)
        return httpx.Response(200, json=envelope(60 if len(calls) == 1 else 120))

    provider = make(identity)
    provider.clock = lambda: now
    first = provider.get_token("a")
    provider.clock = lambda: now + 29
    assert provider.get_token("b") is first
    provider.clock = lambda: now + 30
    second = provider.get_token("c")
    assert second.expires_at == now + 120
    assert [r.headers["X-Correlation-ID"] for r in calls] == ["a", "c"]
    for r in calls:
        assert r.method == "POST" and r.url.path == "/internal/v1/auth/service-token"
        assert json.loads(r.content) == {
            "clientId": "event-service",
            "clientSecret": "fixture-only",
        }
        assert "authorization" not in r.headers
        assert r.extensions["timeout"]["read"] == 3
    assert second.bearer not in repr(second)
    assert "fixture-only" not in repr(provider.settings)


@pytest.mark.parametrize("status", [401, 403, 422, 503, 307, "timeout", "json"])
def test_emission_errors_are_sanitized(setup, status, caplog):
    make, _, _ = setup
    calls = []

    def identity(request):
        calls.append(request.url)
        if status == "timeout":
            raise httpx.ReadTimeout("fixture-only")
        return httpx.Response(
            200 if status == "json" else status,
            text="fixture-only",
            headers={"location": "https://other.test"},
        )

    with pytest.raises(AppError) as err:
        make(identity).get_token("c")
    assert err.value.status_code == 503 and err.value.code == "SERVICE_AUTH_UNAVAILABLE"
    assert len(calls) == 1
    assert "fixture-only" not in err.value.message + caplog.text
    assert err.value.__context__ is None


@pytest.mark.parametrize(
    "change",
    [
        "tokenType",
        "claims",
        "signature",
        "aud",
        "iss",
        "roles",
        "ttl",
        "short",
        "iat",
        "expired",
        "malformed",
    ],
)
def test_invalid_identity_response_fails_closed(setup, change):
    make, envelope, now = setup
    body = envelope()
    if change == "tokenType":
        body["tokenType"] = "Basic"
    elif change == "claims":
        body = envelope(sub="sales-service")
    elif change == "aud":
        body = envelope(aud=["ticketera-internal", "ticketera-api"])
    elif change == "iss":
        body = envelope(iss="wrong")
    elif change == "roles":
        body = envelope(roles=["ADMIN"])
    elif change == "ttl":
        body["expiresIn"] = 119
    elif change == "short":
        body = envelope(30)
    elif change == "iat":
        body = envelope(iat=str(now))
    elif change == "expired":
        body = envelope(iat=now - 130, exp=now - 10)
    elif change == "signature":
        parts = body["accessToken"].split(".")
        parts[-1] = "AA"
        body["accessToken"] = ".".join(parts)
    else:
        del body["accessToken"]
    with pytest.raises(AppError, match="Service authentication unavailable"):
        make(lambda r: httpx.Response(200, json=body)).get_token("c")


@pytest.mark.parametrize("success", [True, False])
def test_overlapping_requests_share_result(setup, monkeypatch, success):
    make, envelope, _ = setup
    # Four followers must have joined the same flight before Identity replies.
    joined = Barrier(5, timeout=4)
    calls = []

    class ObservedFlight(Future):
        def result(self, timeout=None):
            if not self.done():
                joined.wait()
            return super().result(timeout)

    monkeypatch.setattr(
        "app.infrastructure.auth.service_token_provider.Future", ObservedFlight
    )

    def identity(request):
        calls.append(request)
        joined.wait()
        return httpx.Response(200 if success else 503, json=envelope())

    provider = make(identity)
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [pool.submit(provider.get_token, "c") for _ in range(5)]
        for job in jobs:
            if success:
                assert job.result(timeout=6) is jobs[0].result()
            else:
                with pytest.raises(AppError):
                    job.result(timeout=6)
    assert len(calls) == 1


def test_demo_requires_tls_before_emission(setup):
    make, _, _ = setup
    provider = make(lambda _: pytest.fail("credentials sent over HTTP"))
    provider.settings.environment = "demo"
    provider.settings.identity_base_url = "http://id.test"
    with pytest.raises(AppError) as err:
        provider.get_token("c")
    assert err.value.status_code == 503


def test_late_401_reuses_concurrent_renewal(setup, monkeypatch):
    make, envelope, now = setup
    issued, sent = [], []
    current = [now]

    def identity(request):
        body = envelope(60 if not issued else 120)
        issued.append(body["accessToken"])
        return httpx.Response(200, json=body)

    provider = make(identity)
    provider.clock = lambda: current[0]
    monkeypatch.setattr(
        "app.infrastructure.sales.readiness_http_client.time", provider.clock
    )
    event_id = uuid4()

    def sales(request):
        sent.append(request.headers["authorization"])
        if len(sent) == 1:
            current[0] = now + 31
            provider.get_token("another-request")
            current[0] = now + 61
            return httpx.Response(401)
        return httpx.Response(200, json={"eventId": str(event_id), "ready": True})

    client = HttpSalesReadinessClient(
        provider.settings, provider, httpx.MockTransport(sales)
    )
    assert client.get_inventory_readiness(event_id, correlation_id="late").ready
    assert len(issued) == 2
    assert sent == [f"Bearer {token}" for token in issued]


def test_failed_renewal_does_not_return_old_bearer(setup):
    make, envelope, now = setup
    responses = iter([httpx.Response(200, json=envelope(60)), httpx.Response(401)])
    provider = make(lambda r: next(responses))
    provider.get_token("first")
    provider.clock = lambda: now + 30
    with pytest.raises(AppError) as err:
        provider.get_token("renew")
    assert err.value.code == "SERVICE_AUTH_UNAVAILABLE"


def test_es7_protocol_over_loopback(monkeypatch):
    """Real HTTP/JWKS on loopback, both remote applications are ES7 doubles."""
    root = Path(__file__).resolve().parents[1] / "integration"

    @contextmanager
    def mock_server(name):
        handler = runpy.run_path(str(root / name / "server.py"))["Handler"]
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()

    monkeypatch.setenv("JWKS_MOCK_EVENT_SECRET", "local-fixture")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with ExitStack() as stack:
        identity = stack.enter_context(mock_server("jwks-mock"))
        jwks = identity + "/.well-known/jwks.json"
        monkeypatch.setenv("SALES_MOCK_JWKS_URL", jwks)
        sales = stack.enter_context(mock_server("sales-mock"))
        cfg = Settings(
            identity_base_url=identity,
            jwt_jwks_url=jwks,
            sales_base_url=sales,
            internal_client_secret="local-fixture",
            jwt_issuer="ticketera-integration",
            environment="test",
            allow_insecure_internal_http=True,
        )
        http = stack.enter_context(httpx.Client(trust_env=False))
        provider = IdentityTokenProvider(cfg, http, JWTVerifier(cfg))
        readiness = HttpSalesReadinessClient(cfg, provider)
        assert readiness.get_inventory_readiness(
            uuid4(), correlation_id="es7-test"
        ).ready
