"""Respaldo, restauración y recuperación del run.env fuera de /dev/shm.

No crea credenciales ni imprime valores. ``recover`` solo reutiliza los secretos
que ya existen en contenedores detenidos del proyecto. Nunca acredita la
recuperación de datos o de las claves de Identity.
"""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

SECRETS = (
    "EVENT_APP",
    "EVENT_MIGRATOR",
    "SALES_APP",
    "SALES_MIGRATOR",
    "EVENT_SECRET",
    "SALES_SECRET",
    "BROKER_PASSWORD",
    "SALES_BROKER_PASSWORD",
)
ASSISTANT = ("ASSISTANT_RUNTIME", "ASSISTANT_MIGRATOR")
BASE_ORDER = ("IDENTITY_B6_RUN_ID", *SECRETS, "WEB_PORT")
ORDER = {"etapa1": BASE_ORDER, "etapa2": (*BASE_ORDER, *ASSISTANT)}

RUN_RE = re.compile(r"[a-f0-9]{32}")
HEX64_RE = re.compile(r"[a-f0-9]{64}")
PORT_RE = re.compile(r"[1-9][0-9]{0,4}")
URL_RE = re.compile(r"://([A-Za-z0-9_-]+):([a-f0-9]{64})@")
URL_USERS = {
    "event_app": "EVENT_APP",
    "event_migrator": "EVENT_MIGRATOR",
    "sales_app": "SALES_APP",
    "sales_migrator": "SALES_MIGRATOR",
    "outbox": "BROKER_PASSWORD",
    "sales-consumer": "SALES_BROKER_PASSWORD",
    "assistant_migrator": "ASSISTANT_MIGRATOR",
    "assistant_runtime": "ASSISTANT_RUNTIME",
}
DIRECT_ENV = {
    "EVENT_APP": "EVENT_APP",
    "EVENT_MIGRATOR": "EVENT_MIGRATOR",
    "SALES_APP": "SALES_APP",
    "SALES_MIGRATOR": "SALES_MIGRATOR",
    "BROKER_PASSWORD": "BROKER_PASSWORD",
    "SALES_BROKER_PASSWORD": "SALES_BROKER_PASSWORD",
    "ASSISTANT_RUNTIME": "ASSISTANT_RUNTIME",
    "ASSISTANT_MIGRATOR": "ASSISTANT_MIGRATOR",
    "RABBITMQ_DEFAULT_PASS": "BROKER_PASSWORD",
    "EVENT_SERVICE_INTERNAL_CLIENT_SECRET": "EVENT_SECRET",
    "SALES_SERVICE_INTERNAL_CLIENT_SECRET": "SALES_SECRET",
    "IDENTITY_B6_RUN_ID": "IDENTITY_B6_RUN_ID",
}


class VaultError(Exception):
    """Operación insegura, inconsistente o fuera del diseño esperado."""


def secret_names(stage):
    return (*SECRETS, *ASSISTANT) if stage == "etapa2" else SECRETS


def required_names(stage):
    return set(ORDER[stage])


def parse_env(data):
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as exc:
        raise VaultError from exc
    if not text.endswith("\n"):
        raise VaultError
    values = {}
    for row in text[:-1].split("\n"):
        key, separator, value = row.partition("=")
        if not separator or not key or not value or "=" in value or key in values:
            raise VaultError
        values[key] = value
    return values


def validate(data, stage, run):
    values = parse_env(data)
    if set(values) != required_names(stage) or not RUN_RE.fullmatch(run):
        raise VaultError
    if values["IDENTITY_B6_RUN_ID"] != run:
        raise VaultError
    if not all(HEX64_RE.fullmatch(values[name]) for name in secret_names(stage)):
        raise VaultError
    if not PORT_RE.fullmatch(values["WEB_PORT"]) or int(values["WEB_PORT"]) > 65535:
        raise VaultError
    return values


def render(values, stage):
    return "".join(f"{key}={values[key]}\n" for key in ORDER[stage]).encode("ascii")


def private_dir(path, create):
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700
        ):
            raise VaultError
        return
    if not create:
        raise VaultError
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)


def ensure_private_dir(path):
    private_dir(path, True)


def require_private_dir(path):
    private_dir(path, False)


def read_private(path):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) != 0o600
    ):
        raise VaultError
    return path.read_bytes()


def put_private(path, data):
    if path.exists() or path.is_symlink():
        if read_private(path) != data:
            raise VaultError
        return
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    descriptor = os.open(path, flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def prepare_vault(root, stage, run):
    ensure_private_dir(root)
    ensure_private_dir(root / stage)
    destination = root / stage / run
    ensure_private_dir(destination)
    return destination


def backup(ram, root, stage, run):
    values = validate(read_private(ram / "run.env"), stage, run)
    marker = ram / "owned"
    has_marker = marker.exists() or marker.is_symlink()
    if has_marker and read_private(marker):
        raise VaultError
    persist = ram / "persist"
    has_persist = persist.exists() or persist.is_symlink()
    if has_persist and read_private(persist):
        raise VaultError
    destination = prepare_vault(root, stage, run)
    put_private(destination / "run.env", render(values, stage))
    if has_marker:
        put_private(destination / "owned", b"")
    if has_persist:
        put_private(destination / "persist", b"")


def restore(ram, root, stage, run):
    source = root / stage / run
    require_private_dir(root)
    require_private_dir(root / stage)
    require_private_dir(source)
    data = read_private(source / "run.env")
    validate(data, stage, run)
    marker = source / "owned"
    has_marker = marker.exists() or marker.is_symlink()
    if has_marker and read_private(marker):
        raise VaultError
    persist = source / "persist"
    has_persist = persist.exists() or persist.is_symlink()
    if has_persist and read_private(persist):
        raise VaultError
    ensure_private_dir(ram)
    put_private(ram / "run.env", data)
    if has_marker:
        put_private(ram / "owned", b"")
    if has_persist:
        put_private(ram / "persist", b"")


def forget(root, stage, run):
    destination = root / stage / run
    if not (destination.exists() or destination.is_symlink()):
        return
    info = destination.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) != 0o700
    ):
        raise VaultError
    entries = list(destination.iterdir())
    if any(item.name not in {"owned", "persist", "run.env"} for item in entries):
        raise VaultError
    for item in entries:
        read_private(item)
    for item in entries:
        item.unlink()
    destination.rmdir()
    try:
        destination.parent.rmdir()
    except OSError:
        return


def docker_inspect(project):
    ids = subprocess.run(
        [
            "docker",
            "container",
            "ls",
            "-aq",
            "--filter",
            f"label=com.docker.compose.project={project}",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    if not ids:
        raise VaultError
    output = subprocess.run(
        ["docker", "container", "inspect", *ids],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(output)


def derive(containers, stage, run):
    project = f"{stage}-{run}"
    if not containers:
        raise VaultError
    candidates = defaultdict(set)
    web_ports = set()
    for container in containers:
        config = container.get("Config") or {}
        labels = config.get("Labels") or {}
        state = container.get("State") or {}
        if labels.get("com.docker.compose.project") != project:
            raise VaultError
        if state.get("Running") or state.get("Status") == "running":
            raise VaultError
        for entry in config.get("Env") or []:
            key, separator, value = entry.partition("=")
            if not separator:
                continue
            name = DIRECT_ENV.get(key)
            if name:
                candidates[name].add(value)
            for user, secret in URL_RE.findall(value):
                target = URL_USERS.get(user)
                if target:
                    candidates[target].add(secret)
        if labels.get("com.docker.compose.service") == "web":
            bindings = (container.get("HostConfig") or {}).get("PortBindings") or {}
            entries = bindings.get("80/tcp") or []
            if len(entries) != 1 or entries[0].get("HostIp") != "127.0.0.1":
                raise VaultError
            web_ports.add(entries[0].get("HostPort"))
    values = {}
    for name in ORDER[stage]:
        if name == "WEB_PORT":
            if len(web_ports) != 1:
                raise VaultError
            values[name] = next(iter(web_ports))
            continue
        found = candidates.get(name) or set()
        if len(found) != 1:
            raise VaultError
        values[name] = next(iter(found))
    validate(render(values, stage), stage, run)
    return values


def recover(root, stage, run, inspect):
    values = derive(inspect(f"{stage}-{run}"), stage, run)
    destination = prepare_vault(root, stage, run)
    put_private(destination / "run.env", render(values, stage))
    put_private(destination / "owned", b"")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore", "recover", "forget"))
    parser.add_argument("stage", choices=("etapa1", "etapa2"))
    parser.add_argument("run_id")
    args = parser.parse_args(argv)
    if not RUN_RE.fullmatch(args.run_id):
        raise VaultError
    repo = Path(__file__).resolve().parents[2]
    root = Path.home() / ".ticketera-config"
    ram = Path(f"/dev/shm/ticketera-{args.stage}-{os.getuid()}")
    if root.resolve().is_relative_to(repo) or ram.resolve().is_relative_to(repo):
        raise VaultError
    if args.action == "backup":
        backup(ram, root, args.stage, args.run_id)
    elif args.action == "restore":
        restore(ram, root, args.stage, args.run_id)
    elif args.action == "recover":
        recover(root, args.stage, args.run_id, docker_inspect)
    else:
        forget(root, args.stage, args.run_id)


if __name__ == "__main__":
    try:
        main()
    except (VaultError, OSError, json.JSONDecodeError, subprocess.SubprocessError):
        print(
            "Operación rechazada: revisar existencia, permisos, ID y estado de "
            "Docker. Ningún destino fue reemplazado.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
