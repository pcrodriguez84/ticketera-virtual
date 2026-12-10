#!/usr/bin/env python3
"""Read-only RabbitMQ topology check for Etapa 7.

No crea exchanges/colas/bindings. Usa Management API.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from urllib.request import Request, urlopen


def get(url: str, user: str, password: str):
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    req = Request(url, headers={"Authorization": "Basic " + token})
    with urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--base",
        default=os.getenv("RABBITMQ_MGMT_BASE", "http://localhost:15672/api"),
    )
    p.add_argument("--user", default=os.getenv("RABBITMQ_USER", "ticketera"))
    p.add_argument("--password", default=os.getenv("RABBITMQ_PASSWORD", ""))
    args = p.parse_args()
    base = args.base.rstrip("/")
    for path, label in [("/exchanges", "EX"), ("/queues", "Q"), ("/bindings", "B")]:
        data = get(base + path, args.user, args.password)
        for item in data:
            if label == "EX":
                print(
                    label,
                    item["vhost"],
                    item["name"],
                    item["type"],
                    "durable=",
                    item["durable"],
                )
            elif label == "Q":
                print(
                    label,
                    item["vhost"],
                    item["name"],
                    "durable=",
                    item["durable"],
                    "msgs=",
                    item.get("messages"),
                )
            else:
                if item.get("source"):
                    print(
                        label,
                        item["vhost"],
                        item["source"],
                        "->",
                        item["destination_type"],
                        item["destination"],
                        "rk=",
                        item["routing_key"],
                    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
