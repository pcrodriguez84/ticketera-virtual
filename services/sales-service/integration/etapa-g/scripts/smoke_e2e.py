"""End-to-end smoke for the isolated Sales + Identity + Event environment.

Only HTTP is used against the services. Direct PostgreSQL access is limited to
negative isolation checks with the dedicated runtime roles and to verify the
Event outbox row; the Sales service itself never reads Identity/Event tables.
"""

import json
import os
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import psycopg
from psycopg import errors as pg_errors

IDENTITY = os.environ["ETAPA_G_IDENTITY_BASE_URL"].rstrip("/")
EVENT = os.environ["ETAPA_G_EVENT_BASE_URL"].rstrip("/")
SALES = os.environ["ETAPA_G_SALES_BASE_URL"].rstrip("/")
SERVICE_TOKEN = os.environ["ETAPA_G_SERVICE_TOKEN"]
RUN_ID = os.environ["ETAPA_G_RUN_ID"]

PASSES: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def pass_step(name: str) -> None:
    PASSES.append(name)
    print(f"PASS {name}", flush=True)


def request(
    client: httpx.Client,
    method: str,
    url: str,
    expected: int | tuple[int, ...],
    *,
    token: str | None = None,
    headers: dict[str, str] | None = None,
    body: dict | None = None,
) -> httpx.Response:
    expected_statuses = (expected,) if isinstance(expected, int) else expected
    request_headers = {"Accept": "application/json"}
    if token is not None:
        request_headers["Authorization"] = f"Bearer {token}"
    if headers:
        request_headers.update(headers)
    response = client.request(method, url, headers=request_headers, json=body)
    if response.status_code not in expected_statuses:
        raise AssertionError(
            f"{method} {url} expected {expected_statuses}, "
            f"got {response.status_code}: {response.text}"
        )
    return response


def error_body(response: httpx.Response) -> dict:
    body = response.json()
    check(isinstance(body.get("code"), str), "error response has no code")
    check(isinstance(body.get("correlationId"), str), "error has no correlationId")
    return body


def wait_http(client: httpx.Client, url: str, name: str) -> None:
    last_error = "no response"
    for _ in range(90):
        try:
            response = client.get(url, timeout=2)
            if response.status_code == 200:
                return
            last_error = f"status {response.status_code}"
        except Exception as exc:  # noqa: BLE001 - diagnostic only
            last_error = type(exc).__name__
        time.sleep(1)
    raise AssertionError(f"{name} did not become healthy: {last_error}")


def login(client: httpx.Client, key: str) -> str:
    email = os.environ[f"ETAPA_G_{key.upper()}_EMAIL"]
    password = os.environ[f"ETAPA_G_{key.upper()}_PASSWORD"]
    response = request(
        client,
        "POST",
        f"{IDENTITY}/v1/auth/login",
        (200,),
        body={"email": email, "password": password},
    )
    token = response.json().get("accessToken")
    check(isinstance(token, str) and token.count(".") == 2, f"invalid {key} token")
    return token


def unverified_claims(token: str) -> dict:
    return jwt.decode(
        token,
        options={
            "verify_signature": False,
            "verify_aud": False,
            "verify_exp": False,
        },
    )


def iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def isolation_checks() -> None:
    admin_url = os.environ["ETAPA_G_POSTGRES_ADMIN_URL"]
    sales_url = os.environ["ETAPA_G_SALES_APP_URL"]
    event_url = os.environ["ETAPA_G_EVENT_APP_URL"]

    with psycopg.connect(admin_url) as conn:
        schemas = {
            row[0]
            for row in conn.execute(
                "SELECT schema_name FROM information_schema.schemata"
            ).fetchall()
        }
        check({"sales", "events"} <= schemas, "missing service schema")
        check(
            not conn.execute(
                "SELECT has_database_privilege('sales_app', 'event_service', 'CONNECT')"
            ).fetchone()[0],
            "sales_app can connect to the Event database",
        )
        check(
            not conn.execute(
                "SELECT has_database_privilege('event_app', 'sales_service', 'CONNECT')"
            ).fetchone()[0],
            "event_app can connect to the Sales database",
        )
        check(
            not conn.execute(
                "SELECT has_schema_privilege('sales_app', 'events', 'USAGE')"
            ).fetchone()[0],
            "sales_app has Event schema usage",
        )
        check(
            not conn.execute(
                "SELECT has_schema_privilege('event_app', 'sales', 'USAGE')"
            ).fetchone()[0],
            "event_app has Sales schema usage",
        )
        check(
            not conn.execute(
                "SELECT has_schema_privilege('sales_app', 'sales', 'CREATE')"
            ).fetchone()[0],
            "sales_app can create in its runtime schema",
        )
        check(
            not conn.execute(
                "SELECT has_schema_privilege('event_app', 'events', 'CREATE')"
            ).fetchone()[0],
            "event_app can create in its runtime schema",
        )
        check(
            conn.execute(
                "SELECT has_schema_privilege('sales_app', 'sales', 'USAGE')"
            ).fetchone()[0],
            "sales_app lacks usage on its own schema",
        )
        check(
            conn.execute(
                "SELECT has_schema_privilege('event_app', 'events', 'USAGE')"
            ).fetchone()[0],
            "event_app lacks usage on its own schema",
        )

    with psycopg.connect(sales_url) as conn:
        count = conn.execute("SELECT count(*) FROM sales.event_inventories").fetchone()[
            0
        ]
        check(count >= 1, "sales_app cannot read its own inventory")
    with psycopg.connect(sales_url) as conn:
        try:
            conn.execute("SELECT count(*) FROM events.events").fetchone()
        except pg_errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("sales_app can read events.events")

    with psycopg.connect(event_url) as conn:
        count = conn.execute("SELECT count(*) FROM events.events").fetchone()[0]
        check(count >= 1, "event_app cannot read its own events")
    with psycopg.connect(event_url) as conn:
        try:
            conn.execute("SELECT count(*) FROM sales.event_inventories").fetchone()
        except pg_errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("event_app can read sales.event_inventories")

    pass_step("runtime database roles are isolated")


def outbox_check(event_id: str) -> None:
    with psycopg.connect(os.environ["ETAPA_G_EVENT_APP_URL"]) as conn:
        rows = conn.execute(
            "SELECT status FROM events.outbox_messages WHERE aggregate_id = %s",
            (event_id,),
        ).fetchall()
    check(len(rows) == 1, "expected exactly one outbox message")
    check(rows[0][0] == "PENDING", f"unexpected outbox status {rows[0][0]}")
    pass_step("Event publication wrote a pending outbox row (worker not run)")


def main() -> None:
    with httpx.Client(timeout=20) as client:
        wait_http(client, f"{IDENTITY}/health", "Identity")
        wait_http(client, f"{EVENT}/health", "Event")
        wait_http(client, f"{SALES}/health", "Sales")

        jwks = request(client, "GET", f"{IDENTITY}/.well-known/jwks.json", 200).json()
        check(bool(jwks.get("keys")), "empty JWKS")
        jwks_kids = {key["kid"] for key in jwks["keys"]}
        pass_step("Identity health and JWKS")

        service_header = jwt.get_unverified_header(SERVICE_TOKEN)
        check(
            service_header.get("kid") in jwks_kids,
            "service token kid is not in JWKS",
        )
        service_claims = unverified_claims(SERVICE_TOKEN)
        check(service_claims.get("iss") == "ticketera-identity", "bad service issuer")
        check(service_claims.get("aud") == "ticketera-internal", "bad service audience")
        check(service_claims.get("roles") == ["SERVICE"], "bad service roles")
        check(bool(service_claims.get("sub")), "missing service subject")
        pass_step("service token contract")

        owner = login(client, "owner")
        customer = login(client, "customer")
        other = login(client, "other")
        customer_id = request(
            client, "GET", f"{IDENTITY}/v1/users/me", 200, token=customer
        ).json()["id"]
        owner_claims = unverified_claims(owner)
        check(owner_claims.get("aud") == "ticketera-api", "bad user audience")
        check(
            {"CUSTOMER", "EVENT_OWNER"} <= set(owner_claims.get("roles", [])),
            "owner lacks EVENT_OWNER",
        )
        other_claims = unverified_claims(other)
        check(
            "EVENT_OWNER" in other_claims.get("roles", []),
            "other lacks EVENT_OWNER",
        )
        pass_step("real Identity users and roles")

        me = request(client, "GET", f"{IDENTITY}/v1/users/me", 200, token=owner)
        check("EVENT_OWNER" in me.json()["roles"], "Identity did not expose new role")
        pass_step("Identity profile reflects assigned role")

        now = datetime.now(UTC)
        event_body = {
            "title": f"Etapa G {RUN_ID[:8]}",
            "description": "Aislamiento Identity + Event + Sales",
            "startsAt": iso(now + timedelta(days=1)),
            "endsAt": iso(now + timedelta(days=1, hours=2)),
            "venue": {
                "name": "Teatro Etapa G",
                "city": "Buenos Aires",
                "address": "Av. Test 123",
            },
        }

        correlation = "etapa-g-unauthorized-create"
        response = request(
            client,
            "POST",
            f"{EVENT}/v1/events",
            (401,),
            headers={"X-Correlation-ID": correlation},
            body=event_body,
        )
        check(error_body(response)["correlationId"] == correlation, "correlation lost")
        pass_step("unauthenticated Event creation rejected")

        request(
            client,
            "POST",
            f"{EVENT}/v1/events",
            (403,),
            token=customer,
            body=event_body,
        )
        pass_step("CUSTOMER cannot create events")

        created = request(
            client, "POST", f"{EVENT}/v1/events", (201,), token=owner, body=event_body
        ).json()
        event_id = created["id"]
        check(created["ownerId"] == me.json()["id"], "event owner mismatch")
        check(created["status"] == "DRAFT", "event is not DRAFT")
        check(created["version"] == 1, "event version is not 1")
        pass_step("owner creates a draft event")

        request(client, "GET", f"{EVENT}/v1/events/{event_id}", (403,))
        request(client, "GET", f"{EVENT}/v1/events/{event_id}", (200,), token=owner)
        pass_step("draft event visibility")

        request(client, "GET", f"{EVENT}/internal/v1/events/{event_id}", (401,))
        request(
            client, "GET", f"{EVENT}/internal/v1/events/{event_id}", (401,), token=owner
        )
        internal = request(
            client,
            "GET",
            f"{EVENT}/internal/v1/events/{event_id}",
            (200,),
            token=SERVICE_TOKEN,
        ).json()
        check(
            internal["id"] == event_id and internal["status"] == "DRAFT",
            "internal Event contract mismatch",
        )
        pass_step("Event internal contract and service authorization")

        request(
            client,
            "GET",
            f"{SALES}/internal/v1/events/{event_id}/inventory-readiness",
            (401,),
        )
        request(
            client,
            "GET",
            f"{SALES}/internal/v1/events/{event_id}/inventory-readiness",
            (401,),
            token=customer,
        )
        not_ready = request(
            client,
            "GET",
            f"{SALES}/internal/v1/events/{event_id}/inventory-readiness",
            (200,),
            token=SERVICE_TOKEN,
        ).json()
        check(not_ready["ready"] is False, "readiness should start false")
        check(
            "inventory_not_configured" in not_ready["reasons"],
            "missing inventory_not_configured reason",
        )
        pass_step("Sales internal readiness contract and service authorization")

        inventory_body = {
            "zones": [
                {
                    "code": "GA",
                    "name": "General",
                    "kind": "GENERAL",
                    "capacity": 10,
                },
                {
                    "code": "VIP",
                    "name": "VIP",
                    "kind": "NUMBERED",
                    "capacity": 2,
                    "seats": ["A1", "A2"],
                },
            ]
        }
        request(
            client,
            "PUT",
            f"{SALES}/v1/events/{event_id}/inventory",
            (403,),
            token=customer,
            body=inventory_body,
        )
        request(
            client,
            "PUT",
            f"{SALES}/v1/events/{event_id}/inventory",
            (403,),
            token=other,
            body=inventory_body,
        )
        inventory = request(
            client,
            "PUT",
            f"{SALES}/v1/events/{event_id}/inventory",
            (200,),
            token=owner,
            body=inventory_body,
        ).json()
        check(inventory["ready"] is True, "inventory is not ready")
        check({zone["code"] for zone in inventory["zones"]} == {"GA", "VIP"}, "zones")
        pass_step("Sales inventory authorization and creation")

        availability = request(
            client, "GET", f"{SALES}/v1/events/{event_id}/availability", 200
        ).json()
        zones = {zone["code"]: zone for zone in availability["zones"]}
        check(zones["GA"]["available"] == 10, "GA availability")
        check(zones["VIP"]["available"] == 2, "VIP availability")
        check(zones["VIP"]["availableSeats"] == ["A1", "A2"], "VIP seats")
        pass_step("public availability after inventory")

        request(
            client,
            "POST",
            f"{EVENT}/v1/events/{event_id}/publish",
            (403,),
            token=customer,
        )
        published = request(
            client,
            "POST",
            f"{EVENT}/v1/events/{event_id}/publish",
            (200,),
            token=owner,
            headers={"X-Correlation-ID": "etapa-g-publish"},
        ).json()
        check(published["status"] == "PUBLISHED", "event was not published")
        check(published["version"] == 2, "publish did not bump version")
        check(published["publishedAt"] is not None, "publishedAt missing")
        replay = request(
            client,
            "POST",
            f"{EVENT}/v1/events/{event_id}/publish",
            (200,),
            token=owner,
        ).json()
        check(replay["version"] == 2, "publish replay bumped version")
        pass_step("Event publish calls Sales readiness and is idempotent")

        outbox_check(event_id)

        internal = request(
            client,
            "GET",
            f"{EVENT}/internal/v1/events/{event_id}",
            (200,),
            token=SERVICE_TOKEN,
        ).json()
        check(internal["status"] == "PUBLISHED", "internal status after publish")

        reservation_body = {
            "eventId": event_id,
            "selections": [
                {"zoneCode": "GA", "quantity": 2},
                {"zoneCode": "VIP", "seatCodes": ["A1"]},
            ],
        }
        request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (422,),
            token=customer,
            body=reservation_body,
        )
        request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (401,),
            headers={"Idempotency-Key": "reservation-unauthorized"},
            body=reservation_body,
        )
        reservation_key = f"reservation-{RUN_ID[:12]}"
        reservation = request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (201,),
            token=customer,
            headers={"Idempotency-Key": reservation_key},
            body=reservation_body,
        ).json()
        reservation_id = reservation["id"]
        check(reservation["status"] == "HELD", "reservation is not HELD")
        check(
            reservation["customerId"] == customer_id,
            "reservation customer mismatch",
        )
        replay_reservation = request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (201,),
            token=customer,
            headers={"Idempotency-Key": reservation_key},
            body=reservation_body,
        ).json()
        check(replay_reservation["id"] == reservation_id, "reservation replay id")
        reused = request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (409,),
            token=customer,
            headers={"Idempotency-Key": reservation_key},
            body={
                "eventId": event_id,
                "selections": [{"zoneCode": "GA", "quantity": 1}],
            },
        )
        check(
            error_body(reused)["code"] == "IDEMPOTENCY_KEY_REUSED",
            "reservation key reuse code",
        )
        pass_step("reservation idempotency and conflicts")

        availability = request(
            client, "GET", f"{SALES}/v1/events/{event_id}/availability", 200
        ).json()
        zones = {zone["code"]: zone for zone in availability["zones"]}
        check(zones["GA"]["available"] == 8, "GA availability after hold")
        check(zones["VIP"]["availableSeats"] == ["A2"], "VIP seats after hold")

        seat_taken = request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (409,),
            token=customer,
            headers={"Idempotency-Key": f"seat-taken-{RUN_ID[:12]}"},
            body={
                "eventId": event_id,
                "selections": [{"zoneCode": "VIP", "seatCodes": ["A1"]}],
            },
        )
        check(error_body(seat_taken)["code"] == "SEAT_UNAVAILABLE", "seat conflict")
        capacity = request(
            client,
            "POST",
            f"{SALES}/v1/reservations",
            (409,),
            token=customer,
            headers={"Idempotency-Key": f"capacity-{RUN_ID[:12]}"},
            body={
                "eventId": event_id,
                "selections": [{"zoneCode": "GA", "quantity": 100}],
            },
        )
        check(error_body(capacity)["code"] == "INSUFFICIENT_CAPACITY", "capacity error")
        pass_step("reservation inventory conflicts")

        purchase_body = {"reservationId": reservation_id}
        request(
            client,
            "POST",
            f"{SALES}/v1/purchases",
            (403,),
            token=other,
            headers={"Idempotency-Key": f"other-{RUN_ID[:12]}"},
            body=purchase_body,
        )
        request(
            client,
            "POST",
            f"{SALES}/v1/purchases",
            (422,),
            token=customer,
            body=purchase_body,
        )
        purchase_key = f"purchase-{RUN_ID[:12]}"
        purchase = request(
            client,
            "POST",
            f"{SALES}/v1/purchases",
            (201,),
            token=customer,
            headers={"Idempotency-Key": purchase_key},
            body=purchase_body,
        ).json()
        purchase_id = purchase["id"]
        check(purchase["status"] == "CONFIRMED", "purchase is not CONFIRMED")
        check(len(purchase["tickets"]) == 3, "unexpected ticket count")
        check(
            sum(1 for ticket in purchase["tickets"] if ticket["zoneCode"] == "GA") == 2,
            "GA ticket count",
        )
        vip_tickets = [
            ticket for ticket in purchase["tickets"] if ticket["zoneCode"] == "VIP"
        ]
        check(
            len(vip_tickets) == 1 and vip_tickets[0]["seatCode"] == "A1",
            "VIP ticket",
        )
        replay_purchase = request(
            client,
            "POST",
            f"{SALES}/v1/purchases",
            (201,),
            token=customer,
            headers={"Idempotency-Key": purchase_key},
            body=purchase_body,
        ).json()
        check(replay_purchase["id"] == purchase_id, "purchase replay id")
        reused = request(
            client,
            "POST",
            f"{SALES}/v1/purchases",
            (409,),
            token=customer,
            headers={"Idempotency-Key": purchase_key},
            body={"reservationId": str(uuid.uuid4())},
        )
        check(
            error_body(reused)["code"] == "IDEMPOTENCY_KEY_REUSED",
            "purchase key reuse code",
        )
        pass_step("purchase idempotency and ticket contract")

        fetched = request(
            client, "GET", f"{SALES}/v1/purchases/{purchase_id}", 200, token=customer
        ).json()
        check(fetched["id"] == purchase_id, "purchase fetch")
        request(
            client,
            "GET",
            f"{SALES}/v1/purchases/{purchase_id}",
            (403,),
            token=other,
        )
        request(
            client,
            "GET",
            f"{SALES}/v1/purchases/{purchase_id}",
            (403,),
            token=owner,
        )
        pass_step("purchase visibility authorization")

        availability = request(
            client, "GET", f"{SALES}/v1/events/{event_id}/availability", 200
        ).json()
        zones = {zone["code"]: zone for zone in availability["zones"]}
        check(zones["GA"]["available"] == 8, "GA availability after purchase")
        check(zones["VIP"]["availableSeats"] == ["A2"], "VIP seats after purchase")
        pass_step("availability after purchase")

        isolation_checks()

    print(
        json.dumps(
            {
                "result": "PASS",
                "checks": len(PASSES),
                "eventId": event_id,
                "reservationId": reservation_id,
                "purchaseId": purchase_id,
            },
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - fail the smoke with context
        print(f"FAIL {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        raise
