import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from uuid import UUID

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from test_storage_cpu import database as database

from app.adapters.event_catalog import HttpCatalog
from app.adapters.vector_index import PgVectorIndex
from app.application.catalog_sync import reconcile, run_worker
from app.bootstrap import create_app


def event(n, version=1):
    return dict(
        id=str(UUID(int=n)),
        title=f"Concierto {n}",
        version=version,
        ownerId=str(UUID(int=987)),
        status="PUBLISHED",
        startsAt="2027-01-01T15:00Z",
        endsAt="2027-01-01T17:00Z",
        createdAt="2026-12-01T12:00Z",
        updatedAt="2026-12-01T12:00Z",
        venue={"name": "Teatro", "city": "Salta", "address": "NO INDEXAR"},
    )


class Origin:
    def __init__(self):
        self.items = [event(1), event(2)]
        self.details = {}
        self.fault = None

    def handle(self, req):
        assert "Authorization" not in req.headers and req.headers["X-Correlation-ID"]
        assert req.method == "GET"
        if req.url.path == "/v1/events":
            assert set(req.url.params) == {"page", "pageSize"}
            pg, size = (int(req.url.params[k]) for k in ("page", "pageSize"))
            data = dict(
                page=pg,
                pageSize=size,
                total=len(self.items),
                items=self.items[(pg - 1) * size : pg * size],
            )
            if pg == 2 and self.fault:
                self.fault(data)
            return httpx.Response(200, json=data)
        id_ = str(UUID(req.url.path.removeprefix("/v1/events/")))
        status, data = self.details[id_]
        return httpx.Response(status, json=data)


class EncoderSpy:
    def __init__(self):
        self.calls = 0

    def encode(self, text):
        self.calls += 1
        assert "NO INDEXAR" not in text and str(UUID(int=987)) not in text
        if "fallo encoder" in text:
            raise RuntimeError("encoder")
        return (1.0,) + (0.0,) * 383


@pytest.fixture
def sync(database):
    origin, encoder = Origin(), EncoderSpy()
    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM assistant.catalog_vectors")

    def sweep():
        with (
            psycopg.connect(database) as conn,
            httpx.Client(
                base_url="http://fixture", transport=httpx.MockTransport(origin.handle)
            ) as client,
        ):
            return reconcile(
                HttpCatalog(client, "sweep"), PgVectorIndex(conn), encoder, 1, Event()
            )

    return origin, encoder, sweep


def snapshot(database):
    with psycopg.connect(database) as conn:
        return (
            conn.execute(
                "SELECT * FROM assistant.catalog_vectors ORDER BY event_id"
            ).fetchall(),
            conn.execute("SELECT * FROM assistant.catalog_sync").fetchall(),
        )


def test_idempotence_update_and_confirmed_removal(sync):
    origin, encoder, sweep = sync
    assert sweep() == sweep() == 2 and encoder.calls == 2
    origin.items[0]["version"] += 1
    assert sweep() == 2 and encoder.calls == 2
    origin.items[0]["title"] = "Cámara"
    missing = origin.items.pop()
    origin.details[missing["id"]] = (200, missing)
    assert sweep() == 2 and encoder.calls == 3
    origin.details[missing["id"]] = (
        404,
        dict(code="NOT_FOUND", message="Ausente", correlationId="sweep"),
    )
    assert sweep() == 1 and encoder.calls == 3
    last = origin.items.pop()
    origin.details[last["id"]] = (200, dict(last, status="DRAFT"))
    assert sweep() == 0


@pytest.mark.parametrize(
    "fault", ["timeout", "duplicate", "total", "empty", "page", "draft", "encoder"]
)
def test_invalid_second_page_rolls_back_then_recovers(sync, database, fault):
    origin, _, sweep = sync
    sweep()
    before = snapshot(database)
    origin.items[0]["title"] = "Cambio de primera página"

    def corrupt(data):
        if fault == "timeout":
            raise httpx.ReadTimeout("fixture")
        if fault == "duplicate":
            data["items"] = [origin.items[0]]
        if fault in {"empty", "total", "page"}:
            data.update(
                {"empty": {"items": []}, "total": {"total": 3}, "page": {"page": 1}}[
                    fault
                ]
            )
        if fault in {"draft", "encoder"}:
            patch = (
                {"status": "DRAFT"} if fault == "draft" else {"title": "fallo encoder"}
            )
            data["items"] = [dict(data["items"][0], **patch)]

    origin.fault = corrupt
    with pytest.raises((ValueError, httpx.ReadTimeout, RuntimeError)):
        sweep()
    assert snapshot(database) == before
    origin.fault = None
    assert sweep() == 2
    assert snapshot(database)[0] != before[0]


def test_generation_swap_and_lock(sync, database):
    origin, encoder, sweep = sync
    sweep()
    with psycopg.connect(database) as conn:
        conn.execute("UPDATE assistant.catalog_vectors SET revision='old'")
        conn.execute("UPDATE assistant.catalog_sync SET revision='old'")
    before = snapshot(database)
    missing = origin.items.pop()
    origin.details[missing["id"]] = (503, {})
    with pytest.raises(httpx.HTTPStatusError):
        sweep()
    assert snapshot(database) == before
    origin.details[missing["id"]] = (200, missing)
    with psycopg.connect(database) as conn:
        assert PgVectorIndex(conn).try_lock() and sweep() is None
    assert sweep() == 2 and encoder.calls == 5
    rows, state = snapshot(database)
    assert {r[2] for r in rows} == {state[0][2]} and state[0][2] != "old"


def test_worker_backoff_and_interval():
    delays = []
    stop = Event()

    def wait(delay):
        delays.append(delay)
        if len(delays) == 7:
            stop.set()

    def sweep():
        if len(delays) != 5:
            raise httpx.ConnectError("fixture")
        return 0

    stop.wait = wait
    run_worker(sweep, stop, 300, 5, 60)
    assert delays == [5, 10, 20, 40, 60, 300, 5]


def test_initial_and_periodic_http_sync(database, monkeypatch):
    if "ASSISTANT_MODEL_CACHE_DIR" not in os.environ:
        pytest.skip("Requiere snapshot local del encoder")
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    dict(page=1, pageSize=50, total=1, items=[event(42)])
                ).encode()
            )

    with psycopg.connect(database) as conn:
        conn.execute("DELETE FROM assistant.catalog_vectors")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as origin:
        thread = Thread(target=origin.serve_forever)
        thread.start()
        try:
            monkeypatch.setenv("ASSISTANT_DATABASE_URL", database)
            monkeypatch.setenv("ASSISTANT_SYNC_INTERVAL_SECONDS", "1")
            monkeypatch.setenv(
                "ASSISTANT_EVENT_BASE_URL", f"http://127.0.0.1:{origin.server_port}"
            )
            with TestClient(create_app()):
                until = time.monotonic() + 20
                while len(requests) < 2 and time.monotonic() < until:
                    time.sleep(0.05)
                assert requests[:2] == ["/v1/events?page=1&pageSize=50"] * 2
                rows, _ = snapshot(database)
                assert [r[0] for r in rows] == [UUID(int=42)]
        finally:
            origin.shutdown()
            thread.join()
