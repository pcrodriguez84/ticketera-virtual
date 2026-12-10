from __future__ import annotations

import hmac
import json
import os
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

PORT = int(os.getenv("JWKS_MOCK_PORT", "8080"))
ISSUER = os.getenv("JWKS_MOCK_ISSUER", "ticketera-integration")
USER_AUDIENCE = os.getenv("JWKS_MOCK_USER_AUDIENCE", "ticketera-api")
INTERNAL_AUDIENCE = os.getenv("JWKS_MOCK_INTERNAL_AUDIENCE", "ticketera-internal")
KEY_ID = os.getenv("JWKS_MOCK_KID", "es7-integration-key-1")

_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUBLIC_JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(_PRIVATE_KEY.public_key()))
_PUBLIC_JWK["kid"] = KEY_ID
_PUBLIC_JWK["alg"] = "RS256"
_PUBLIC_JWK["use"] = "sig"
JWKS = {"keys": [_PUBLIC_JWK]}


def _json(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_json(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length else b"{}"
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _issue_token(
    *, subject: str, roles: list[str], audience: str, ttl_seconds: int = 3600
) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": subject,
        "roles": roles,
        "iss": ISSUER,
        "aud": audience,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    key_pem = _PRIVATE_KEY.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return jwt.encode(claims, key_pem, algorithm="RS256", headers={"kid": KEY_ID})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            _json(self, HTTPStatus.OK, {"status": "ok", "service": "jwks-mock"})
            return
        if parsed.path == "/.well-known/jwks.json":
            _json(self, HTTPStatus.OK, JWKS)
            return
        _json(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        body = _read_json(self)
        if parsed.path == "/token/user":
            subject = str(body.get("sub", "00000000-0000-0000-0000-000000000001"))
            roles = body.get("roles", ["EVENT_OWNER"])
            roles = roles if isinstance(roles, list) else ["EVENT_OWNER"]
            token = _issue_token(
                subject=subject,
                roles=[str(r) for r in roles],
                audience=USER_AUDIENCE,
                ttl_seconds=int(body.get("ttl_seconds", 3600)),
            )
            _json(self, HTTPStatus.OK, {"access_token": token, "token_type": "Bearer"})
            return
        if parsed.path == "/internal/v1/auth/service-token":
            secret = os.getenv("JWKS_MOCK_EVENT_SECRET")
            supplied = body.get("clientSecret")
            if (
                not secret
                or body.get("clientId") != "event-service"
                or not isinstance(supplied, str)
                or not hmac.compare_digest(secret.encode(), supplied.encode())
            ):
                _json(self, HTTPStatus.UNAUTHORIZED, {"code": "UNAUTHORIZED"})
                return
            token = _issue_token(
                subject="event-service",
                roles=["SERVICE"],
                audience=INTERNAL_AUDIENCE,
                ttl_seconds=120,
            )
            _json(
                self,
                HTTPStatus.OK,
                {"accessToken": token, "tokenType": "Bearer", "expiresIn": 120},
            )
            return
        _json(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"jwks-mock listening on :{PORT}")
    server.serve_forever()
