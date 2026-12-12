"""Sonda I4 para el host autorizado. Todo el tráfico de negocio pasa por Nginx."""

import json
import os
import secrets
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
CAT = json.loads((HERE / "catalogo.json").read_text())
IDENTITY = "/api/identity/v1"
EVENT = "/api/event/v1/events"
SALES = "/api/sales/v1"
REC = "/api/assistant/v1/assistant/recommendations"
NEUTRAL = "¿Qué actividad me recomendás para el fin de semana?"

INDEX_CHECK = """
import json, os, sys, time, psycopg
from app.adapters.embeddings import MODEL, REVISION
ids = json.load(sys.stdin)
deadline = time.monotonic() + 120 + int(os.getenv('ASSISTANT_SYNC_INTERVAL_SECONDS', '300'))
with psycopg.connect(os.environ['ASSISTANT_DATABASE_URL'], autocommit=True) as c:
    while time.monotonic() < deadline:
        n, = c.execute(
            'SELECT count(*) FROM assistant.catalog_vectors v '
            'JOIN assistant.catalog_sync s USING (model, revision) '
            'WHERE v.model=%s AND v.revision=%s AND v.event_id=ANY(%s::uuid[])',
            (MODEL, REVISION, ids),
        ).fetchone()
        if n == len(ids):
            print('PASS índice sincronizado:', n, 'eventos; revisión', REVISION)
            break
        time.sleep(5)
    else:
        sys.exit('FAIL índice incompleto: %d/%d' % (n, len(ids)))
"""


def check(ok, message):
    if not ok:
        raise SystemExit(f"FAIL {message}")


def api(method, path, body=None, token=None, expected=(200,), key=None):
    conn = HTTPConnection("127.0.0.1", int(os.environ["WEB_PORT"]), timeout=30)
    headers = {"Content-Type": "application/json", "X-Correlation-ID": str(uuid4())}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    try:
        conn.request(method, path, None if body is None else json.dumps(body), headers)
        res = conn.getresponse()
        payload = res.read()
        check(res.status in expected, f"{method} {path.split('?')[0]} HTTP {res.status}")
        return json.loads(payload)
    finally:
        conn.close()


def login(account):
    return api("POST", IDENTITY + "/auth/login", account)["accessToken"]


def register(account, repeat=False):
    api(
        "POST",
        IDENTITY + "/auth/register",
        account | {"displayName": "Demo I4"},
        expected=(201, 409) if repeat else (201,),
    )
    return login(account)


def customer():
    return register(
        {"email": f"i4-{uuid4().hex}@example.com", "password": secrets.token_hex(32)}
    )


def list_events(token=None):
    rows, page = [], 1
    while True:
        suffix = "&mine=true" if token else ""
        data = api("GET", f"{EVENT}?page={page}&pageSize=100{suffix}", token=token)
        rows.extend(data["items"])
        if len(rows) >= data["total"]:
            return rows
        check(data["items"], "paginación inconsistente")
        page += 1


def availability(eid):
    zones = api("GET", f"{SALES}/events/{eid}/availability")["zones"]
    return next(zone["available"] for zone in zones if zone["code"] == "GA")


def seed(directory):
    owner_file = directory / "i4-owner.secret"
    if not owner_file.exists():
        with owner_file.open("x") as handle:
            handle.write(secrets.token_hex(32))
    owner = {
        "email": f"i4-{os.environ['IDENTITY_B6_RUN_ID']}@example.com",
        "password": owner_file.read_text(),
    }
    token = register(owner, repeat=True)
    if "EVENT_OWNER" not in api("GET", IDENTITY + "/users/me", token=token)["roles"]:
        subprocess.run(
            ["bash", str(HERE / "run.sh"), "organizer"],
            env=os.environ | {"ETAPA_G_OWNER_EMAIL": owner["email"]},
            check=True,
        )
        token = login(owner)
    own = {event["title"]: event for event in list_events(token)}
    ids = []
    base = datetime.now(timezone(timedelta(hours=-3))) + timedelta(days=45)
    for n, (title, description, venue, city, hour) in enumerate(CAT):
        event = own.get(title)
        if not event:
            start = (base + timedelta(days=n)).replace(
                hour=hour, minute=0, second=0, microsecond=0
            )
            event = api(
                "POST",
                EVENT,
                {
                    "title": title,
                    "description": description,
                    "startsAt": start.isoformat(),
                    "endsAt": (start + timedelta(hours=2)).isoformat(),
                    "venue": {"name": venue, "city": city},
                },
                token,
                (201,),
            )
        eid = event["id"]
        if event["status"] == "DRAFT":
            stock = api(
                "PUT",
                f"{SALES}/events/{eid}/inventory",
                {
                    "zones": [
                        {
                            "code": "GA",
                            "kind": "GENERAL",
                            "name": "General",
                            "capacity": 180,
                        }
                    ]
                },
                token,
            )
            check(stock["ready"], f"inventario {title}")
            api("POST", f"{EVENT}/{eid}/publish", token=token)
        public = api("GET", f"{EVENT}/{eid}")
        free = availability(eid)
        check(public["status"] == "PUBLISHED" and free > 0, title)
        ids.append(eid)
        print(f"{title} | {city} | {public['startsAt']} | disponibles: {free}")
    public_ids = {event["id"] for event in list_events()}
    check(set(ids) <= public_ids, "listado público incompleto")
    (directory / "i4-events.json").write_text(json.dumps(ids))
    print("Esperando la sincronización del índice semántico…")
    subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            os.environ["I4_ASSISTANT"],
            "python",
            "-c",
            INDEX_CHECK,
        ],
        input=json.dumps(ids),
        text=True,
        check=True,
    )


def recommend(token, query, prefs=(), signals=("query",)):
    result = api(
        "POST", REC, {"query": query, "preferences": list(prefs), "limit": 3}, token
    )
    titles = [item["title"] for item in result["items"]]
    print(
        json.dumps(
            {
                "consulta": query,
                "preferencias": prefs,
                "orden": titles,
                "señales": result["signals"],
                "avisos": result["warnings"],
            },
            ensure_ascii=False,
        )
    )
    check(
        len(titles) == 3
        and set(result["signals"]) == set(signals)
        and not result["warnings"],
        "top 3, señales y avisos",
    )
    return titles


def buy(token, eid):
    free = availability(eid)
    held = api(
        "POST",
        SALES + "/reservations",
        {"eventId": eid, "selections": [{"zoneCode": "GA", "quantity": 1}]},
        token,
        (201,),
        str(uuid4()),
    )
    check(held["status"] == "HELD", "reserva")
    key = str(uuid4())

    def purchase():
        return api(
            "POST",
            SALES + "/purchases",
            {"reservationId": held["id"]},
            token,
            (201,),
            key,
        )

    first = purchase()
    check(first["status"] == "CONFIRMED", "pago")
    check(
        first == purchase()
        and len(first["tickets"]) == 1
        and first["tickets"][0]["eventId"] == eid,
        "replay y ticket",
    )
    check(availability(eid) == free - 1, "stock tras replay")
    return first


def validate(directory):
    CAT_IDS = json.loads((directory / "i4-events.json").read_text())
    expected = [row[0] for row in CAT]
    titles = {
        event["id"]: event["title"]
        for event in list_events()
        if event["id"] in CAT_IDS
    }
    check([titles.get(i) for i in CAT_IDS] == expected, "orden del catálogo")
    buyer, rival, stranger = customer(), customer(), customer()
    history = SALES + "/purchases?limit=20"
    own_history = lambda token: {p["id"] for p in api("GET", history, token=token)["items"]}
    check(not own_history(buyer), "historial inicial")

    cases = [
        ("Quiero escuchar música en vivo", (0, 1, 2, 3, 4, 5, 13)),
        ("Quiero salir con mis hijos", (8, 12, 13, 14)),
        ("Me gusta la música tranquila", (2, 3, 5, 13)),
        ("Quiero ver un partido", (6, 7)),
        ("I want to listen to rock music", (0, 1)),
        ("Quiero divertirme y reírme", (10, 11, 14)),
    ]
    failures = [
        f"semántica: {query}"
        for query, relevant in cases
        if not set(recommend(buyer, query)).intersection(expected[i] for i in relevant)
    ]
    check(not failures, "; ".join(failures))
    print("PASS consultas semánticas")

    quiet = "Cuarteto de cuerdas, Mozart y violines"
    sporty = "Fútbol de clubes, hinchadas y goles"
    pref_quiet = recommend(buyer, NEUTRAL, [quiet], ("query", "preferences"))
    pref_sport = recommend(buyer, NEUTRAL, [sporty], ("query", "preferences"))
    check(pref_quiet != pref_sport, "preferencias: mismo orden")
    print("PASS preferencias explícitas")

    buyer_purchases = [buy(buyer, CAT_IDS[i])["id"] for i in (2, 3)]
    rival_purchases = [buy(rival, CAT_IDS[i])["id"] for i in (6, 7)]
    quiet_order = recommend(buyer, NEUTRAL, signals=("query", "history"))
    sport_order = recommend(rival, NEUTRAL, signals=("query", "history"))
    check(quiet_order != sport_order, "historial: mismo orden con historiales opuestos")
    check(
        set(quiet_order).intersection(expected[i] for i in (2, 3)),
        "historial: música no aparece en el top 3",
    )
    check(
        set(sport_order).intersection(expected[i] for i in (6, 7)),
        "historial: deporte no aparece en el top 3",
    )
    print("PASS historiales contrastantes modifican el orden")

    theater = buy(buyer, CAT_IDS[9])
    buyer_purchases.append(theater["id"])
    detail = api("GET", SALES + f"/purchases/{theater['id']}", token=buyer)
    check(
        detail["id"] == theater["id"]
        and {t["id"] for t in detail["tickets"]} == {t["id"] for t in theater["tickets"]},
        "detalle de compra",
    )
    check(own_history(buyer) == set(buyer_purchases) and len(buyer_purchases) == 3, "historial propio")
    check(own_history(rival) == set(rival_purchases), "historial ajeno")
    check(not own_history(stranger) and set(buyer_purchases).isdisjoint(rival_purchases), "aislamiento")
    print("PASS reserva, compra, replay, ticket, detalle e historiales aislados")


if __name__ == "__main__":
    {"demo": seed, "i4": validate}[sys.argv[1]](Path(sys.argv[2]))
