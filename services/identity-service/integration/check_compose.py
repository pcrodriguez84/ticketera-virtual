"""Small, stdlib-only, local Docker inspector. Never opens a database connection.

Not a broker or remote attestation protocol: the trusted local operator controls
Docker and the source. Output never includes environment values or container logs.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SERVICES = {"prepare", "postgres-integration", "setup", "identity", "tests"}
VOLUMES = {"admin", "application", "testing", "keys"}
ROOT = Path(__file__).resolve().parents[1]
SECRET_MOUNTS = {
    "prepare": {"admin": False, "application": False, "testing": False, "keys": False},
    "postgres-integration": {"admin": True},
    "setup": {"admin": True, "application": True, "testing": False},
    "identity": {"application": True, "keys": True},
    "tests": {"application": True, "testing": True},
}


def docker(*args):
    result = subprocess.run(
        ["docker", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.stdout


def configuration():
    run_id = os.environ.get("IDENTITY_B6_RUN_ID", "")
    project = os.environ.get("IDENTITY_B6_PROJECT", "")
    postgres = os.environ.get("IDENTITY_B6_POSTGRES_IMAGE", "postgres:17")
    image = os.environ.get("IDENTITY_B6_IMAGE", "")
    if not re.fullmatch("[a-f0-9]{32}", run_id) or project != f"identity-b6-{run_id}":
        raise ValueError("Fresh B6 project/run ID required")
    if postgres != "postgres:17" and not re.fullmatch(
        r"postgres:17\.\d+(?:-bookworm)?@sha256:[a-f0-9]{64}", postgres
    ):
        raise ValueError("Local postgres:17 or a pinned PostgreSQL 17 image required")
    if not re.fullmatch(r"identity-b6:[a-zA-Z0-9_.-]+", image):
        raise ValueError("Locally built identity-b6 image required")
    return project, postgres, image


def preflight():
    project, postgres, image = configuration()
    docker("version", "--format", "{{.Server.Version}}")
    docker("compose", "version")
    if json.loads(docker("info", "--format", "{{json .OSType}}")) != "linux":
        raise ValueError("Linux Docker daemon required")
    for reference in (postgres, image):
        docker("image", "inspect", reference)
    for kind, flags in (("container", ["-a"]), ("network", []), ("volume", [])):
        if docker(
            kind,
            "ls",
            *flags,
            "-q",
            "--filter",
            f"label=com.docker.compose.project={project}",
        ).strip():
            raise ValueError("B6 project already has resources; do not adopt them")
    # Compose may otherwise adopt a pre-existing name lacking Compose labels.
    collisions = {
        "container": {f"{project}-{service}-1" for service in SERVICES},
        "network": {f"{project}_isolated"},
        "volume": {f"{project}_{key}" for key in VOLUMES},
    }
    for kind, names in collisions.items():
        flags = ["-a"] if kind == "container" else []
        template = "{{.Names}}" if kind == "container" else "{{.Name}}"
        if names.intersection(docker(kind, "ls", *flags, "--format", template).split()):
            raise ValueError("B6 resource name collision; do not adopt it")
    print("B6 preflight passed; local images present, project unused")


def validate_volume(volume, project):
    labels = volume.get("Labels") or {}
    options = volume.get("Options") or {}
    if (
        labels.get("com.docker.compose.project") != project
        or labels.get("com.docker.compose.volume") not in VOLUMES
        or volume.get("Driver") != "local"
        or options.get("type") != "tmpfs"
        or options.get("device") != "tmpfs"
        or options.get("o") != "size=2m,uid=10001,gid=10001,mode=0755"
    ):
        raise ValueError("Non-ephemeral or foreign B6 volume")


def validate_container(container, project, expected_image, network_id):
    config = container["Config"]
    host = container["HostConfig"]
    service = config.get("Labels", {}).get("com.docker.compose.service")
    if (
        service not in SERVICES
        or config["Labels"].get("com.docker.compose.project") != project
        or container["Image"] != expected_image
        or container["State"]["Running"]
        or host.get("Privileged")
        or host.get("CapAdd")
        or host.get("PortBindings")
        or host.get("PidMode") == "host"
        or host.get("IpcMode") == "host"
    ):
        raise ValueError("Unexpected B6 container configuration")
    for bind in host.get("Binds") or []:
        if bind.split(":", 1)[0] not in {f"{project}_{key}" for key in VOLUMES}:
            raise ValueError("Host bind mounts are forbidden")
    if service == "prepare":
        if host.get("NetworkMode") != "none":
            raise ValueError("Preparation must be offline")
    else:
        networks = container["NetworkSettings"]["Networks"]
        if set(networks) != {f"{project}_isolated"} or next(iter(networks.values()))[
            "NetworkID"
        ] not in ("", network_id):
            raise ValueError("Foreign B6 network")
    if service != "postgres-integration" and (
        not host.get("ReadonlyRootfs")
        or config.get("User") != "10001:10001"
        or "ALL" not in host.get("CapDrop", [])
        or "no-new-privileges:true" not in host.get("SecurityOpt", [])
    ):
        raise ValueError("Unexpected B6 job privileges")
    if service == "postgres-integration":
        if "/var/lib/postgresql/data" not in host.get("Tmpfs", {}):
            raise ValueError("PGDATA must be tmpfs, never an anonymous volume")
    actual = {}
    for mount in container.get("Mounts", []):
        if mount["Type"] == "tmpfs":
            if mount["Destination"] not in ("/tmp", "/var/lib/postgresql/data"):
                raise ValueError("Unexpected tmpfs mount")
            continue
        name = mount.get("Name", "")
        prefix = f"{project}_"
        key = name.removeprefix(prefix)
        destination = {
            "admin": "admin",
            "application": "application",
            "testing": "testing",
            "keys": "keys",
        }.get(key)
        if (
            mount["Type"] != "volume"
            or not name.startswith(prefix)
            or destination is None
        ):
            raise ValueError("Unexpected or persistent B6 mount")
        if mount["Destination"] != f"/run/identity-{destination}":
            raise ValueError("Unexpected secret destination")
        actual[key] = not mount["RW"]
    if actual != SECRET_MOUNTS[service]:
        raise ValueError("Incorrect B6 secret separation")
    return service


def inspect_created():
    project, postgres, image = configuration()
    ids = docker(
        "container",
        "ls",
        "-aq",
        "--filter",
        f"label=com.docker.compose.project={project}",
    ).split()
    if len(ids) != len(SERVICES):
        raise ValueError("Expected exactly five newly created B6 containers")
    networks = docker(
        "network", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"
    ).split()
    if len(networks) != 1:
        raise ValueError("Expected one B6 network")
    network = json.loads(docker("network", "inspect", networks[0]))[0]
    if (
        not network.get("Internal")
        or network.get("Driver") != "bridge"
        or network.get("Labels", {}).get("com.docker.compose.project") != project
        or network.get("Name") != f"{project}_isolated"
    ):
        raise ValueError("Internal bridge required")
    if set(network.get("Containers") or {}) - set(ids):
        # docker ls returns short IDs; compare full IDs below instead.
        full_ids = {c["Id"] for c in json.loads(docker("inspect", *ids))}
        if set(network["Containers"]) - full_ids:
            raise ValueError("Foreign network participant")
    image_ids = {
        ref: json.loads(docker("image", "inspect", ref))[0]["Id"]
        for ref in (postgres, image)
    }
    seen = set()
    for container in json.loads(docker("inspect", *ids)):
        service = container["Config"]["Labels"]["com.docker.compose.service"]
        expected = image_ids[postgres if service == "postgres-integration" else image]
        seen.add(validate_container(container, project, expected, network["Id"]))
    if seen != SERVICES:
        raise ValueError("Incorrect B6 service set")
    names = docker(
        "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"
    ).split()
    if set(names) != {f"{project}_{key}" for key in VOLUMES}:
        raise ValueError("Unexpected B6 volumes")
    for volume in json.loads(docker("volume", "inspect", *names)):
        validate_volume(volume, project)
    print(
        "B6 created resources inspected: isolated, stopped, tmpfs, no published ports"
    )


def main():
    try:
        if sys.argv[1:] == ["preflight"]:
            preflight()
        elif sys.argv[1:] == ["inspect"]:
            inspect_created()
        else:
            raise ValueError()
    except Exception:
        print("B6 Docker check failed; resources must not start", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
