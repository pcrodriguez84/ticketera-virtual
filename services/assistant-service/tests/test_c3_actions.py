import multiprocessing
import os
import runpy
import socket
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import httpx
import jwt
import psycopg
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app.actions import router
from app.actions.confirmation import Confirmation
from app.actions.preparation import Preparation
from app.actions.sales import SalesWriter
from app.actions.store import ActionStore
from app.tools.context import ToolContext, ToolError
from app.tools.reads import SalesReads
from app.tools.registration import Dependencies, Registry, register_tools

ROOT = Path(__file__).resolve().parents[1]
EVENT = str(uuid4())


@pytest.fixture(scope="module")
def databases():
    url = os.getenv("C3_TEST_ADMIN_URL")
    if not url:
        pytest.skip("Explicit isolated C3_TEST_ADMIN_URL required")
    with psycopg.connect(url, autocommit=True) as admin, ExitStack() as cleanup:
        dsns = []
        for prefix in ("assistant", "sales"):
            db = sql.Identifier(f"c3_{prefix}_{uuid4().hex}")
            admin.execute(sql.SQL("CREATE DATABASE {}").format(db))
            cleanup.callback(
                admin.execute, sql.SQL("DROP DATABASE {} WITH (FORCE)").format(db)
            )
            dsns.append(make_url(url).set(database=db.as_string()[1:-1]))
        if not admin.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='assistant_runtime'"
        ).fetchone():
            admin.execute("CREATE ROLE assistant_runtime")
            # Databases (and privileges) must be removed before dropping the role.
            drop_role = True
        else:
            drop_role = False
        try:
            engine = create_engine(dsns[0].set(drivername="postgresql+psycopg"))
            with engine.begin() as conn:
                conn.exec_driver_sql("CREATE SCHEMA assistant")
                conn.exec_driver_sql(
                    "GRANT USAGE ON SCHEMA assistant TO assistant_runtime"
                )
                migration = runpy.run_path(
                    str(ROOT / "migrations/versions/0003_private_actions.py")
                )
                assert migration["down_revision"] == "0002_catalog_sync"
                with Operations.context(MigrationContext.configure(conn)):
                    migration["upgrade"]()
            engine.dispose()
            yield tuple(x.render_as_string(hide_password=False) for x in dsns)
        finally:
            cleanup.close()
            if drop_role:
                admin.execute("DROP ROLE assistant_runtime")


@pytest.fixture(scope="module")
def system(databases):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        .decode()
    )

    def user(subject=None):
        now = datetime.now(UTC)
        subject = subject or uuid4()
        token = jwt.encode(
            dict(
                sub=str(subject),
                iss="ticketera-identity",
                aud="ticketera-api",
                roles=["CUSTOMER"],
                iat=now,
                exp=now + timedelta(minutes=10),
                jti=str(uuid4()),
            ),
            key,
            algorithm="RS256",
            headers={"kid": "test"},
        )
        return ToolContext(subject, frozenset({"CUSTOMER"}), token, str(uuid4()))

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sales_dir = ROOT.parent / "sales-service"
        env = dict(
            os.environ,
            PYTHONPATH=str(sales_dir),
            C3_PUBLIC_PEM=public,
            C3_EVENT=EVENT,
            C3_FD=str(sock.fileno()),
            SALES_SERVICE_RESERVATION_TTL_SECONDS="180",
            SALES_SERVICE_DATABASE_URL=databases[1].replace(
                "postgresql:", "postgresql+psycopg:", 1
            ),
        )
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "tests/c3_sales_server.py")],
            cwd=sales_dir,
            env=env,
            pass_fds=(sock.fileno(),),
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=4
            ) as client:
                for _ in range(120):
                    assert proc.poll() is None, "Sales fixture failed to start"
                    try:
                        if (
                            client.get(f"/v1/events/{EVENT}/availability").status_code
                            == 200
                        ):
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.1)
                else:
                    pytest.fail("Sales fixture not ready")
                yield client, user
        finally:
            proc.terminate()
            proc.wait(timeout=10)


class Catalog:
    version = 1

    def list_events(self, *_):
        pytest.fail("Unexpected catalog list")

    def get_event(self, args, ctx):
        assert args["eventId"] == EVENT
        stamp = "2030-01-01T00:00:00Z"
        return dict(
            id=EVENT,
            ownerId=EVENT,
            title="Evento",
            version=self.version,
            venue={"name": "V", "city": "C"},
            status="PUBLISHED",
            startsAt=stamp,
            endsAt=stamp,
            createdAt=stamp,
            updatedAt=stamp,
        )


@pytest.fixture
def flow(databases, system):
    http, user = system
    catalog = Catalog()
    reads = SalesReads(http)

    @contextmanager
    def connect():
        with psycopg.connect(databases[0]) as conn:
            conn.execute("SET LOCAL ROLE assistant_runtime")
            yield conn

    def restart(client=http):
        store = ActionStore(connect)
        prep = Preparation(store, catalog, reads)
        registry = Registry()
        register_tools(registry, prep.bind(Dependencies(catalog, reads, lambda *_: {})))
        return registry, Confirmation(prep, SalesWriter(client))

    return restart, catalog, user


def reserve(reg, ctx, selections=None):
    return reg.invoke(
        {
            "name": "prepare_reservation",
            "args": {
                "eventId": EVENT,
                "selections": selections or [{"zoneCode": "G", "quantity": 1}],
            },
        },
        ctx,
    )


def purchase(reg, ctx, reservation_id):
    return reg.invoke(
        {"name": "prepare_purchase", "args": {"reservationId": reservation_id}}, ctx
    )


def expire(url, draft):
    # Fixture clock advancement, using the isolated test administrator only.
    with psycopg.connect(url) as conn:
        conn.execute(
            "UPDATE assistant.actions SET expires_at=now()-interval '1 second' "
            "WHERE id=%s",
            (draft["actionId"],),
        )


def test_private_immutable_prepare_and_conditions(flow, databases, system):
    restart, catalog, user = flow
    reg, confirm = restart()
    me, other = user(), user()
    http, _ = system
    path = f"/v1/events/{EVENT}/availability"
    before = http.get(path).json()
    first = reserve(reg, me)
    second = reserve(reg, me, [{"zoneCode": "N", "seatCodes": ["A1"]}])
    assert first["actionId"] != second["actionId"]
    for selection in (
        {"zoneCode": "N", "quantity": 1},
        {"zoneCode": "G", "quantity": 101},
        {"zoneCode": "N", "seatCodes": ["missing"]},
    ):
        with pytest.raises(ToolError) as err:
            reserve(reg, me, [selection])
        assert err.value.status == 409
    with pytest.raises(ToolError) as err:
        confirm.confirm(first["actionId"], other)
    assert err.value.status == 404
    with pytest.raises(ToolError) as err:
        confirm.confirm(first["actionId"], replace(me, roles=frozenset({"ADMIN"})))
    assert err.value.status == 403
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        confirm.store.transaction() as cur,
    ):
        cur.execute(
            "UPDATE assistant.actions SET body='{}' WHERE id=%s", (first["actionId"],)
        )
    expire(databases[0], first)
    with pytest.raises(ToolError) as err:
        confirm.confirm(first["actionId"], me)
    assert err.value.status == 410
    catalog.version += 1
    with pytest.raises(ToolError) as err:
        confirm.confirm(second["actionId"], me)
    assert err.value.status == 409
    catalog.version -= 1
    with pytest.raises(ToolError) as err:
        confirm.confirm(second["actionId"], me)
    assert err.value.status == 409
    assert http.get(path).json() == before


def test_timeout_after_commit_restart_and_double_confirmation(flow, databases, system):
    restart, _, user = flow
    http, _ = system
    me, other = user(), user()
    requests = []

    def transport(req):
        requests.append(
            (
                req.url.path,
                req.headers["Idempotency-Key"],
                req.content,
                req.headers["Authorization"],
            )
        )
        resp = http.request(
            "POST", req.url.path, headers=req.headers, content=req.content
        )
        assert resp.status_code == 201, resp.text
        if len(requests) in (1, 3):
            raise httpx.ReadTimeout("response lost after Sales commit")
        return httpx.Response(201, json=resp.json())

    with httpx.Client(
        base_url=str(http.base_url), transport=httpx.MockTransport(transport)
    ) as fault_client:
        reg, confirm = restart(fault_client)
        draft = reserve(
            reg,
            me,
            [{"zoneCode": "G", "quantity": 2}, {"zoneCode": "N", "seatCodes": ["A1"]}],
        )
        for operation in ("reserve", "purchase"):
            with pytest.raises(ToolError) as err:
                confirm.confirm(draft["actionId"], me)
            assert (err.value.status, err.value.body["code"]) == (504, "RESULT_UNKNOWN")
            expire(databases[0], draft)
            reg, confirm = restart(fault_client)
            me = user(me.subject)  # fresh session on retry
            barrier = Barrier(2)

            def retry(_, barrier=barrier, confirm=confirm, draft=draft, me=me):
                barrier.wait()
                return confirm.confirm(draft["actionId"], me)

            with ThreadPoolExecutor(2) as pool:
                a, b = pool.map(retry, range(2))
            assert a == b
            assert requests[-1][:3] == requests[-2][:3]
            assert requests[-1][3] != requests[-2][3]
            if operation == "reserve":
                assert a["status"] == "HELD"
                with pytest.raises(ToolError) as err:
                    purchase(reg, other, a["id"])
                assert err.value.status == 404
                with pytest.raises(ToolError) as err:
                    purchase(reg, me, str(uuid4()))
                assert err.value.status == 404
                draft = purchase(reg, me, a["id"])
                assert datetime.fromisoformat(
                    draft["expiresAt"]
                ) <= datetime.fromisoformat(a["expiresAt"])
                assert len(requests) == 2
            else:
                assert a["status"] == "CONFIRMED" and len(a["tickets"]) == 3
                assert len({t["id"] for t in a["tickets"]}) == 3
                with pytest.raises(ToolError) as spent:
                    purchase(reg, me, a["reservationId"])
                assert spent.value.status == 409
        assert len(requests) == 4 and requests[0][1] != requests[2][1]
        # Independent oracle on test Sales, not an Assistant data access path.
        with psycopg.connect(databases[1]) as conn:
            for table in ("reservations", "purchases"):
                (count,) = conn.execute(
                    sql.SQL(
                        "SELECT count(*) FROM sales.{} WHERE customer_id=%s"
                    ).format(sql.Identifier(table)),
                    (me.subject,),
                ).fetchone()
                assert count == 1
            assert conn.execute(
                "SELECT count(*) FROM sales.tickets WHERE purchase_id=%s", (a["id"],)
            ).fetchone() == (3,)
        with psycopg.connect(databases[0]) as conn:
            records = conn.execute(
                "SELECT to_jsonb(a)::text FROM assistant.actions a WHERE subject=%s",
                (me.subject,),
            ).fetchall()
            assert len(records) == 2
            assert all(
                "Bearer" not in row[0] and me.bearer not in row[0] for row in records
            )


def test_explicit_consent_route_and_concurrent_first_send(flow):
    restart, _, user = flow
    reg, confirmation = restart()
    me = user()
    draft = reserve(reg, me)
    app = FastAPI()
    app.include_router(router)
    app.state.confirmation = confirmation

    class Verifier:
        def verify(self, token, cid):
            assert token == me.bearer
            return me.subject

    app.state.verifier = Verifier()

    @app.middleware("http")
    async def context(request, next_handler):
        request.state.cid = "test-c3"
        return await next_handler(request)

    path = f"/v1/assistant/actions/{draft['actionId']}/confirm"
    with TestClient(app) as web:
        assert web.post(path, json={"confirmed": True}).status_code == 401
        headers = {"Authorization": f"Bearer {me.bearer}"}
        for body in (
            {},
            {"confirmed": False},
            {"confirmed": 1},
            {"confirmed": "true"},
            {"confirmed": True, "customerId": str(uuid4())},
        ):
            assert web.post(path, headers=headers, json=body).status_code == 422
        barrier = Barrier(2)

        def send(_):
            barrier.wait()
            response = web.post(path, headers=headers, json={"confirmed": True})
            assert response.status_code == 200
            return response.json()

        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(send, range(2))
        assert a == b and a["status"] == "HELD"


def recover_in_fresh_process(url, sales, action_id, ctx):
    with httpx.Client(base_url=sales, trust_env=False, timeout=4) as client:
        store = ActionStore(
            lambda: psycopg.connect(url, options="-c role=assistant_runtime")
        )
        # A sending replay needs neither the public catalog nor availability.
        return Confirmation(
            Preparation(store, None, None), SalesWriter(client)
        ).confirm(action_id, ctx)


def test_invalid_receipt_recovered_in_new_process(flow, databases, system):
    restart, _, user = flow
    http, _ = system
    me = user()

    def corrupt(req):
        response = http.post(req.url.path, headers=req.headers, content=req.content)
        assert response.status_code == 201
        return httpx.Response(201, json=response.json() | {"customerId": str(uuid4())})

    with httpx.Client(
        base_url=str(http.base_url), transport=httpx.MockTransport(corrupt)
    ) as client:
        reg, confirmation = restart(client)
        draft = reserve(reg, me)
        with pytest.raises(ToolError) as unknown:
            confirmation.confirm(draft["actionId"], me)
        assert unknown.value.body["code"] == "RESULT_UNKNOWN"
    expire(databases[0], draft)
    with ProcessPoolExecutor(
        1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        receipt = pool.submit(
            recover_in_fresh_process,
            databases[0],
            str(http.base_url),
            draft["actionId"],
            user(me.subject),
        ).result(timeout=15)
    assert receipt["customerId"] == str(me.subject) and receipt["status"] == "HELD"


def test_sales_terminal_rejection_replayed(flow, system):
    restart, _, user = flow
    reg, confirmation = restart()
    http, _ = system
    me = user()
    held = confirmation.confirm(reserve(reg, me)["actionId"], me)
    draft = purchase(reg, me, held["id"])
    # Purchase via the original Sales channel after preparation.
    response = http.post(
        "/v1/purchases",
        headers={
            "Authorization": f"Bearer {me.bearer}",
            "Idempotency-Key": str(uuid4()),
        },
        json={"reservationId": held["id"]},
    )
    assert response.status_code == 201
    for ctx in (me, user(me.subject)):
        with pytest.raises(ToolError) as rejected:
            confirmation.confirm(draft["actionId"], ctx)
        assert rejected.value.status == 409
        assert rejected.value.body["code"] == "RESERVATION_NOT_HELD"
        assert rejected.value.body["correlationId"] == ctx.correlationId
