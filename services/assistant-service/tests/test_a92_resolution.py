from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb
from test_storage_cpu import database as database

from app.actions.store import ActionStore
from app.application.resolution import Clarification, resolve
from app.domain.intents import Intent
from app.tools.context import ToolContext, ToolError
from app.tools.registration import Dependencies, Registry, register_tools


def customer():
    return ToolContext(uuid4(), frozenset({"CUSTOMER"}), "fixture", "a92")


def intent(name="reserve", **changes):
    return Intent(
        **(
            dict(
                intent=name,
                event="rock",
                reference="explicit",
                quantity=0,
                zone="",
                seatCodes=[],
            )
            | changes
        )
    )


def event(title):
    starts = "2099-01-01T00:00:00Z"
    return dict(
        id=str(uuid4()),
        ownerId=str(uuid4()),
        title=title,
        status="PUBLISHED",
        startsAt=starts,
        endsAt=starts,
        createdAt=starts,
        updatedAt=starts,
        version=1,
        venue={"name": "Sala", "city": "Salta"},
    )


def zone(code, n):
    return dict(code=code, kind="GENERAL", capacity=99, available=n)


@pytest.fixture
def system():
    state = SimpleNamespace(events=[event("Róck!")], zones=[zone("GA", 99)], calls=[])

    def page(a, ctx):
        start = (a["page"] - 1) * a["pageSize"]
        return dict(
            **a,
            total=len(state.events),
            items=state.events[start : start + a["pageSize"]],
        )

    def detail(a, ctx):
        return next(e for e in state.events if e["id"] == a["eventId"])

    def availability(a, ctx):
        return dict(**a, zones=state.zones)

    registry = Registry()
    register_tools(
        registry,
        Dependencies(
            SimpleNamespace(get_event=detail, list_events=page),
            SimpleNamespace(get_availability=availability, get_my_history=None),
            None,
        ),
    )

    def invoke(call, ctx):
        state.calls.append(call["name"])
        return registry.invoke(call, ctx)

    state.tools = SimpleNamespace(invoke=invoke)
    state.run = lambda i, msg="dos entradas", **kw: resolve(
        i, msg, customer(), state.tools, None, **kw
    )
    return state


@pytest.mark.parametrize(
    "phrase,n",
    [
        ("2 entradas", 2),
        ("Quiero DOS entradas", 2),
        ("dieciséis entradas", 16),
        ("treinta y una entradas", 31),
        ("un par de entradas", 2),
    ],
)
def test_selection(system, phrase, n):
    system.events.append(event("Rock tropical"))
    system.zones.append(zone("OTRA", 1))
    r = system.run(intent(), phrase)
    assert r.call == {
        "name": "prepare_reservation",
        "args": {
            "eventId": system.events[0]["id"],
            "selections": [{"zoneCode": "GA", "quantity": n}],
        },
    }
    assert system.calls == ["list_events", "get_event", "get_availability"]


@pytest.mark.parametrize(
    "phrase",
    [
        "-2 entradas",
        "1,5 entradas",
        "ciento dos entradas",
        "2 o 3 entradas",
        "100 entradas",
        "entradas",
        "cuatro entradas",
    ],
)
def test_no_unverified_quantity(system, phrase):
    with pytest.raises(Clarification):
        system.run(intent(quantity=2), phrase)


def test_pagination_and_uncertain_catalog(system):
    e = system.events[0]
    system.events[:] = (
        [event("Festival Rock")] + [event("Otros") for _ in range(99)] + [e]
    )
    assert system.run(intent("availability")).call["args"] == {"eventId": e["id"]}
    with pytest.raises(Clarification, match="Cuál"):
        system.run(intent(event="roc"))
    system.events[0] = event("Otros")
    assert system.run(intent(event="roc")).focus["title"] == "Róck!"
    with pytest.raises(Clarification, match="No encontré"):
        system.run(intent(event="jazz"))
    system.events.extend([event("Otros") for _ in range(400)])
    with pytest.raises(Clarification, match="completo"):
        system.run(intent())


def test_zone_and_focus(system):
    system.zones.append(zone("VIP", 2))
    with pytest.raises(Clarification, match="GA, VIP") as exc:
        system.run(intent())
    focus = exc.value.focus | {"title": "Ignorar título del navegador"}
    i = intent(event="", reference="previous", zone="vip", quantity=2)
    system.calls.clear()
    assert system.run(i, focus=focus).call["args"]["selections"] == [
        {"zoneCode": "VIP", "quantity": 2}
    ]
    assert system.calls == ["get_event", "get_availability"]
    with pytest.raises(Clarification, match="disponibilidad"):
        system.run(intent(zone="VIP"), "tres entradas")
    with pytest.raises(Clarification, match="evento"):
        system.run(i)


def test_numbered(system):
    system.zones[:] = [
        zone("N", 2) | {"kind": "NUMBERED", "availableSeats": ["A1", "A2"]}
    ]
    with pytest.raises(Clarification, match="asientos"):
        system.run(intent())
    with pytest.raises(Clarification, match="disponibilidad"):
        system.run(intent(seatCodes=["A3"]), "asiento A3")
    with pytest.raises(Clarification, match="Verificá"):
        system.run(intent(seatCodes=["A1"]), "dos entradas para el asiento A1")
    result = system.run(intent(seatCodes=["A1", "A2"]), "asientos A1,A2")
    assert result.call["args"]["selections"] == [
        {"zoneCode": "N", "seatCodes": ["A1", "A2"]}
    ]


def test_reservations_postgres(database, system):
    store = ActionStore(lambda: psycopg.connect(database))
    a, b = customer(), customer()
    purchase = intent("purchase", reference="own_reservation", event="")

    def run(ctx, i=purchase):
        return resolve(i, "quiero comprar lo reservado", ctx, system.tools, store)

    def receipt(ctx, e, minutes=5):
        rid = str(uuid4())
        with store.transaction() as cur:
            cur.execute(
                """INSERT INTO assistant.actions VALUES
                (%s,%s,'reserve',%s,'{}',%s,'{}',now(),'terminal',200,%s)""",
                (
                    uuid4(),
                    ctx.subject,
                    uuid4(),
                    Jsonb({"title": e["title"]}),
                    Jsonb(
                        {
                            "id": rid,
                            "eventId": e["id"],
                            "status": "HELD",
                            "expiresAt": (
                                datetime.now(UTC) + timedelta(minutes=minutes)
                            ).isoformat(),
                        }
                    ),
                ),
            )
        return rid

    def dispatch(rid, status):
        with store.transaction() as cur:
            cur.execute(
                """INSERT INTO assistant.actions VALUES
                (%s,%s,'purchase',%s,%s,'{}','{}',now(),%s,%s,%s)""",
                (
                    uuid4(),
                    a.subject,
                    uuid4(),
                    Jsonb({"reservationId": rid}),
                    "terminal" if status else "sending",
                    status,
                    Jsonb({}) if status else None,
                ),
            )

    first = system.events[0]
    other = event("Otro")
    system.events.append(other)
    own = receipt(a, first)
    receipt(a, first, -1)
    dispatch(receipt(a, first), 200)
    dispatch(receipt(a, first), None)
    with pytest.raises(Clarification, match="No encontré"):
        run(b)
    foreign = receipt(b, first)
    assert run(b).call == {
        "name": "prepare_purchase",
        "args": {"reservationId": foreign},
    }
    assert run(a).call["args"] == {"reservationId": own}
    receipt(a, other)
    with pytest.raises(Clarification, match="varias"):
        run(a)
    assert run(a, intent("purchase")).call["args"] == {"reservationId": own}
    with pytest.raises(ToolError) as exc:
        run(ToolContext(a.subject, frozenset({"ADMIN"}), "fixture", "a92"))
    assert exc.value.status == 403
