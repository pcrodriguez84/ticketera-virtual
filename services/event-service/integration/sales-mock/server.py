from __future__ import annotations

import json
import os
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import jwt

PORT = int(os.getenv("SALES_MOCK_PORT", "8080"))
EXPECTED_AUDIENCE = os.getenv("SALES_MOCK_EXPECTED_AUDIENCE", "ticketera-internal")
EXPECTED_ISSUER = os.getenv("SALES_MOCK_EXPECTED_ISSUER", "ticketera-integration")
SERVICE_TOKEN = os.getenv("SALES_MOCK_SERVICE_TOKEN", "integration-service-token")
JWKS_URL = os.getenv("SALES_MOCK_JWKS_URL", "")
DEFAULT_READY = os.getenv("SALES_MOCK_DEFAULT_READY", "true").lower() == "true"

# Optional per-event override: { "<uuid>": true/false }
READINESS_OVERRIDES: dict[str, bool] = {}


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


def _bearer(handler: BaseHTTPRequestHandler) -> str | None:
    auth = handler.headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    return auth.split(" ", 1)[1].strip()


def _validate_service_auth(handler: BaseHTTPRequestHandler) -> tuple[bool, str]:
    token = _bearer(handler)
    if not token:
        return False, "missing_bearer"
    # Integration shortcut: accept configured static token.
    if token == SERVICE_TOKEN:
        return True, "static"
    # Optional strict mode: validate JWT via JWKS
    if JWKS_URL:
        try:
            jwk_client = jwt.PyJWKClient(JWKS_URL, cache_jwk_set=True, lifespan=30)
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=EXPECTED_AUDIENCE,
                issuer=EXPECTED_ISSUER,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            roles = claims.get("roles", [])
            role = claims.get("role")
            role_set = set(roles) if isinstance(roles, list) else set()
            if isinstance(role, str):
                role_set.add(role)
            if "SERVICE" not in role_set:
                return False, "missing_service_role"
            return True, "jwt"
        except Exception:
            return False, "invalid_jwt"
    return False, "invalid_token"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            _json(self, HTTPStatus.OK, {"status": "ok", "service": "sales-mock"})
            return

        m = re.fullmatch(
            r"/internal/v1/events/([^/]+)/inventory-readiness", parsed.path
        )
        if m:
            ok, reason = _validate_service_auth(self)
            if not ok:
                _json(
                    self,
                    HTTPStatus.UNAUTHORIZED,
                    {"error": "unauthorized", "reason": reason},
                )
                return
            event_id = m.group(1)
            ready = READINESS_OVERRIDES.get(event_id, DEFAULT_READY)
            _json(self, HTTPStatus.OK, {"eventId": event_id, "ready": bool(ready)})
            return

        _json(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        body = _read_json(self)
        if parsed.path == "/test/readiness":
            event_id = str(body.get("eventId", "")).strip()
            ready = body.get("ready")
            if not event_id or not isinstance(ready, bool):
                _json(self, HTTPStatus.BAD_REQUEST, {"error": "invalid_body"})
                return
            READINESS_OVERRIDES[event_id] = ready
            _json(self, HTTPStatus.OK, {"eventId": event_id, "ready": ready})
            return
        if parsed.path == "/test/reset":
            READINESS_OVERRIDES.clear()
            _json(self, HTTPStatus.OK, {"status": "ok"})
            return
        _json(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"sales-mock listening on :{PORT}")
    server.serve_forever()
