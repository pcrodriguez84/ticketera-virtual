"""Sonda de lectura: mismo CUSTOMER ficticio y consulta contra el proxy de Ubuntu."""

import json
import re
import subprocess
import sys
import warnings
from datetime import datetime, timezone
from getpass import GetPassWarning, getpass
from time import monotonic

from i4 import REC, api, check, login

CHAT = REC.rsplit("/", 1)[0] + "/chat"
QUERY = "¿Qué concierto de música clásica me recomendás?"


def measure(path, body, token):
    start = monotonic()
    result = api("POST", path, body, token)
    return result, round((monotonic() - start) * 1000)


def main(mode, container):
    warnings.simplefilter("error", GetPassWarning)
    token = login(
        {"email": input("Correo del CUSTOMER ficticio: "), "password": getpass()}
    )
    start = datetime.now(timezone.utc).isoformat()  # noqa: UP017 (host Python 3.10)
    search, search_ms = measure(
        REC, {"query": QUERY, "preferences": [], "limit": 3}, token
    )
    chat, chat_ms = measure(CHAT, {"message": QUERY}, token)
    results = [item["eventId"] for item in search["items"]]
    check(results, "se requiere catálogo público futuro e índice sincronizado")
    refs = [
        i["eventId"]
        for c in chat["cards"]
        if c["type"] == "recommendations"
        for i in c["data"]["items"]
    ]
    citations = re.findall(r"\[([0-9a-f-]{36})\]", chat["message"])
    check(citations and set(citations) <= set(refs), "citas contra tarjetas")
    check(
        ("LLM_UNAVAILABLE" in chat["warnings"]) == (mode == "disabled"), "modo esperado"
    )
    empty = api(
        "POST", CHAT, {"message": 'Busco "Título ficticio ausente A8-2319"'}, token
    )
    check(not empty["cards"] and empty["message"], "falta de evidencia")
    history = api("POST", CHAT, {"message": "mis compras"}, token)
    check(any(c["type"] == "history" for c in history["cards"]), "tarjeta de historial")

    # No mostrar líneas de Docker: extraer solo campos numéricos de esta petición.
    logs = subprocess.run(
        ["docker", "logs", "--since", start, container],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=True,
    ).stdout
    for result in (search, empty, history):
        check(
            f"correlation={result['correlationId']} attempts=" not in logs,
            "llamada LLM inesperada",
        )
    matches = re.findall(
        rf"llm provider={mode} model=([a-z0-9.-]+) result=(ok|disabled) "
        rf"latency_ms=([\d.]+) correlation={re.escape(chat['correlationId'])} "
        r"attempts=(\d+) input=(\d+|None) output=(\d+|None) total=(\d+|None)",
        logs,
    )
    check(len(matches) == 1, "métrica LLM correlacionada")
    model, outcome, latency, attempts, inp, out, total = matches[0]
    check(
        (outcome, attempts) == (("ok", "1") if mode == "gemini" else ("disabled", "0")),
        "resultado y cantidad de intentos",
    )
    print(
        json.dumps(
            {
                "inicio_utc": start,
                "modo": mode,
                "modelo": model,
                "buscador": {
                    "ms_e2e": search_ms,
                    "intentos_llm": 0,
                    "eventos": results,
                    "signals": search["signals"],
                },
                "chat": {
                    "ms_e2e": chat_ms,
                    "intentos_llm": int(attempts),
                    "ms_adaptador": float(latency),
                    "tokens": [
                        int(x) if x != "None" else None for x in (inp, out, total)
                    ],
                    "eventos": refs,
                    "citas": citations,
                    "warnings": chat["warnings"],
                },
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
