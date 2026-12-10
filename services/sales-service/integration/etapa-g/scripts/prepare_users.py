"""Register the real Identity users used by the etapa-g end-to-end flow."""

import json
import os
import sys
import time

import httpx

IDENTITY = os.environ["ETAPA_G_IDENTITY_BASE_URL"].rstrip("/")


def wait_for_identity(client: httpx.Client) -> None:
    last_error = "no response"
    for _ in range(90):
        try:
            response = client.get(f"{IDENTITY}/health", timeout=2)
            if response.status_code == 200:
                return
            last_error = f"status {response.status_code}"
        except Exception as exc:  # noqa: BLE001 - diagnostic only
            last_error = type(exc).__name__
        time.sleep(1)
    raise RuntimeError(f"Identity did not become healthy: {last_error}")


def register(client: httpx.Client, key: str) -> dict:
    email = os.environ[f"ETAPA_G_{key.upper()}_EMAIL"]
    password = os.environ[f"ETAPA_G_{key.upper()}_PASSWORD"]
    response = client.post(
        f"{IDENTITY}/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "displayName": f"Etapa G {key}",
        },
        headers={"X-Correlation-ID": f"etapa-g-prepare-{key}"},
        timeout=15,
    )
    if response.status_code != 201:
        raise RuntimeError(
            f"Registration failed for {key}: {response.status_code} {response.text}"
        )
    body = response.json()
    if body.get("roles") != ["CUSTOMER"]:
        raise RuntimeError(f"Unexpected initial roles for {key}: {body.get('roles')}")
    return {"id": body["id"], "email": body["email"]}


def main() -> None:
    with httpx.Client() as client:
        wait_for_identity(client)
        users = {key: register(client, key) for key in ("owner", "customer", "other")}
    sys.stdout.write(json.dumps(users, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
