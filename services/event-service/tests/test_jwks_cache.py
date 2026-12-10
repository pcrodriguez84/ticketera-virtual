from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from app.core.errors import AppError
from app.infrastructure.auth.jwt import _get_cached_jwk_client, clear_jwks_cache


def test_jwks_bypasses_environment_proxy_and_stops_at_redirect(monkeypatch):
    paths = []

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            self.send_response(302 if self.path == "/jwks" else 404)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    with ThreadingHTTPServer(("127.0.0.1", 0), Redirect) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/jwks"
            with pytest.raises(AppError) as err:
                _get_cached_jwk_client(url, 300, 1).get_signing_key("k")
            assert err.value.status_code == 503
            assert paths == ["/jwks"]
        finally:
            server.shutdown()
            thread.join()


def test_empty_key_set_is_unavailable(monkeypatch):
    clear_jwks_cache()
    monkeypatch.setattr(
        "app.infrastructure.auth.jwt._TrustedKeySet.fetch_data",
        lambda self: {"keys": []},
    )
    client = _get_cached_jwk_client("https://identity.test/jwks", 300, 3.0)
    with pytest.raises(AppError) as err:
        client.get_signing_key("test-key")
    assert err.value.status_code == 503 and err.value.code == "AUTH_UNAVAILABLE"
    clear_jwks_cache()


def test_jwks_client_is_cached_by_url_ttl_timeout(monkeypatch):
    clear_jwks_cache()
    calls = []

    class FakeClient:
        def __init__(self, url, cache_jwk_set, lifespan, timeout):
            calls.append((url, cache_jwk_set, lifespan, timeout))

    monkeypatch.setattr("app.infrastructure.auth.jwt._TrustedKeySet", FakeClient)

    c1 = _get_cached_jwk_client("https://id.test/jwks", 300, 3.0)
    c2 = _get_cached_jwk_client("https://id.test/jwks", 300, 3.0)
    c3 = _get_cached_jwk_client("https://id.test/jwks", 60, 3.0)

    assert c1 is c2
    assert c1 is not c3
    assert len(calls) == 2
    clear_jwks_cache()
