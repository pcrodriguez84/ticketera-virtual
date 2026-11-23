#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib import error, request

import pika


class Config:
    def __init__(
        self,
        api_base: str,
        jwks_base: str,
        sales_mock_base: str,
        db_url: str,
        rabbitmq_url: str,
        exchange: str,
        routing_key: str,
        queue_prefix: str,
    ):
        self.api_base = api_base
        self.jwks_base = jwks_base
        self.sales_mock_base = sales_mock_base
        self.db_url = db_url
        self.rabbitmq_url = rabbitmq_url
        self.exchange = exchange
        self.routing_key = routing_key
        self.queue_prefix = queue_prefix

    api_base: str
    jwks_base: str
    sales_mock_base: str
    db_url: str
    rabbitmq_url: str
    exchange: str
    routing_key: str
    queue_prefix: str

    @staticmethod
    def from_env() -> Config:
        return Config(
            api_base=os.getenv("ES7_API_BASE", "http://event-service-api:8000").rstrip(
                "/"
            ),
            jwks_base=os.getenv("ES7_JWKS_BASE", "http://jwks-mock:8080").rstrip("/"),
            sales_mock_base=os.getenv(
                "ES7_SALES_MOCK_BASE", "http://sales-mock:8080"
            ).rstrip("/"),
            db_url=os.getenv(
                "ES7_DATABASE_URL",
                "postgresql+psycopg://event_integration:event_integration_dev@postgres-integration:5432/event_service_integration",
            ),
            rabbitmq_url=os.getenv(
                "ES7_RABBITMQ_URL",
                "amqp://ticketera:cambiar_password_rabbitmq@rabbitmq:5672/%2F",
            ),
            exchange=os.getenv("ES7_EXCHANGE", "es7.integration.events"),
            routing_key=os.getenv("ES7_ROUTING_KEY", "event.published.v1"),
            queue_prefix=os.getenv("ES7_QUEUE_PREFIX", "es7.integration.smoke"),
        )


def http_json(
    method: str,
    url: str,
    payload: dict | None = None,
    headers: dict | None = None,
) -> tuple[int, dict]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = request.Request(url, data=body, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw.decode("utf-8") if raw else "{}")
    except error.HTTPError as e:
        raw = e.read()
        try:
            data = json.loads(raw.decode("utf-8") if raw else "{}")
        except Exception:
            data = {"raw": raw.decode("utf-8", errors="replace")}
        return e.code, data


def wait_http_ok(url: str, timeout: int = 90) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            status, _ = http_json("GET", url)
            if 200 <= status < 300:
                return
            last = f"status={status}"
        except Exception as e:  # noqa: BLE001
            last = str(e)
        time.sleep(2)
    raise RuntimeError(f"timeout waiting for {url}: {last}")


def get_user_token(cfg: Config, sub: str) -> str:
    status, data = http_json(
        "POST",
        f"{cfg.jwks_base}/token/user",
        {"sub": sub, "roles": ["EVENT_OWNER"]},
    )
    if status != 200:
        raise RuntimeError(f"token/user failed: {status} {data}")
    return data["access_token"]


def get_service_token(cfg: Config) -> str:
    status, data = http_json(
        "POST",
        f"{cfg.jwks_base}/token/service",
        {"sub": "event-service", "roles": ["SERVICE"]},
    )
    if status != 200:
        raise RuntimeError(f"token/service failed: {status} {data}")
    return data["access_token"]


def create_draft(cfg: Config, token: str) -> dict:
    payload = {
        "title": f"ES7 Smoke {uuid.uuid4().hex[:8]}",
        "description": "Integration smoke test",
        "startsAt": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        "endsAt": (datetime.now(UTC) + timedelta(days=1, hours=2)).isoformat(),
        "venue": {"name": "Test Venue", "city": "La Plata"},
    }
    status, data = http_json(
        "POST",
        f"{cfg.api_base}/v1/events",
        payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    if status != 201:
        raise RuntimeError(f"create draft failed: {status} {data}")
    return data


def publish_event(
    cfg: Config, token: str, event_id: str, expected_version: int
) -> tuple[int, dict]:
    return http_json(
        "POST",
        f"{cfg.api_base}/v1/events/{event_id}/publish",
        {"expectedVersion": expected_version},
        headers={"Authorization": f"Bearer {token}"},
    )


def db_connect(db_url: str):
    # SQLAlchemy-style URL -> psycopg URL
    dsn = db_url.replace("postgresql+psycopg://", "postgresql://", 1)
    import psycopg  # lazy import

    return psycopg.connect(dsn)


def fetch_outbox(db_url: str, event_id: str) -> list[dict]:
    with db_connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id::text, status, attempts, last_error,
                       published_at, aggregate_version
                FROM events.outbox_messages
                WHERE aggregate_id = %s::uuid
                ORDER BY created_at DESC
                """,
                (event_id,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": r[0],
            "status": r[1],
            "attempts": r[2],
            "last_error": r[3],
            "published_at": r[4].isoformat() if r[4] else None,
            "aggregate_version": r[5],
        }
        for r in rows
    ]


def wait_outbox_status(
    db_url: str, event_id: str, status: str, timeout: int = 60
) -> dict:
    deadline = time.time() + timeout
    last = []
    while time.time() < deadline:
        last = fetch_outbox(db_url, event_id)
        if last and last[0]["status"] == status:
            return last[0]
        time.sleep(1)
    raise RuntimeError(f"outbox not {status} for {event_id}; last={last}")


def declare_temp_queue(
    cfg: Config,
) -> tuple[
    pika.BlockingConnection,
    pika.adapters.blocking_connection.BlockingChannel,
    str,
]:
    params = pika.URLParameters(cfg.rabbitmq_url)
    conn = pika.BlockingConnection(params)
    ch = conn.channel()
    ch.exchange_declare(exchange=cfg.exchange, exchange_type="topic", durable=True)
    queue = f"{cfg.queue_prefix}.{uuid.uuid4().hex[:12]}"
    ch.queue_declare(queue=queue, durable=False, exclusive=True, auto_delete=True)
    ch.queue_bind(queue=queue, exchange=cfg.exchange, routing_key=cfg.routing_key)
    return conn, ch, queue


def consume_one(ch, queue: str, timeout: int = 60) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        method, props, body = ch.basic_get(queue=queue, auto_ack=True)
        if method:
            msg = json.loads(body.decode("utf-8"))
            return {
                "message": msg,
                "routing_key": method.routing_key,
                "message_id": props.message_id,
                "type": props.type,
                "delivery_mode": props.delivery_mode,
            }
        time.sleep(1)
    raise RuntimeError(f"no message received in {queue}")


def assert_publish_contract(msg: dict, event_id: str) -> None:
    required = {"messageId", "eventId", "version", "occurredAt", "data"}
    missing = required - set(msg.keys())
    if missing:
        raise AssertionError(f"missing fields: {missing}")
    if msg["eventId"] != event_id:
        raise AssertionError(f"eventId mismatch {msg['eventId']} != {event_id}")
    if not isinstance(msg["version"], int):
        raise AssertionError("version not int")
    data = msg.get("data", {})
    for k in ["title", "startsAt", "endsAt", "venue"]:
        if k not in data:
            raise AssertionError(f"data missing {k}")


def cmd_smoke(cfg: Config) -> int:
    wait_http_ok(f"{cfg.jwks_base}/health")
    wait_http_ok(f"{cfg.sales_mock_base}/health")
    wait_http_ok(f"{cfg.api_base}/openapi.json")

    owner = str(uuid.uuid4())
    token = get_user_token(cfg, owner)
    draft = create_draft(cfg, token)
    event_id = draft["id"]
    expected_version = draft["version"]

    conn, ch, queue = declare_temp_queue(cfg)
    try:
        status, pub = publish_event(cfg, token, event_id, expected_version)
        if status != 200:
            raise RuntimeError(f"publish failed: {status} {pub}")
        outbox = wait_outbox_status(cfg.db_url, event_id, "SENT", timeout=90)
        received = consume_one(ch, queue, timeout=90)
        assert_publish_contract(received["message"], event_id)
        if received["message_id"] and received["message_id"] != outbox["id"]:
            raise AssertionError("message_id mismatch")
        print(
            json.dumps(
                {
                    "ok": True,
                    "eventId": event_id,
                    "outbox": outbox,
                    "queue": queue,
                    "received": {
                        "messageId": received["message"].get("messageId"),
                        "routingKey": received["routing_key"],
                        "type": received["type"],
                        "deliveryMode": received["delivery_mode"],
                    },
                },
                indent=2,
            )
        )
        return 0
    finally:
        try:
            ch.queue_delete(queue=queue)
        except Exception:
            pass
        conn.close()


def cmd_unroutable(cfg: Config) -> int:
    wait_http_ok(f"{cfg.api_base}/openapi.json")
    owner = str(uuid.uuid4())
    token = get_user_token(cfg, owner)
    draft = create_draft(cfg, token)
    event_id = draft["id"]

    # Ensure no temporary binding exists by using a fresh queue name not bound.
    status, pub = publish_event(cfg, token, event_id, draft["version"])
    if status != 200:
        raise RuntimeError(f"publish failed: {status} {pub}")

    # Expect retry/FAILED depending on attempts. With default max_attempts=5
    # and no binding,
    # message should become FAILED terminal if left running long enough.
    deadline = time.time() + 120
    last = []
    while time.time() < deadline:
        last = fetch_outbox(cfg.db_url, event_id)
        if last and last[0]["status"] in {"FAILED", "PENDING"}:
            # report current state; FAILED is ideal, PENDING shows retry path.
            if last[0]["status"] == "FAILED":
                print(
                    json.dumps(
                        {"ok": True, "eventId": event_id, "outbox": last[0]},
                        indent=2,
                    )
                )
                return 0
        time.sleep(2)
    print(json.dumps({"ok": False, "eventId": event_id, "outbox": last}, indent=2))
    return 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["smoke", "unroutable"])
    args = parser.parse_args()
    cfg = Config.from_env()
    if args.command == "smoke":
        return cmd_smoke(cfg)
    return cmd_unroutable(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
