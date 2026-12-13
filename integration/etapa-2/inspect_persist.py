"""Inspector local del entorno persistente de Etapa II. No abre conexiones.

Valida que PGDATA y RabbitMQ usen volúmenes persistentes, que Identity conserve
sus tmpfs respaldados por identity_seed, y que redes, puertos y privilegios sigan
siendo los de Etapa I. Nunca imprime variables de entorno ni credenciales.
"""

import json
import subprocess
import sys
from pathlib import Path

SECRET_VOLUMES = ("admin", "application", "testing", "keys")
PERSIST_VOLUMES = ("pgdata", "rabbitmq_data", "identity_seed")
RESTORE_SCRIPT_DESTINATION = "/jobs/restore_seed.py"
RESTORE_SCRIPT_SUFFIX = ("integration", "etapa-2", "restore_seed.py")
B6_JOBS = {"prepare", "setup", "identity"}
LONG_RUNNING = {
    "prepare",
    "postgres-integration",
    "identity",
    "event-service",
    "sales-service",
    "web",
    "outbox",
    "sales-consumer",
    "expiration",
    "assistant-service",
    "catalog-redis",
}
REQUIRED = LONG_RUNNING | {"rabbitmq"}
EXPECTED_MOUNTS = {
    "prepare": {
        "/run/identity-admin": ("admin", True),
        "/run/identity-application": ("application", True),
        "/run/identity-testing": ("testing", True),
        "/run/identity-keys": ("keys", True),
        "/seed": ("identity_seed", False),
    },
    "postgres-integration": {
        "/run/identity-admin": ("admin", False),
        "/var/lib/postgresql/data": ("pgdata", True),
    },
    "setup": {
        "/run/identity-admin": ("admin", False),
        "/run/identity-application": ("application", False),
        "/run/identity-testing": ("testing", True),
    },
    "identity": {
        "/run/identity-application": ("application", False),
        "/run/identity-keys": ("keys", False),
    },
    "rabbitmq": {"/var/lib/rabbitmq": ("rabbitmq_data", True)},
}
PERSIST_DESTINATIONS = {
    "postgres-integration": "/var/lib/postgresql/data",
    "rabbitmq": "/var/lib/rabbitmq",
}


def fail(label):
    raise ValueError(label)


def validate_volumes(volumes, project):
    named = {}
    for volume in volumes:
        labels = volume.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            fail("volumen ajeno al proyecto")
        named[volume.get("Name")] = volume
    found = {}
    for key in (*SECRET_VOLUMES, *PERSIST_VOLUMES):
        volume = named.get(f"{project}_{key}")
        if not volume:
            fail("faltan volúmenes persistentes o de Identity")
        found[key] = volume
    for key in SECRET_VOLUMES:
        volume = found[key]
        options = volume.get("Options") or {}
        if (
            volume.get("Driver") != "local"
            or options.get("type") != "tmpfs"
            or options.get("device") != "tmpfs"
            or options.get("o") != "size=2m,uid=10001,gid=10001,mode=0755"
        ):
            fail("volumen de Identity distinto del diseño tmpfs")
    for key in PERSIST_VOLUMES:
        volume = found[key]
        options = volume.get("Options") or {}
        if (
            volume.get("Driver") != "local"
            or options.get("type") == "tmpfs"
            or options.get("device") == "tmpfs"
        ):
            fail("volumen persistente montado en tmpfs")


def validate_networks(networks, project):
    found = {}
    for network in networks:
        labels = network.get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            fail("red ajena al proyecto")
        found[network.get("Name")] = network
    expected = {
        f"{project}_isolated": True,
        f"{project}_frontend": False,
        f"{project}_catalog_cache": True,
    }
    for name, internal in expected.items():
        network = found.get(name)
        if (
            not network
            or network.get("Driver") != "bridge"
            or bool(network.get("Internal")) != internal
        ):
            fail("red de aislamiento incorrecta")
    egress = found.get(f"{project}_assistant_egress")
    if egress and (
        egress.get("Driver") != "bridge" or egress.get("Internal")
    ):
        fail("red de salida de Assistant incorrecta")


def is_restore_script(mount):
    return (
        mount.get("Destination") == RESTORE_SCRIPT_DESTINATION
        and mount.get("RW") is False
        and Path(mount.get("Source") or "").parts[-3:] == RESTORE_SCRIPT_SUFFIX
    )


def validate_mounts(service, container, project):
    if service not in EXPECTED_MOUNTS:
        return
    actual = {}
    for mount in container.get("Mounts") or []:
        if mount.get("Type") == "tmpfs":
            continue
        if mount.get("Type") == "bind":
            if service != "prepare" or not is_restore_script(mount):
                fail("montaje de host inesperado")
            continue
        if mount.get("Type") != "volume":
            fail("montaje de host inesperado")
        actual[mount["Destination"]] = (
            mount.get("Name"),
            bool(mount.get("RW")),
        )
    expected = {
        destination: (f"{project}_{key}", rw)
        for destination, (key, rw) in EXPECTED_MOUNTS[service].items()
    }
    if actual != expected:
        fail("montajes persistentes o de Identity incorrectos")
    destination = PERSIST_DESTINATIONS.get(service)
    if destination and destination in (container.get("HostConfig", {}).get("Tmpfs") or {}):
        fail("PGDATA o RabbitMQ siguen en tmpfs")


def validate_container(service, container, project, web_port, running):
    config = container.get("Config") or {}
    host = container.get("HostConfig") or {}
    state = container.get("State") or {}
    if (config.get("Labels") or {}).get("com.docker.compose.service") != service:
        fail("etiqueta de servicio inconsistente")
    if host.get("Privileged") or host.get("CapAdd"):
        fail("privilegios adicionales")
    if host.get("PidMode") == "host" or host.get("IpcMode") == "host":
        fail("espacio de procesos o IPC del host")
    bindings = host.get("PortBindings") or {}
    if service == "web":
        if bindings != {
            "80/tcp": [{"HostIp": "127.0.0.1", "HostPort": web_port}],
        }:
            fail("web debe publicar solo el puerto loopback configurado")
    elif bindings:
        fail("servicio interno con puertos publicados")
    networks = set((container.get("NetworkSettings") or {}).get("Networks") or {})
    isolated = f"{project}_isolated"
    frontend = f"{project}_frontend"
    cache = f"{project}_catalog_cache"
    if service == "prepare":
        if host.get("NetworkMode") != "none":
            fail("prepare debe ejecutarse sin red")
    elif service == "web":
        if networks != {isolated, frontend}:
            fail("redes web incorrectas")
    elif service == "catalog-redis":
        if networks != {cache}:
            fail("red de Redis incorrecta")
    elif service == "event-service":
        if networks != {isolated, cache}:
            fail("redes de Event incorrectas")
    elif service == "assistant-service":
        egress = f"{project}_assistant_egress"
        if networks not in ({isolated}, {isolated, egress}):
            fail("redes de Assistant incorrectas")
    elif service in REQUIRED and networks != {isolated}:
        fail("red interna incorrecta")
    if service in B6_JOBS and (
        not host.get("ReadonlyRootfs")
        or config.get("User") != "10001:10001"
        or "ALL" not in (host.get("CapDrop") or [])
        or "no-new-privileges:true" not in (host.get("SecurityOpt") or [])
    ):
        fail("privilegios de los jobs B6 incorrectos")
    if running:
        if service in LONG_RUNNING and not state.get("Running"):
            fail("servicio persistente detenido")
    elif state.get("Running"):
        fail("contenedor en ejecución durante la creación")


def validate(containers, volumes, networks, project, web_port, running):
    validate_volumes(volumes, project)
    validate_networks(networks, project)
    services = {}
    for container in containers:
        labels = (container.get("Config") or {}).get("Labels") or {}
        if labels.get("com.docker.compose.project") != project:
            fail("contenedor ajeno al proyecto")
        service = labels.get("com.docker.compose.service")
        if not service or service in services:
            fail("servicio ausente o duplicado")
        services[service] = container
    missing = REQUIRED - set(services)
    if missing:
        fail("faltan servicios del entorno persistente")
    for service, container in services.items():
        validate_container(service, container, project, web_port, running)
        validate_mounts(service, container, project)


def docker(*args):
    result = subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return result.stdout


def inspect(project):
    ids = docker(
        "container",
        "ls",
        "-aq",
        "--filter",
        f"label=com.docker.compose.project={project}",
    ).split()
    if not ids:
        fail("proyecto inexistente")
    containers = json.loads(docker("container", "inspect", *ids))
    volumes = json.loads(
        docker(
            "volume",
            "inspect",
            *docker(
                "volume",
                "ls",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ).split(),
        )
    )
    networks = json.loads(
        docker(
            "network",
            "inspect",
            *docker(
                "network",
                "ls",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ).split(),
        )
    )
    return containers, volumes, networks


def main():
    mode, project, web_port = sys.argv[1:]
    if mode not in {"created", "running"}:
        raise SystemExit("modo inválido")
    try:
        containers, volumes, networks = inspect(project)
        validate(
            containers,
            volumes,
            networks,
            project,
            web_port,
            running=mode == "running",
        )
    except json.JSONDecodeError:
        print(
            "FALLÓ la inspección persistente: JSONDecodeError",
            file=sys.stderr,
        )
        return 1
    except ValueError as exc:
        print(f"FALLÓ la inspección persistente: {exc}", file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError) as exc:
        print(
            f"FALLÓ la inspección persistente: {type(exc).__name__}",
            file=sys.stderr,
        )
        return 1
    print(
        "PASS persistent environment: PGDATA/RabbitMQ volúmenes, Identity tmpfs "
        "con seed, redes internas y puerto loopback"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
