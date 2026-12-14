"""Resolución local: lecturas autorizadas y argumentos para el registro de A9.3."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.actions.preparation import authorize
from app.domain.intents import Intent
from app.tools.context import ToolError


class Clarification(ValueError):
    """No hay selección inequívoca; nunca contiene una llamada de herramienta."""

    def __init__(self, message, focus=None):
        super().__init__(message)
        self.focus = focus


@dataclass(frozen=True)
class Resolved:
    call: dict
    focus: dict | None = None


def normalized(value):
    plain = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[^\W_]+", plain))


def _future(event):
    return datetime.fromisoformat(event["startsAt"]) > datetime.now(UTC)


def _find(invoke, hint):
    key = normalized(hint)
    if not key:
        raise Clarification("¿Qué evento te interesa?")
    seen = set()
    matches = []
    total = None
    for page in range(1, 6):
        data = invoke("list_events", {"page": page, "pageSize": 100})
        if total is None:
            total = data["total"]
        items = data["items"]
        if total != data["total"] or len(items) != min(100, total - len(seen)):
            break
        for event in items:
            if event["id"] in seen:
                raise Clarification("El catálogo cambió. Volvé a consultar.")
            seen.add(event["id"])
            if _future(event) and key in normalized(event["title"]):
                matches.append(event)
        if len(seen) == total:
            exact = [e for e in matches if normalized(e["title"]) == key]
            options = exact or matches
            if len(options) == 1:
                return options[0]
            if options:
                labels = [f"{e['title']} ({e['startsAt']})" for e in options[:4]]
                raise Clarification("¿Cuál de estos eventos? " + "; ".join(labels))
            raise Clarification("No encontré un evento vigente con ese nombre.")
    raise Clarification("No pude verificar el catálogo completo; elegí una tarjeta.")


def _event(invoke, intent, focus):
    if intent.reference == "explicit":
        selected = _find(invoke, intent.event)
        event_id = selected["id"]
    elif intent.reference == "previous" and isinstance(focus, dict):
        try:
            event_id = str(UUID(str(focus.get("eventId"))))
        except ValueError:
            raise Clarification("¿A qué evento te referís?") from None
        selected = None
    else:
        raise Clarification("¿A qué evento te referís?")
    try:
        event = invoke("get_event", {"eventId": event_id})
    except ToolError as exc:
        if exc.status == 404:
            raise Clarification(
                "El evento ya no está disponible. Elegí otro."
            ) from None
        raise
    if not _future(event) or (selected and selected["title"] != event["title"]):
        raise Clarification("El evento cambió o ya no es futuro. Elegí otro evento.")
    return {"eventId": event["id"], "title": event["title"]}


_NUMBERS = dict.fromkeys(("un", "una", "uno"), 1) | {"un par de": 2}
_NUMBERS.update(
    zip(
        "dos tres cuatro cinco seis siete ocho nueve diez once doce "
        "trece catorce quince "
        "dieciseis diecisiete dieciocho diecinueve veinte".split(),
        range(2, 21),
        strict=True,
    )
)
for tens, word in enumerate(
    "veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa".split(), 2
):
    _NUMBERS[word] = tens * 10
    for unit in (
        "un",
        "una",
        "uno",
        "dos",
        "tres",
        "cuatro",
        "cinco",
        "seis",
        "siete",
        "ocho",
        "nueve",
    ):
        _NUMBERS[("veinti" if tens == 2 else word + " y ") + unit] = (
            tens * 10 + _NUMBERS[unit]
        )
_NUMBER = "|".join(sorted(_NUMBERS, key=len, reverse=True))
_QUANTITY = re.compile(
    rf"(?<![\w.,+/-])([1-9][0-9]?|{_NUMBER})"
    r"(?=\s+(?:entradas?|boletos?|tickets?|lugares?|asientos?|butacas?)\b)"
)


def _quantity(message, proposed):
    # Conservar signos y separadores decimales: «-2» y «1,5» no son enteros.
    text = unicodedata.normalize("NFKD", message.lower().strip().rstrip(".?!"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    if text in _NUMBERS or re.fullmatch(r"[1-9][0-9]?", text):
        text += " entradas"
    found = list(_QUANTITY.finditer(text))
    if len(found) != 1:
        return None
    match = found[0]
    prefix = text[: match.start()].rstrip()
    if re.search(rf"\b(?:\d+|{_NUMBER}|cien|ciento|mil|menos|entre|o|y|a)$", prefix):
        return None
    raw = match[1]
    value = int(raw) if raw.isdigit() else _NUMBERS[raw]
    return value if proposed in (0, value) else None


def resolve(intent: Intent, message, ctx, tools, store, *, focus=None):
    """Devuelve una lectura o preparación permitida; nunca envía la propuesta."""
    authorize(ctx)

    def invoke(name, args):
        return tools.invoke({"name": name, "args": args}, ctx)

    if intent.intent not in {"availability", "reserve", "purchase"}:
        raise Clarification("¿Querés consultar disponibilidad, reservar o comprar?")
    if intent.intent == "purchase":
        selected = None
        if intent.reference in ("explicit", "previous"):
            selected = _event(invoke, intent, focus)
        rows = store.eligible(ctx, selected["eventId"] if selected else None)
        if not rows:
            raise Clarification("No encontré una reserva propia elegible.")
        if len(rows) != 1:
            titles = "; ".join(r["title"] for r in rows)
            raise Clarification(
                f"Tenés varias reservas. Indicá el evento o elegí su tarjeta: {titles}."
            )
        return Resolved(
            {"name": "prepare_purchase", "args": {"reservationId": rows[0]["id"]}},
            selected,
        )

    selected = _event(invoke, intent, focus)
    args = {"eventId": selected["eventId"]}
    if intent.intent == "availability":
        return Resolved({"name": "get_availability", "args": args}, selected)
    zones = invoke("get_availability", args)["zones"]
    quantity = _quantity(message, intent.quantity)
    seats = intent.seatCodes
    if seats and (
        (quantity is not None and quantity != len(seats))
        or (intent.quantity and quantity is None)
        or not set(seats).issubset(re.findall(r"[\w-]+", message))
    ):
        raise Clarification("Verificá la cantidad y los asientos.", selected)
    if intent.zone:
        codes = [z for z in zones if z["code"].casefold() == intent.zone.casefold()]
        hint = normalized(intent.zone)
        kind = {"numerada": "numbered", "numerado": "numbered"}.get(hint, hint)
        zones = codes or [z for z in zones if normalized(z["kind"]) == kind]
    valid = [
        z
        for z in zones
        if z["available"] >= (len(seats) or quantity or 1)
        and (
            not seats
            or (
                z["kind"] == "NUMBERED"
                and set(seats) <= set(z.get("availableSeats") or [])
            )
        )
    ]
    if not valid:
        raise Clarification("No hay disponibilidad para esa selección.", selected)
    if len(valid) != 1:
        raise Clarification(
            "¿En qué zona? " + ", ".join(z["code"] for z in valid), selected
        )
    zone = valid[0]
    selection = {"zoneCode": zone["code"]}
    if zone["kind"] == "NUMBERED":
        if not seats:
            raise Clarification("Indicá los asientos de la zona numerada.", selected)
        selection["seatCodes"] = seats
    elif quantity is not None:
        selection["quantity"] = quantity
    else:
        raise Clarification(
            "¿Cuántas entradas? Indicá una cantidad de 1 a 99.", selected
        )
    return Resolved(
        {"name": "prepare_reservation", "args": args | {"selections": [selection]}},
        selected,
    )
