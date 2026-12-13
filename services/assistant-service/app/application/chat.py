"""Conversación de un turno. Solo el servidor elige y despacha herramientas."""

import asyncio
import json
import re
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.application.resolution import Clarification, resolve
from app.ports.intents import IntentInterpreter
from app.ports.llm import (
    LEADS,
    Generated,
    Language,
    LanguageModel,
    PublicSource,
    Unavailable,
)
from app.tools.context import ToolContext, ToolError


class ToolInvoker(Protocol):
    def invoke(self, call: dict, ctx: ToolContext) -> dict: ...


def _presentation(result, sources, language):
    if not isinstance(result, Generated):
        return None
    try:
        data = json.loads(result.text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.keys() != {"lead", "citations"}:
        return None
    lead, ids = data["lead"], data["citations"]
    titles = {str(s.event_id): s.title for s in sources}
    if (
        lead not in LEADS[language]
        or not isinstance(ids, list)
        or not ids
        or not all(isinstance(i, str) and i in titles for i in ids)
        or len(set(ids)) != len(ids)
    ):
        return None
    return lead + ": " + "; ".join(f"{titles[i]} [{i}]" for i in ids) + "."


_ID = r"([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})"


class ChatModel(LanguageModel, IntentInterpreter, Protocol): ...


async def chat(
    message: str,
    ctx: ToolContext,
    tools: ToolInvoker,
    llm: ChatModel,
    *,
    focus=None,
    store=None,
):
    text = message.strip().rstrip(".?!").strip()
    lang: Language = (
        "en"
        if re.search(
            r"\b(what|when|where|show|recommend|events|which|concerts|tickets|buy|book|"
            r"availability|event|my history|please|confirm)\b",
            text,
            re.I,
        )
        else "es"
    )

    def say(es, en):
        return en if lang == "en" else es

    def reply(message, cards=(), warnings=(), focus=None):
        return dict(
            message=message,
            cards=list(cards),
            warnings=list(dict.fromkeys(warnings)),
            correlationId=ctx.correlationId,
            **({"focus": focus} if focus else {}),
        )

    async def invoke(name, args):
        return await asyncio.to_thread(tools.invoke, {"name": name, "args": args}, ctx)

    async def card(name, args, kind, label, focus=None):
        try:
            result = await invoke(name, args)
        except ToolError as exc:
            if exc.status not in (404, 409, 410):
                raise
            return reply(
                say(
                    "No hay un resultado vigente verificable.",
                    "No current result could be verified.",
                )
            )
        if kind == "event" and datetime.fromisoformat(
            result["startsAt"]
        ) <= datetime.now(UTC):
            return reply(
                say("El evento ya no es futuro.", "This event is no longer upcoming.")
            )
        if kind in ("event", "action"):
            focus = {
                "eventId": result.get("eventId") or result["id"],
                "title": result["title"][:200],
            }
        return reply(label, [{"type": kind, "data": result}], focus=focus)

    if re.search(r"\b(confirm\w*|pag[aá]r?)\b", text, re.I):
        return reply(
            say(
                "Solo podés confirmar desde la tarjeta de una propuesta vigente.",
                "Confirm using the card of a current proposal.",
            )
        )
    if re.fullmatch(
        r"(?:mostr[aá](?:me|r)? |ver |show )?"
        r"(?:mi historial(?: de compras)?|mis compras|mis entradas|my history)",
        text,
        re.I,
    ):
        return await card(
            "get_my_history",
            {},
            "history",
            say("Tu historial de compras:", "Your purchase history:"),
        )

    # Selecciones explícitas; nunca deducir identidades, zonas ni asientos del contexto.
    purchase = re.fullmatch(
        r"(?:prepar[áa] una propuesta de compra para la reserva|comprar reserva) "
        + _ID,
        text,
        re.I,
    )
    review = say(
        "Revisá la propuesta antes de confirmar.",
        "Review the proposal before confirming.",
    )
    if purchase:
        return await card(
            "prepare_purchase", {"reservationId": purchase[1]}, "action", review
        )
    reserve = re.fullmatch(
        r"reservar "
        + _ID
        + r" zona ([\w-]+) (cantidad ([1-9]\d{0,4})|asientos ([\w-]+(?:,[\w-]+)*))",
        text,
        re.I,
    )
    if reserve:
        selection = {"zoneCode": reserve[2]}
        if reserve[4]:
            selection["quantity"] = int(reserve[4])
        else:
            selection["seatCodes"] = reserve[5].split(",")
        return await card(
            "prepare_reservation",
            {"eventId": reserve[1], "selections": [selection]},
            "action",
            review,
        )
    detail = re.fullmatch(
        r"(?:evento|event|detalle|disponibilidad|availability) " + _ID, text, re.I
    )
    if detail:
        args = {"eventId": detail[1]}
        event = await card(
            "get_event", args, "event", say("Detalle del catálogo:", "Catalog details:")
        )
        if text.lower().startswith(("disponibilidad", "availability")):
            if not event["cards"]:
                return event
            return await card(
                "get_availability",
                args,
                "availability",
                say("Disponibilidad informativa:", "Current availability:"),
                event["focus"],
            )
        return event
    if not text:
        return reply(say("¿Qué evento te interesa?", "What event interests you?"))
    retrieved_after_interpretation = False
    if re.search(
        r"\b(reserv\w*|compr\w*|entradas?|disponib\w*|stock|asientos?|butacas?|historial|boletos?|tickets?|book|buy|availability)\b",
        text,
        re.I,
    ):
        intent = await llm.interpret(text, cid=ctx.correlationId)
        if isinstance(intent, Unavailable):
            return reply(
                "Podés usar: disponibilidad <evento UUID>; reservar <evento UUID> "
                "zona <zona> cantidad <n> (o asientos A1,A2); "
                "comprar reserva <reserva UUID>; mis entradas.",
                warnings=["LLM_UNAVAILABLE"],
            )
        if intent.intent == "history":
            return await card("get_my_history", {}, "history", "Tus entradas:")
        if intent.intent == "recommendations":
            retrieved_after_interpretation = True
        else:
            try:
                resolved = await asyncio.to_thread(
                    resolve, intent, text, ctx, tools, store, focus=focus
                )
            except Clarification as exc:
                return reply(
                    f"{exc} Repetí el pedido con esa selección.", focus=exc.focus
                )
            name = resolved.call["name"]
            if name == "get_availability":
                return await card(
                    name,
                    resolved.call["args"],
                    "availability",
                    f"Disponibilidad de {resolved.focus['title']}:",
                    resolved.focus,
                )
            if name in ("prepare_reservation", "prepare_purchase"):
                return await card(name, resolved.call["args"], "action", review)
            raise ValueError("Resolución no admitida")
    recs = await invoke(
        "get_recommendations", {"query": text[:500], "preferences": [], "limit": 3}
    )
    warnings = list(recs["warnings"])
    sources = tuple(PublicSource(UUID(i["eventId"]), i["title"]) for i in recs["items"])
    exact_title = re.search(r'["«“]([^"»”]+)["»”]', text)
    if exact_title:
        sources = tuple(
            s for s in sources if s.title.casefold() == exact_title[1].casefold()
        )
        recs = {
            **recs,
            "items": [
                i
                for i in recs["items"]
                if i["title"].casefold() == exact_title[1].casefold()
            ],
        }
    if not sources:
        return reply(
            say(
                "No encontré una coincidencia verificable entre los candidatos.",
                "I found no verifiable match among the retrieved events.",
            ),
            warnings=warnings,
        )
    cards = [{"type": "recommendations", "data": recs}]
    # Fecha y sede salen del detalle tipado; no hace falta enviarlas a Gemini.
    date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if date or re.search(
        r"\b(cuándo|cuando|dónde|donde|when|where|fecha|hora|sede|lugar)\b", text, re.I
    ):
        details = []
        for source in sources:
            detail_reply = await card(
                "get_event", {"eventId": str(source.event_id)}, "event", ""
            )
            for item in detail_reply["cards"]:
                detail = item["data"]
                if (
                    exact_title
                    and detail["title"].casefold() != exact_title[1].casefold()
                ):
                    continue
                if not date or detail["startsAt"][:10] == date[0]:
                    details.append(item)
        cards = details
        current = {c["data"]["id"]: c["data"] for c in cards}
        sources = tuple(
            PublicSource(s.event_id, current[str(s.event_id)]["title"])
            for s in sources
            if str(s.event_id) in current
        )
        if not sources:
            return reply(
                say(
                    "No pude verificar una coincidencia entre esos eventos.",
                    "No matching current event could be verified among the candidates.",
                ),
                warnings=warnings,
            )
    context = tuple(PublicSource(s.event_id, s.title[:160]) for s in sources)
    if retrieved_after_interpretation:
        presentation = (
            say("Eventos verificados: ", "Verified events: ")
            + "; ".join(f"{s.title} [{s.event_id}]" for s in sources)
            + "."
        )
    else:
        generated = await llm.generate(context, cid=ctx.correlationId, language=lang)
        presentation = _presentation(generated, sources, lang)
    if presentation is None:
        warnings.append("LLM_UNAVAILABLE")
        presentation = (
            say(
                "Generación no disponible. Eventos verificados: ",
                "Generation unavailable. Verified events: ",
            )
            + "; ".join(f"{s.title} [{s.event_id}]" for s in sources)
            + "."
        )
    facts = [
        f"{c['data']['title']}: {c['data']['startsAt']}, "
        f"{c['data']['venue']['name']} ({c['data']['venue']['city']})."
        for c in cards
        if c["type"] == "event"
    ]
    note = say(
        "Son sugerencias por afinidad; no hay evidencia suficiente para asegurar "
        "una coincidencia exacta de fecha, lugar, precio o disponibilidad.",
        "These are suggestions by similarity; an exact date, location, price "
        "or availability match is not verified.",
    )
    unique = (
        {"eventId": str(sources[0].event_id), "title": sources[0].title[:200]}
        if len(sources) == 1
        else None
    )
    return reply(" ".join([presentation, *facts, note]), cards, warnings, unique)
