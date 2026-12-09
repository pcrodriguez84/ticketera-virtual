"""Public HTTP flow plus the real Sales RabbitMQ consumer."""

import copy
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pika
import psycopg
from prepare_users import IDENTITY, register

EVENT = "http://event-service:8000"
SALES = "http://sales-service:8000"
EXCHANGE = "ticketera.events"
ROUTING_KEY = "event.published.v1"


def check(condition, label):
    if not condition:
        raise SystemExit("FAIL " + label)


def open_capture():
    parameters = pika.URLParameters(os.environ["AMQP_URL"])
    parameters.blocked_connection_timeout = 10
    connection = pika.BlockingConnection(parameters)
    channel = connection.channel()
    queue = "etapa1.smoke." + uuid4().hex
    channel.queue_declare(queue=queue, exclusive=True, auto_delete=True)
    channel.queue_bind(queue, EXCHANGE, ROUTING_KEY)
    channel.confirm_delivery()
    return connection, channel, queue


def close_capture(connection, channel, queue):
    try:
        if channel.is_open:
            channel.queue_delete(queue=queue)
    finally:
        connection.close()


def capture_message(channel, queue, event_id):
    for _attempt in range(30):
        method, properties, body = channel.basic_get(queue, auto_ack=False)
        if method is not None:
            channel.basic_ack(method.delivery_tag)
            payload = json.loads(body)
            check(payload["eventId"] == event_id, "captured eventId")
            check(properties.message_id == payload["messageId"], "captured messageId")
            return body, properties
        time.sleep(1)
    raise SystemExit("FAIL capture event.published.v1")


def database_connection():
    url = os.environ["SALES_SERVICE_DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    connection = psycopg.connect(url, connect_timeout=3)
    connection.autocommit = True
    return connection


def wait_projection(connection, event_id, message_id):
    for _attempt in range(30):
        projection = connection.execute(
            "SELECT version, title, updated_at FROM sales.published_events "
            "WHERE event_id = %s",
            (event_id,),
        ).fetchone()
        inbox = connection.execute(
            "SELECT message_id FROM sales.inbox_messages WHERE message_id = %s",
            (message_id,),
        ).fetchone()
        if projection is not None and inbox is not None:
            return projection
        time.sleep(1)
    raise SystemExit("FAIL Sales persisted event.published.v1")


def wait_inbox(connection, message_id):
    for _attempt in range(30):
        row = connection.execute(
            "SELECT message_id FROM sales.inbox_messages WHERE message_id = %s",
            (message_id,),
        ).fetchone()
        if row is not None:
            return
        time.sleep(1)
    raise SystemExit("FAIL Sales consumed stale witness")


def verify_sales_consumer(channel, queue, event_id):
    body, properties = capture_message(channel, queue, event_id)
    payload = json.loads(body)
    with database_connection() as connection:
        before = wait_projection(connection, event_id, payload["messageId"])
        check(before[0] == payload["version"], "projected version")
        check(before[1] == payload["data"]["title"], "projected title")

        # Two broker deliveries with the same logical identity: no new Outbox.
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=ROUTING_KEY,
            body=body,
            properties=properties,
            mandatory=True,
        )

        # A later stale message is a FIFO witness that duplicate processing ended.
        stale = copy.deepcopy(payload)
        stale["messageId"] = str(uuid4())
        stale["version"] = payload["version"] - 1
        check(stale["version"] >= 1, "stale witness version")
        stale["data"]["title"] = "Versión desactualizada"
        stale_properties = copy.copy(properties)
        stale_properties.message_id = stale["messageId"]
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=ROUTING_KEY,
            body=json.dumps(stale, separators=(",", ":"), ensure_ascii=False).encode(),
            properties=stale_properties,
            mandatory=True,
        )
        wait_inbox(connection, stale["messageId"])

        duplicate_count = connection.execute(
            "SELECT count(*) FROM sales.inbox_messages WHERE message_id = %s",
            (payload["messageId"],),
        ).fetchone()[0]
        after = connection.execute(
            "SELECT version, title, updated_at FROM sales.published_events "
            "WHERE event_id = %s",
            (event_id,),
        ).fetchone()
        check(duplicate_count == 1, "single original Inbox after duplicate")
        check(after == before, "duplicate/stale deliveries have no projection effects")
    print("PASS Sales persisted event.published.v1 and deduplicated repeated messageId")


def run(client):
    def api(method, url, expected=200, token=None, key=None, body=None):
        headers = {"Authorization": "Bearer " + token} if token else {}
        if key:
            headers["Idempotency-Key"] = key
        response = client.request(method, url, headers=headers, json=body)
        check(
            response.status_code == expected,
            f"{method} {url}: HTTP {response.status_code}, expected {expected}",
        )
        return response.json()

    if sys.argv[1:] == ["register"]:
        for url in [IDENTITY + "/health", EVENT + "/v1/events", SALES + "/health"]:
            api("GET", url)
        check(api("GET", IDENTITY + "/.well-known/jwks.json")["keys"], "empty JWKS")
        for role in ("owner", "customer"):
            register(client, role)
        print("PASS availability, JWKS, customer registrations")
        return

    def login(role):
        values = {
            k: os.environ[f"ETAPA_G_{role}_{k.upper()}"] for k in ("email", "password")
        }
        return api("POST", IDENTITY + "/v1/auth/login", body=values)["accessToken"]

    owner, buyer = login("OWNER"), login("CUSTOMER")
    owner_roles = api("GET", IDENTITY + "/v1/users/me", token=owner)["roles"]
    check("EVENT_OWNER" in owner_roles, "owner role")
    start = datetime.now(UTC) + timedelta(days=1)
    draft = api(
        "POST",
        EVENT + "/v1/events",
        201,
        owner,
        body={
            "title": "Integración Etapa I",
            "description": "Prueba funcional",
            "startsAt": start.isoformat(),
            "endsAt": (start + timedelta(hours=2)).isoformat(),
            "venue": {"name": "Teatro", "city": "La Plata", "address": "Calle 1"},
        },
    )
    check(draft["status"] == "DRAFT", "draft")
    event = draft["id"]
    endpoint = EVENT + "/v1/events/" + event
    not_ready = api("POST", endpoint + "/publish", 409, owner)
    check(not_ready["code"] == "EVENT_NOT_READY", "negative readiness")
    inventory = api(
        "PUT",
        f"{SALES}/v1/events/{event}/inventory",
        token=owner,
        body={
            "zones": [
                {"code": "GA", "name": "General", "kind": "GENERAL", "capacity": 10}
            ],
        },
    )
    check(inventory["ready"] is True, "inventory")

    connection, channel, queue = open_capture()
    try:
        published = api("POST", endpoint + "/publish", token=owner)
        check(published["status"] == "PUBLISHED", "publish")
        verify_sales_consumer(channel, queue, event)
    finally:
        close_capture(connection, channel, queue)

    check(api("GET", endpoint)["status"] == "PUBLISHED", "public event")
    print("PASS DRAFT, real readiness before/after inventory, public PUBLISHED")
    reservation = api(
        "POST",
        SALES + "/v1/reservations",
        201,
        buyer,
        event + "-reserve",
        {
            "eventId": event,
            "selections": [{"zoneCode": "GA", "quantity": 2}],
        },
    )
    check(reservation["status"] == "HELD", "reservation")

    def purchase():
        return api(
            "POST",
            SALES + "/v1/purchases",
            201,
            buyer,
            event + "-buy",
            {"reservationId": reservation["id"]},
        )

    first = purchase()
    check(first["status"] == "CONFIRMED", "payment")
    tickets = {t["id"] for t in first["tickets"]}
    check(len(tickets) == 2, "issued tickets")
    replay = purchase()
    stored = api("GET", SALES + "/v1/purchases/" + first["id"], token=buyer)
    for result in (first, replay, stored):
        check(
            result["id"] == first["id"]
            and len(result["tickets"]) == 2
            and {t["id"] for t in result["tickets"]} == tickets,
            "duplicate tickets",
        )
    print(
        "PASS reservation, confirmed payment, replay and two persisted tickets; "
        f"purchase={first['id']}"
    )


if __name__ == "__main__":
    try:
        with httpx.Client(timeout=20, trust_env=False) as client:
            run(client)
    except Exception as exc:
        raise SystemExit("FAIL smoke: " + type(exc).__name__) from None
