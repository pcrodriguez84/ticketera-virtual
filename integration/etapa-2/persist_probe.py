"""Sonda de persistencia A8.2. Solo lee y agrega una fila marcadora idempotente."""

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_COUNTS = (
    "identity.users",
    "events.events",
    "sales.purchases",
    "sales.reservations",
    "sales.tickets",
    "assistant.catalog_vectors",
    "assistant.actions",
    "persist_probe.marker",
)
COUNT_SQL = " UNION ALL ".join(
    f"SELECT '{name}', count(*)::text FROM {name}" for name in EXPECTED_COUNTS
) + " ORDER BY 1"
CREATE_SQL = """
CREATE SCHEMA IF NOT EXISTS persist_probe;
CREATE TABLE IF NOT EXISTS persist_probe.marker (
  id text PRIMARY KEY,
  created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO persist_probe.marker (id) VALUES ('a8.2') ON CONFLICT (id) DO NOTHING;
"""
JWKS_SQL = (
    "import hashlib;"
    "print(hashlib.sha256(open('/run/identity-keys/jwks.json','rb').read()).hexdigest())"
)


def compose(args, project, env_file, persist):
    command = [
        "docker",
        "compose",
        "-p",
        project,
        "--env-file",
        env_file,
        "-f",
        "compose.integration.yaml",
        "-f",
        "compose.etapa2.yaml",
    ]
    if persist:
        command += ["-f", "compose.etapa2.persist.yaml"]
    environment = dict(os.environ)
    if persist:
        environment["IDENTITY_B6_PGDATA_TMPFS"] = "/b6-pgdata-tmpfs"
        environment["RABBITMQ_TMPFS"] = "/b6-rabbitmq-tmpfs"
    return subprocess.run(
        [*command, *args],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )


def psql(project, env_file, run_id, sql, persist):
    remote = (
        'PGPASSWORD="$(cat /run/identity-admin/password)" psql '
        f'-U "$POSTGRES_USER" -d "identity_b6_test_{run_id}" '
        f"-v ON_ERROR_STOP=1 -At -F '|' -c {shlex.quote(sql)}"
    )
    return compose(
        ["exec", "-T", "postgres-integration", "sh", "-c", remote],
        project,
        env_file,
        persist,
    ).stdout


def snapshot(project, env_file, run_id, persist):
    counts = {}
    for line in psql(project, env_file, run_id, COUNT_SQL, persist).splitlines():
        name, _, value = line.partition("|")
        if name not in EXPECTED_COUNTS or not value.isdigit():
            raise ValueError("fila de conteo inesperada")
        counts[name] = int(value)
    if set(counts) != set(EXPECTED_COUNTS):
        raise ValueError("faltan conteos de la sonda")
    jwks = compose(
        ["exec", "-T", "identity", "python", "-c", JWKS_SQL],
        project,
        env_file,
        persist,
    ).stdout.strip()
    queues = sorted(
        line
        for line in compose(
            ["exec", "-T", "rabbitmq", "rabbitmqctl", "-q", "list_queues", "name"],
            project,
            env_file,
            persist,
        ).stdout.splitlines()
        if line.strip()
    )
    return {
        "counts": counts,
        "jwks_sha256": jwks,
        "rabbit_queues": queues,
        "probe_marker": counts["persist_probe.marker"],
    }


def compare(before, after):
    keys = []
    if before.get("counts") != after.get("counts"):
        keys.append("counts")
    if before.get("jwks_sha256") != after.get("jwks_sha256"):
        keys.append("jwks_sha256")
    if before.get("rabbit_queues") != after.get("rabbit_queues"):
        keys.append("rabbit_queues")
    if before.get("probe_marker") != 1 or after.get("probe_marker") != 1:
        keys.append("probe_marker")
    return keys


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "snapshot"):
        command = commands.add_parser(name)
        command.add_argument("--project", required=True)
        command.add_argument("--env-file", required=True)
        command.add_argument("--run-id", required=True)
        command.add_argument("--persist", action="store_true")
    verify = commands.add_parser("verify")
    verify.add_argument("before")
    verify.add_argument("after")
    args = parser.parse_args()
    if args.command == "create":
        psql(args.project, args.env_file, args.run_id, CREATE_SQL, args.persist)
        print("Fila marcadora persist_probe.marker lista.")
        return 0
    if args.command == "snapshot":
        print(
            json.dumps(
                snapshot(args.project, args.env_file, args.run_id, args.persist),
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    before = json.loads(Path(args.before).read_text(encoding="utf-8"))
    after = json.loads(Path(args.after).read_text(encoding="utf-8"))
    differences = compare(before, after)
    if differences:
        print(
            "FALLÓ la persistencia en: " + ", ".join(differences),
            file=sys.stderr,
        )
        return 1
    print("PASS sonda de persistencia: conteos, JWKS y colas idénticos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
