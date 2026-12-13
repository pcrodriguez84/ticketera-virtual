"""Actual Sales HTTP + PostgreSQL, with response loss after authoritative commit."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from app.actions.repository import ActionRepository
from app.actions.sales_client import SalesWriter
from app.actions.service import Confirmations
from app.tools.errors import ToolError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from test_actions import setup


@pytest.fixture
def sales_peer():
    value = os.environ.get("ASSISTANT_TEST_ADMIN_DATABASE_URL")
    if not value:
        pytest.skip("Explicit disposable PostgreSQL required")
    base = make_url(value)
    name = "sales_peer_test_" + uuid4().hex[:12]
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    process = None
    engine = None
    listener = socket.socket()
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        url = base.set(database=name).render_as_string(hide_password=False)
        root = Path(__file__).resolve().parents[3]
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("SALES_SERVICE_")
        }
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        env.update(
            SALES_SERVICE_DATABASE_URL=url,
            TEST_LISTENER_FD=str(listener.fileno()),
            PYTHONPATH=str(root / "services/sales-service"),
        )
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("sales_peer.py"))],
            cwd=root / "services/sales-service",
            env=env,
            pass_fds=(listener.fileno(),),
        )
        endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}"
        with httpx.Client(base_url=endpoint, trust_env=False) as client:
            for _ in range(100):
                assert process.poll() is None, "Sales peer startup failed"
                try:
                    if client.get("/health", timeout=0.2).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            else:
                pytest.fail("Sales did not start")
            engine = create_engine(url)
            yield client, engine
    finally:
        if process:
            process.terminate()
            process.wait(timeout=10)
        listener.close()
        if engine:
            engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            assert (
                conn.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname=:name"),
                    {"name": name},
                )
                is None
            )
        admin.dispose()


def test_real_sales_commit_lost_twice_restart_no_duplicate(
    repository, sales_peer, fixtures, contracts, ctx
):
    client, sales_engine = sales_peer
    prep, _, _ = setup(repository, fixtures)
    calls = []

    class LoseFirstResponse:
        def post(self, path, **options):
            response = client.post(path, **options)
            calls.append(
                (path, options["content"], options["headers"]["Idempotency-Key"])
            )
            if sum(call[0] == path for call in calls) == 1:
                assert response.status_code == 201
                raise httpx.ReadTimeout("real commit completed; response dropped")
            return response

    writer = SalesWriter(LoseFirstResponse(), contracts)
    reserve = prep.reservation(fixtures["tools"][5]["call"]["args"], ctx)
    service = Confirmations(repository, prep, writer)
    with pytest.raises(ToolError) as error:
        service.confirm(reserve["actionId"], ctx)
    assert error.value.code == "RESULT_UNKNOWN"
    service = Confirmations(ActionRepository(repository.engine), prep, writer)
    receipt = service.confirm(reserve["actionId"], ctx)
    purchase = prep.purchase({"reservationId": receipt["id"]}, ctx)
    with pytest.raises(ToolError) as error:
        service.confirm(purchase["actionId"], ctx)
    assert error.value.code == "RESULT_UNKNOWN"
    # A fresh Python process has neither this service instance nor any volatile receipt.
    child = """
import json, sys
from pathlib import Path
from types import SimpleNamespace
import httpx
from sqlalchemy import create_engine
from app.actions.repository import ActionRepository
from app.actions.sales_client import SalesWriter
from app.actions.service import Confirmations
from app.tools.contracts import Contracts
request = json.load(sys.stdin)
engine = create_engine(request['database'])
try:
    with httpx.Client(base_url=request['sales'], trust_env=False) as client:
        service = Confirmations(ActionRepository(engine), None,
            SalesWriter(client, Contracts(Path(request['contracts']))))
        ctx = SimpleNamespace(**request['ctx'])
        print(json.dumps(service.confirm(request['action'], ctx)))
finally:
    engine.dispose()
"""
    completed = subprocess.run(
        [sys.executable, "-c", child],
        input=json.dumps(
            {
                "database": repository.engine.url.render_as_string(hide_password=False),
                "sales": str(client.base_url),
                "contracts": str(contracts.directory),
                "action": purchase["actionId"],
                "ctx": {**vars(ctx), "roles": list(ctx.roles)},
            }
        ),
        text=True,
        capture_output=True,
        timeout=15,
        check=True,
    )
    result = json.loads(completed.stdout)
    assert service.confirm(purchase["actionId"], ctx) == result
    assert calls[0] == calls[1]
    assert len(calls) == 3  # Fourth request was issued by the fresh process.
    with sales_engine.connect() as conn:
        for table in ("reservations", "purchases", "tickets"):
            assert conn.scalar(text(f"SELECT count(*) FROM sales.{table}")) == 1
        assert conn.scalar(text("SELECT available FROM sales.zones")) == 3
        assert set(conn.scalars(text("SELECT key FROM sales.idempotency_keys"))) == {
            calls[0][2],
            calls[2][2],
        }
    page = client.get("/v1/purchases").json()
    assert page["items"][0]["id"] == result["id"]
    assert page["items"][0]["tickets"] == result["tickets"]
