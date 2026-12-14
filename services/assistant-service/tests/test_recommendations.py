import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from test_catalog_sync import event
from test_storage_cpu import database as database

from app.adapters.event_catalog import _Event
from app.adapters.vector_index import PgVectorIndex
from app.bootstrap import create_app

PATH = "/v1/assistant/recommendations"
QUERY = "¿Qué eventos hay para este fin de semana?"


@pytest.fixture(scope="module")
def identity():
    key = rsa.generate_private_key(65537, 2048)
    jwk = dict(
        json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())),
        kid="local",
        use="sig",
        alg="RS256",
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/keys" and "Authorization" not in self.headers
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"keys": [jwk]}).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield key, f"http://127.0.0.1:{server.server_port}/keys"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def system(database, identity):
    if "ASSISTANT_MODEL_CACHE_DIR" not in os.environ:
        pytest.skip("Requiere encoder local")
    key, url = identity
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ASSISTANT_JWT_JWKS_URL", url)
        mp.setenv("ASSISTANT_DATABASE_URL", database)
        app = create_app()
    titles = [
        "Concierto de piano clásico",
        "Partido de fútbol en el estadio",
        "Taller de cerámica",
        "Exposición de fotografía",
    ]
    events = {
        UUID(int=i): dict(
            event(i), startsAt="2099-01-01T12:00Z", endsAt="2099-01-01T14:00Z", title=t
        )
        for i, t in enumerate(titles, 1)
    }
    for data, description in zip(
        events.values(),
        (
            "Recital de música clásica. Una pianista interpreta "
            "sonatas de Mozart y Chopin.",
            "Dos equipos disputan la final del campeonato. Fútbol, goles e hinchadas.",
            "Aprendé a modelar arcilla y a decorar tus piezas de alfarería.",
            "Galería de retratos y paisajes capturados por fotógrafos locales.",
        ),
        strict=True,
    ):
        data["description"] = description
    with psycopg.connect(database) as conn:
        index = PgVectorIndex(conn)
        for k, data in events.items():
            index.put(
                k, app.state.encoder.encode(_Event.model_validate(data).document().text)
            )
        index.finish(set(), len(events))
    user = uuid4()
    claims = dict(
        sub=str(user),
        iss="ticketera-identity",
        aud="ticketera-api",
        roles=["CUSTOMER"],
        exp=int(time.time()) + 300,
    )

    def sign(**changes):
        return jwt.encode(
            dict(claims, **changes), key, algorithm="RS256", headers={"kid": "local"}
        )

    token = sign()
    s = SimpleNamespace(
        events=events,
        purchases=[],
        event_fault=None,
        sales_fault=None,
        cid="a4-test",
        user=user,
        sign=sign,
        token=token,
        app=app,
    )

    def transport(req):
        assert req.method == "GET" and req.headers["X-Correlation-ID"] == s.cid
        if req.url.path == "/v1/purchases":
            assert (
                str(req.url.query, "ascii") == "limit=20"
                and req.headers["Authorization"] == f"Bearer {token}"
            )
            if s.sales_fault:
                return httpx.Response(s.sales_fault)
            return httpx.Response(200, json={"items": s.purchases, "nextCursor": None})
        assert "Authorization" not in req.headers and req.url.path.startswith(
            "/v1/events/"
        )
        if s.event_fault:
            raise httpx.ReadTimeout("fixture")
        return httpx.Response(200, json=events[UUID(req.url.path.split("/")[-1])])

    app.state.http_client = lambda base: httpx.Client(
        base_url=base, transport=httpx.MockTransport(transport)
    )
    client = TestClient(app)  # Índice sembrado; sin iniciar el worker de A3.

    def post(body=None, bearer=token):
        return client.post(
            PATH,
            json=body if body is not None else {"query": QUERY},
            headers={
                "X-Correlation-ID": s.cid,
                **({"Authorization": f"Bearer {bearer}"} if bearer else {}),
            },
        )

    s.post = post
    yield s
    client.close()


def purchase(s, n):
    return dict(
        id=str(uuid4()),
        reservationId=str(uuid4()),
        customerId=str(s.user),
        status="CONFIRMED",
        createdAt="2026-01-01T12:00Z",
        tickets=[dict(id=str(uuid4()), eventId=str(UUID(int=n)), zoneCode="GENERAL")],
    )


def test_independent_history_and_preferences(system, monkeypatch):
    s = system

    def first(n, signal, response):
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["signals"] == ["query", signal] and body["warnings"] == []
        assert len(body["items"]) == 3 and body["items"][0]["eventId"] == str(
            UUID(int=n)
        )
        assert (
            "afinidad con compras" if signal == "history" else "preferencias"
        ) in body["items"][0]["reason"]
        assert set(body) == {"items", "signals", "warnings", "correlationId"}
        assert s.token not in response.text and str(s.user) not in response.text
        assert (
            response.headers["X-Correlation-ID"] == body["correlationId"] == s.cid
            and "dur=" in response.headers["Server-Timing"]
        )

    for n in (1, 2):
        monkeypatch.setattr(s, "purchases", [purchase(s, n)])
        first(n, "history", s.post())
    monkeypatch.setattr(s, "purchases", [])
    for n in (1, 2):
        first(
            n,
            "preferences",
            s.post(
                {
                    "query": QUERY,
                    "preferences": [s.events[UUID(int=n)]["title"]],
                }
            ),
        )


def test_history_empty_failure_and_wrong_owner(system, monkeypatch):
    s = system
    empty = s.post().json()
    assert empty["signals"] == ["query"] and empty["warnings"] == []
    monkeypatch.setattr(s, "sales_fault", 503)
    failed = s.post().json()
    assert (
        failed["items"] == empty["items"]
        and failed["warnings"] == ["HISTORY_UNAVAILABLE"]
        and failed["signals"] == ["query"]
    )
    monkeypatch.setattr(s, "sales_fault", None)
    monkeypatch.setattr(s, "purchases", [dict(purchase(s, 1), customerId=str(uuid4()))])
    assert s.post().json() == failed


def test_only_verified_future_public_events(system, monkeypatch):
    s = system
    monkeypatch.setitem(s.events[UUID(int=1)], "status", "DRAFT")
    monkeypatch.setitem(s.events[UUID(int=2)], "startsAt", "2000-01-01T12:00Z")
    body = s.post().json()
    assert {x["eventId"] for x in body["items"]} == {
        str(UUID(int=3)),
        str(UUID(int=4)),
    } and "INDEX_STALE" in body["warnings"]
    monkeypatch.setattr(s, "event_fault", True)
    r = s.post()
    assert r.status_code == 504 and set(r.json()) == {
        "code",
        "message",
        "correlationId",
    }


@pytest.mark.parametrize(
    "changes,status",
    [
        (None, 401),
        ({"roles": ["ADMIN"]}, 403),
        ({"aud": "ticketera-internal"}, 401),
        ({"iss": "other"}, 401),
        ({"exp": 1}, 401),
        ({"sub": "not-user"}, 401),
    ],
)
def test_auth(system, changes, status):
    r = system.post(bearer=system.sign(**changes) if changes is not None else None)
    assert r.status_code == status and r.json()["correlationId"] == system.cid


def test_invalid_request(system):
    r = system.post({"query": "actividad", "customerId": "private"})
    assert r.status_code == 422 and "private" not in r.text


def test_missing_jwks_and_generated_correlation(system, monkeypatch):
    verifier = system.app.state.verifier
    monkeypatch.setattr(verifier, "expires", 0)

    def offline(cid):
        UUID(cid)
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(verifier, "_fetch", offline)
    response = TestClient(system.app).post(
        PATH, json={"query": QUERY}, headers={"Authorization": f"Bearer {system.token}"}
    )
    assert response.status_code == 503
    assert response.json()["code"] == "AUTH_UNAVAILABLE"
    assert response.json()["correlationId"] == response.headers["X-Correlation-ID"]


def test_no_initial_generation(system, database):
    # Estado persistido en la BD efímera, observado por otra conexión del endpoint.
    with psycopg.connect(database) as conn:
        original = conn.execute(
            "SELECT revision FROM assistant.catalog_sync"
        ).fetchone()[0]
        conn.execute("UPDATE assistant.catalog_sync SET revision='unusable'")
    try:
        r = system.post()
        assert r.status_code == 503 and r.json()["code"] == "INDEX_UNAVAILABLE"
    finally:
        with psycopg.connect(database) as conn:
            conn.execute("UPDATE assistant.catalog_sync SET revision=%s", (original,))
