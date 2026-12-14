"""Pruebas puras de la inspección y la sonda A8.2 (sin Docker)."""

import copy
import importlib.util
import os
import re
import stat
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OVERLAY = HERE.parents[1] / "compose.etapa2.persist.yaml"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


inspector = load("inspect_persist", "inspect_persist.py")
probe = load("persist_probe", "persist_probe.py")
restorer = load("restore_seed", "restore_seed.py")

RUN = "0123456789abcdef0123456789abcdef"
PROJECT = f"etapa2-{RUN}"
PORT = "8082"
SECRET_OPTS = "size=2m,uid=10001,gid=10001,mode=0755"
MOUNTS = {
    "prepare": {
        "/run/identity-admin": "admin",
        "/run/identity-application": "application",
        "/run/identity-testing": "testing",
        "/run/identity-keys": "keys",
        "/seed": "identity_seed",
    },
    "postgres-integration": {
        "/run/identity-admin": "admin",
        "/var/lib/postgresql/data": "pgdata",
    },
    "setup": {
        "/run/identity-admin": "admin",
        "/run/identity-application": "application",
        "/run/identity-testing": "testing",
    },
    "identity": {
        "/run/identity-application": "application",
        "/run/identity-keys": "keys",
    },
    "rabbitmq": {"/var/lib/rabbitmq": "rabbitmq_data"},
}
READONLY = {
    "prepare": {"/seed"},
    "postgres-integration": {"/run/identity-admin"},
    "setup": {"/run/identity-admin", "/run/identity-application"},
    "identity": {"/run/identity-application", "/run/identity-keys"},
    "rabbitmq": set(),
}
NETWORKS = {
    "prepare": set(),
    "postgres-integration": {"isolated"},
    "setup": {"isolated"},
    "identity": {"isolated"},
    "event-service": {"isolated", "catalog_cache"},
    "sales-service": {"isolated"},
    "assistant-service": {"isolated"},
    "catalog-redis": {"catalog_cache"},
    "rabbitmq": {"isolated"},
    "outbox": {"isolated"},
    "expiration": {"isolated"},
    "sales-consumer": {"isolated"},
    "web": {"isolated", "frontend"},
}
B6 = {"prepare", "setup", "identity"}


def volume(key, project=PROJECT):
    if key in inspector.SECRET_VOLUMES:
        options = {"type": "tmpfs", "device": "tmpfs", "o": SECRET_OPTS}
    else:
        options = {}
    return {
        "Name": f"{project}_{key}",
        "Driver": "local",
        "Options": options,
        "Labels": {
            "com.docker.compose.project": project,
            "com.docker.compose.volume": key,
        },
    }


def network(name, internal, project=PROJECT):
    return {
        "Name": name,
        "Driver": "bridge",
        "Internal": internal,
        "Labels": {"com.docker.compose.project": project},
    }


def fixture(project=PROJECT, running=True):
    containers = []
    services = [
        "prepare",
        "postgres-integration",
        "setup",
        "identity",
        "event-service",
        "sales-service",
        "assistant-service",
        "catalog-redis",
        "rabbitmq",
        "outbox",
        "expiration",
        "sales-consumer",
        "web",
    ]
    for service in services:
        mounts = [
            {
                "Type": "volume",
                "Destination": destination,
                "Name": f"{project}_{key}",
                "RW": destination not in READONLY.get(service, set()),
            }
            for destination, key in MOUNTS.get(service, {}).items()
        ]
        if service == "prepare":
            mounts.append(
                {
                    "Type": "bind",
                    "Destination": "/jobs/restore_seed.py",
                    "Source": "/repo/integration/etapa-2/restore_seed.py",
                    "RW": False,
                }
            )
        attached = {}
        for name in NETWORKS[service]:
            attached[f"{project}_{name}"] = {}
        host = {
            "Privileged": False,
            "CapAdd": None,
            "PidMode": "",
            "IpcMode": "",
            "PortBindings": {},
            "ReadonlyRootfs": False,
            "CapDrop": [],
            "SecurityOpt": [],
            "Tmpfs": {},
            "NetworkMode": "default",
        }
        if service == "prepare":
            host["NetworkMode"] = "none"
        if service in B6:
            host["ReadonlyRootfs"] = True
            host["CapDrop"] = ["ALL"]
            host["SecurityOpt"] = ["no-new-privileges:true"]
        if service in {"postgres-integration", "rabbitmq"}:
            host["Tmpfs"] = {"/tmp": "rw,noexec,nosuid,nodev"}
        if service == "web":
            host["PortBindings"] = {
                "80/tcp": [{"HostIp": "127.0.0.1", "HostPort": PORT}]
            }
        containers.append(
            {
                "Config": {
                    "Labels": {
                        "com.docker.compose.project": project,
                        "com.docker.compose.service": service,
                    },
                    "User": "10001:10001" if service in B6 else "",
                },
                "State": {"Running": running},
                "HostConfig": host,
                "Mounts": mounts,
                "NetworkSettings": {"Networks": attached},
            }
        )
    volumes = [volume(key, project) for key in (*inspector.SECRET_VOLUMES, *inspector.PERSIST_VOLUMES)]
    networks = [
        network(f"{project}_isolated", True, project),
        network(f"{project}_frontend", False, project),
        network(f"{project}_catalog_cache", True, project),
    ]
    return containers, volumes, networks


def container(containers, service):
    return next(c for c in containers if c["Config"]["Labels"]["com.docker.compose.service"] == service)


def assert_valid(containers, volumes, networks, running=True):
    inspector.validate(containers, volumes, networks, PROJECT, PORT, running=running)


def probe_snapshot():
    counts = {name: 1 for name in probe.EXPECTED_COUNTS}
    return {
        "counts": counts,
        "jwks_sha256": "a" * 64,
        "rabbit_queues": ["etapa1.probe", "sales.events"],
        "probe_marker": 1,
    }


class InspectPersistTests(unittest.TestCase):
    def test_accepts_valid_running_environment(self):
        assert_valid(*fixture())

    def test_accepts_valid_created_environment(self):
        assert_valid(*fixture(running=False), running=False)

    def restore_bind(self, containers):
        return next(
            mount
            for mount in container(containers, "prepare")["Mounts"]
            if mount["Destination"] == "/jobs/restore_seed.py"
        )

    def test_rejects_other_host_mount(self):
        containers, volumes, networks = fixture()
        container(containers, "prepare")["Mounts"].append(
            {
                "Type": "bind",
                "Destination": "/jobs/other.py",
                "Source": "/repo/integration/etapa-2/restore_seed.py",
                "RW": False,
            }
        )
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_restore_script_on_other_service(self):
        containers, volumes, networks = fixture()
        container(containers, "identity")["Mounts"].append(
            {
                "Type": "bind",
                "Destination": "/jobs/restore_seed.py",
                "Source": "/repo/integration/etapa-2/restore_seed.py",
                "RW": False,
            }
        )
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_writable_restore_script(self):
        containers, volumes, networks = fixture()
        self.restore_bind(containers)["RW"] = True
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_restore_script_outside_expected_path(self):
        containers, volumes, networks = fixture()
        self.restore_bind(containers)["Source"] = "/tmp/restore_seed.py"
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_pgdata_tmpfs_volume(self):
        containers, volumes, networks = fixture()
        next(v for v in volumes if v["Labels"]["com.docker.compose.volume"] == "pgdata")[
            "Options"
        ] = {"type": "tmpfs", "device": "tmpfs", "o": SECRET_OPTS}
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_pgdata_tmpfs_mount(self):
        containers, volumes, networks = fixture()
        container(containers, "postgres-integration")["HostConfig"]["Tmpfs"][
            "/var/lib/postgresql/data"
        ] = "rw"
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_seed_on_tmpfs(self):
        containers, volumes, networks = fixture()
        next(v for v in volumes if v["Labels"]["com.docker.compose.volume"] == "identity_seed")[
            "Options"
        ] = {"type": "tmpfs", "device": "tmpfs", "o": SECRET_OPTS}
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_missing_seed_mount(self):
        containers, volumes, networks = fixture()
        prepare = container(containers, "prepare")
        prepare["Mounts"] = [m for m in prepare["Mounts"] if m["Destination"] != "/seed"]
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_writable_secret_volume(self):
        containers, volumes, networks = fixture()
        for mount in container(containers, "postgres-integration")["Mounts"]:
            if mount["Destination"] == "/run/identity-admin":
                mount["RW"] = True
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_published_internal_port(self):
        containers, volumes, networks = fixture()
        container(containers, "rabbitmq")["HostConfig"]["PortBindings"] = {
            "5672/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5672"}]
        }
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_web_bound_outside_loopback(self):
        containers, volumes, networks = fixture()
        container(containers, "web")["HostConfig"]["PortBindings"]["80/tcp"][0][
            "HostIp"
        ] = "0.0.0.0"
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_non_internal_isolated_network(self):
        containers, volumes, networks = fixture()
        next(n for n in networks if n["Name"] == f"{PROJECT}_isolated")["Internal"] = False
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_prepare_with_network(self):
        containers, volumes, networks = fixture()
        container(containers, "prepare")["HostConfig"]["NetworkMode"] = "bridge"
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_accepts_optional_assistant_egress(self):
        containers, volumes, networks = fixture()
        egress = f"{PROJECT}_assistant_egress"
        container(containers, "assistant-service")["NetworkSettings"]["Networks"][egress] = {}
        networks.append(network(egress, False))
        assert_valid(containers, volumes, networks)

    def test_rejects_internal_assistant_egress(self):
        containers, volumes, networks = fixture()
        egress = f"{PROJECT}_assistant_egress"
        container(containers, "assistant-service")["NetworkSettings"]["Networks"][egress] = {}
        networks.append(network(egress, True))
        with self.assertRaises(ValueError):
            assert_valid(containers, volumes, networks)

    def test_rejects_running_containers_in_created_mode(self):
        with self.assertRaises(ValueError):
            assert_valid(*fixture(), running=False)


class ProbeTests(unittest.TestCase):
    def test_identical_snapshots(self):
        self.assertEqual(probe.compare(probe_snapshot(), probe_snapshot()), [])

    def test_detects_count_change(self):
        after = probe_snapshot()
        after["counts"]["sales.tickets"] += 1
        self.assertEqual(probe.compare(probe_snapshot(), after), ["counts"])

    def test_detects_key_rotation(self):
        after = copy.deepcopy(probe_snapshot())
        after["jwks_sha256"] = "b" * 64
        self.assertEqual(probe.compare(probe_snapshot(), after), ["jwks_sha256"])

    def test_detects_queue_loss(self):
        after = probe_snapshot()
        after["rabbit_queues"] = []
        self.assertEqual(probe.compare(probe_snapshot(), after), ["rabbit_queues"])

    def test_detects_missing_marker(self):
        after = probe_snapshot()
        after["probe_marker"] = 0
        self.assertEqual(probe.compare(probe_snapshot(), after), ["probe_marker"])


class OverlayInterpolationTests(unittest.TestCase):
    def setUp(self):
        self.text = OVERLAY.read_text(encoding="utf-8")
        self.command = self.text.split("    command:", 1)[1].split("    volumes:", 1)[0]

    def test_compose_does_not_interpolate_shell_variables(self):
        self.assertNotRegex(self.command, r"(?<!\$)\$(?!\$)")

    def test_prepare_uses_seed_restore_script(self):
        self.assertIn("python -I /jobs/restore_seed.py", self.command)
        self.assertIn(
            "./integration/etapa-2/restore_seed.py:/jobs/restore_seed.py:ro",
            self.text,
        )


class RestoreSeedTests(unittest.TestCase):
    NAMES = ("admin", "application", "testing", "keys")

    def setUp(self):
        handle = tempfile.TemporaryDirectory()
        self.addCleanup(handle.cleanup)
        base = Path(handle.name)
        self.seed = base / "seed"
        self.destinations = {}
        for name in self.NAMES:
            (self.seed / name).mkdir(parents=True)
            destination = base / "identity" / f"identity-{name}"
            destination.mkdir(parents=True)
            self.destinations[name] = destination
        self.write(self.seed / "admin" / "password", "secret", 0o444)
        self.write(self.seed / "admin" / "credentials.json", "{}", 0o600)
        self.write(self.seed / "application" / "credentials.json", "app", 0o600)
        self.write(self.seed / "testing" / "credentials.json", "test", 0o600)
        self.write(self.seed / "keys" / "private.pem", "key", 0o600)
        self.write(self.seed / "keys" / "jwks.json", "jwks", 0o444)
        self.write(self.seed / "keys" / ".prepared", "ready", 0o600)

    @staticmethod
    def write(path, content, mode):
        path.write_text(content)
        path.chmod(mode)

    def restore(self, **kwargs):
        options = {"uid": os.getuid(), "gid": os.getgid()}
        options.update(kwargs)
        restorer.restore(self.seed, self.destinations, **options)

    def test_restore_overwrites_existing_read_only_files(self):
        stale = self.destinations["admin"] / "password"
        self.write(stale, "old", 0o444)
        extra = self.destinations["admin"] / "stale"
        self.write(extra, "stale", 0o600)
        self.restore()
        self.assertEqual(stale.read_text(), "secret")
        self.assertEqual(stat.S_IMODE(stale.stat().st_mode), 0o444)
        self.assertFalse(extra.exists())
        self.assertTrue((self.destinations["keys"] / ".prepared").is_file())

    def test_restore_is_idempotent(self):
        self.restore()
        self.restore()
        self.assertEqual((self.destinations["keys"] / ".prepared").read_text(), "ready")
        self.assertEqual(
            stat.S_IMODE((self.destinations["admin"] / "password").stat().st_mode),
            0o444,
        )

    def test_preserves_seed_modes(self):
        self.restore()
        for relative, mode in (
            ("admin/password", 0o444),
            ("admin/credentials.json", 0o600),
            ("keys/private.pem", 0o600),
        ):
            name, child = relative.split("/", 1)
            path = self.destinations[name] / child
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)

    def test_refuses_seed_with_unexpected_owner(self):
        with self.assertRaises(restorer.RestoreError):
            self.restore(uid=os.getuid() + 1)
        self.assertFalse(any(self.destinations["admin"].iterdir()))

    def test_refuses_unprepared_seed(self):
        (self.seed / "keys" / ".prepared").unlink()
        with self.assertRaises(restorer.RestoreError):
            self.restore()

    def test_refuses_symlink_in_seed(self):
        (self.seed / "admin" / "link").symlink_to(self.seed / "admin" / "password")
        with self.assertRaises(restorer.RestoreError):
            self.restore()

    @unittest.skipIf(os.geteuid() == 0, "root puede escribir aunque falte el bit")
    def test_refuses_unwritable_destination(self):
        destination = self.destinations["admin"]
        self.write(destination / "password", "old", 0o444)
        destination.chmod(0o500)
        self.addCleanup(destination.chmod, 0o700)
        with self.assertRaises(restorer.RestoreError):
            self.restore()
        self.assertEqual((destination / "password").read_text(), "old")


class ResumeSequenceTests(unittest.TestCase):
    ONE_SHOT = frozenset({
        "setup", "domains", "event-migrate", "sales-migrate",
        "grants", "topology", "assistant-migrate",
    })
    SERVICES = frozenset(inspector.LONG_RUNNING | {"rabbitmq"} | ONE_SHOT)

    def setUp(self):
        text = (HERE / "persist.sh").read_text(encoding="utf-8")
        body = text.split("persist_start() {", 1)[1].split("\n}", 1)[0]
        self.up = [line for line in body.splitlines() if " up -d " in line]

    def started(self, line):
        return {
            name for name in self.SERVICES
            if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", line)
        }

    def started_services(self):
        return set().union(*(self.started(line) for line in self.up))

    def test_resume_starts_every_long_running_service(self):
        self.assertLessEqual(inspector.LONG_RUNNING, self.started_services())

    def test_resume_does_not_repeat_one_shot_jobs(self):
        self.assertFalse(self.started_services() & self.ONE_SHOT)

    def test_rabbitmq_is_waited_before_consumers(self):
        rabbit = [i for i, line in enumerate(self.up) if "rabbitmq" in self.started(line)]
        self.assertEqual(len(rabbit), 1)
        self.assertIn("--wait", self.up[rabbit[0]])
        workers = [
            i for i, line in enumerate(self.up)
            if self.started(line) & {"outbox", "sales-consumer", "expiration"}
        ]
        self.assertTrue(workers)
        self.assertLess(rabbit[0], min(workers))


if __name__ == "__main__":
    unittest.main()
