from app.infrastructure.auth.jwt import _get_cached_jwk_client, clear_jwks_cache


def test_jwks_client_is_cached_by_url_ttl_timeout(monkeypatch):
    clear_jwks_cache()
    calls = []

    class FakeClient:
        def __init__(self, url, cache_jwk_set, lifespan, timeout):
            calls.append((url, cache_jwk_set, lifespan, timeout))

    monkeypatch.setattr("app.infrastructure.auth.jwt.PyJWKClient", FakeClient)

    c1 = _get_cached_jwk_client("https://id.test/jwks", 300, 3.0)
    c2 = _get_cached_jwk_client("https://id.test/jwks", 300, 3.0)
    c3 = _get_cached_jwk_client("https://id.test/jwks", 60, 3.0)

    assert c1 is c2
    assert c1 is not c3
    assert len(calls) == 2
    clear_jwks_cache()
