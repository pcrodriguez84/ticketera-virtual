import json
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Barrier, Thread
from time import time
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.auth.jwt import JWTVerifier, _TrustedKeySet, clear_jwks_cache
from app.infrastructure.auth.service_token_provider import IdentityTokenProvider
from app.infrastructure.events.http_client import HttpEventCatalogClient


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def setup(key, monkeypatch):
    clear_jwks_cache()
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    monkeypatch.setattr(
        _TrustedKeySet,
        "fetch_data",
        lambda self: {"keys": [dict(public, kid="k", alg="RS256", use="sig")]},
    )
    settings = Settings(
        environment="test",
        allow_insecure_internal_http=True,
        identity_base_url="https://id.test",
        event_service_base_url="http://event.test",
        jwt_jwks_url="https://id.test/jwks",
        internal_client_secret="fixture-only",
    )
    now = int(time())

    def envelope(ttl=120, **overrides):
        claims = dict(
            iss=settings.jwt_issuer,
            aud="ticketera-internal",
            sub="sales-service",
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


def event_payload(event_id):
    now = datetime.now(UTC)
    return {
        "id": str(event_id),
        "ownerId": str(uuid4()),
        "status": "PUBLISHED",
        "version": 2,
        "startsAt": now.isoformat(),
        "endsAt": (now + timedelta(hours=2)).isoformat(),
    }


def test_acquisition_cache_and_renewal_boundary(setup):
    make, envelope, now = setup
    calls = []

    def identity(request):
        calls.append(request)
        return httpx.Response(200, json=envelope(60 if len(calls) == 1 else 120))

    provider = make(identity)
    provider._clock = lambda: now
    first = provider.get_token("a")
    provider._clock = lambda: now + 29
    assert provider.get_token("b") is first
    provider._clock = lambda: now + 30
    second = provider.get_token("c")

    assert second.expires_at == now + 120
    assert [r.headers["X-Correlation-ID"] for r in calls] == ["a", "c"]
    for request in calls:
        assert request.method == "POST"
        assert request.url.path == "/internal/v1/auth/service-token"
        assert json.loads(request.content) == {
            "clientId": "sales-service",
            "clientSecret": "fixture-only",
        }
        assert "authorization" not in request.headers
        assert request.extensions["timeout"]["read"] == 3
    assert second.bearer not in repr(second)


@pytest.mark.parametrize("status", [401, 403, 422, 503, 307, "timeout", "json"])
def test_emission_errors_are_sanitized(setup, status, caplog):
    make, _, _ = setup
    caplog.set_level("DEBUG")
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

    assert err.value.status_code == 503
    assert err.value.code == "EVENT_SERVICE_UNAVAILABLE"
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
        body = envelope(sub="event-service")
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

    with pytest.raises(AppError) as err:
        make(lambda _: httpx.Response(200, json=body)).get_token("c")
    assert err.value.code == "EVENT_SERVICE_UNAVAILABLE"


@pytest.mark.parametrize("secret", [None, "", "<replace-me>", "change-me"])
def test_missing_or_placeholder_secret_fails_before_http(setup, secret):
    make, _, _ = setup
    provider = make(lambda _: pytest.fail("credential must not be sent"))
    provider._settings.internal_client_secret = secret

    with pytest.raises(AppError) as err:
        provider.get_token("c")
    assert err.value.code == "EVENT_SERVICE_UNAVAILABLE"


@pytest.mark.parametrize("success", [True, False])
def test_overlapping_requests_share_result(setup, monkeypatch, success):
    make, envelope, _ = setup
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


def test_failure_is_not_cached_indefinitely(setup):
    make, envelope, _ = setup
    responses = iter([httpx.Response(503), httpx.Response(200, json=envelope())])
    provider = make(lambda _: next(responses))

    with pytest.raises(AppError):
        provider.get_token("first")
    assert provider.get_token("second").expires_at > int(time())


def test_demo_requires_tls_before_emission(setup):
    make, _, _ = setup
    provider = make(lambda _: pytest.fail("credentials sent over HTTP"))
    provider._settings.environment = "demo"
    provider._settings.allow_insecure_internal_http = True
    provider._settings.identity_base_url = "http://id.test"

    with pytest.raises(AppError) as err:
        provider.get_token("c")
    assert err.value.status_code == 503


def test_late_401_reuses_concurrent_renewal(setup):
    make, envelope, now = setup
    issued, sent = [], []
    current = [now]

    def identity(request):
        body = envelope(60 if not issued else 120)
        issued.append(body["accessToken"])
        return httpx.Response(200, json=body)

    provider = make(identity)
    provider._clock = lambda: current[0]
    event_id = uuid4()

    def event(request):
        sent.append(request.headers["authorization"])
        if len(sent) == 1:
            current[0] = now + 31
            provider.get_token("another-request")
            current[0] = now + 61
            return httpx.Response(401)
        return httpx.Response(200, json=event_payload(event_id))

    client = HttpEventCatalogClient(
        provider._settings,
        provider,
        httpx.MockTransport(event),
        clock=provider._clock,
    )
    assert client.get_event(event_id, correlation_id="late").id == event_id
    assert len(issued) == 2
    assert sent == [f"Bearer {token}" for token in issued]


def test_failed_renewal_does_not_return_old_bearer(setup):
    make, envelope, now = setup
    responses = iter([httpx.Response(200, json=envelope(60)), httpx.Response(401)])
    provider = make(lambda _: next(responses))
    provider.get_token("first")
    provider._clock = lambda: now + 30

    with pytest.raises(AppError) as err:
        provider.get_token("renew")
    assert err.value.code == "EVENT_SERVICE_UNAVAILABLE"


@contextmanager
def loopback_server(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_identity_and_event_protocol_over_loopback(key, monkeypatch):
    """Real loopback HTTP/JWKS; remote applications are test doubles."""
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwks = {"keys": [dict(public, kid="k", alg="RS256", use="sig")]}
    event_id = uuid4()
    seen = {}

    def write_json(handler, payload, status=200):
        body = json.dumps(payload).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    class IdentityHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            write_json(self, jwks)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length))
            assert body == {
                "clientId": "sales-service",
                "clientSecret": "local-fixture",
            }
            now = int(time())
            bearer = jwt.encode(
                {
                    "iss": "ticketera-identity",
                    "aud": "ticketera-internal",
                    "sub": "sales-service",
                    "roles": ["SERVICE"],
                    "iat": now,
                    "exp": now + 120,
                },
                key,
                algorithm="RS256",
                headers={"kid": "k"},
            )
            seen["token"] = bearer
            write_json(
                self,
                {"accessToken": bearer, "tokenType": "Bearer", "expiresIn": 120},
            )

    class EventHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen["correlation"] = self.headers["X-Correlation-ID"]
            authorization = self.headers.get("Authorization", "")
            assert authorization == f"Bearer {seen['token']}"
            claims = jwt.decode(
                seen["token"],
                key.public_key(),
                algorithms=["RS256"],
                issuer="ticketera-identity",
                audience="ticketera-internal",
            )
            assert claims["sub"] == "sales-service"
            assert claims["roles"] == ["SERVICE"]
            write_json(self, event_payload(event_id))

    with ExitStack() as stack:
        identity = stack.enter_context(loopback_server(IdentityHandler))
        event = stack.enter_context(loopback_server(EventHandler))
        settings = Settings(
            environment="test",
            allow_insecure_internal_http=True,
            identity_base_url=identity,
            event_service_base_url=event,
            jwt_jwks_url=identity + "/.well-known/jwks.json",
            internal_client_secret="local-fixture",
        )
        client = stack.enter_context(httpx.Client(trust_env=False))
        provider = IdentityTokenProvider(settings, client, JWTVerifier(settings))
        catalog = HttpEventCatalogClient(settings, provider)
        result = catalog.get_event(event_id, correlation_id="loopback")

    assert result.id == event_id
    assert seen["correlation"] == "loopback"
