"""Pruebas puras del respaldo de configuración A8.1 (sin Docker ni /dev/shm real)."""

import importlib.util
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SPEC = importlib.util.spec_from_file_location(
    "config_vault", Path(__file__).resolve().parents[1] / "etapa-1" / "config-vault.py"
)
vault = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vault)

RUN = "0123456789abcdef0123456789abcdef"


def values(stage, run=RUN, port="8082"):
    result = {"IDENTITY_B6_RUN_ID": run, "WEB_PORT": port}
    for index, name in enumerate(vault.SECRETS, start=1):
        result[name] = f"{index:02x}" * 32
    if stage == "etapa2":
        result["ASSISTANT_RUNTIME"] = "ab" * 32
        result["ASSISTANT_MIGRATOR"] = "cd" * 32
    return result


def env_bytes(stage, **overrides):
    return vault.render(values(stage, **overrides), stage)


def container(project, service, env, status="exited", bindings=None):
    return {
        "Config": {
            "Labels": {
                "com.docker.compose.project": project,
                "com.docker.compose.service": service,
            },
            "Env": [f"{key}={value}" for key, value in env],
        },
        "State": {"Status": status, "Running": status == "running"},
        "HostConfig": {"PortBindings": bindings or {}},
    }


def fixture(stage, run=RUN, status="exited", project=None):
    project = project or f"{stage}-{run}"
    current = values(stage, run=run)
    containers = [
        container(
            project,
            "domains",
            [
                ("IDENTITY_B6_RUN_ID", current["IDENTITY_B6_RUN_ID"]),
                ("EVENT_APP", current["EVENT_APP"]),
                ("EVENT_MIGRATOR", current["EVENT_MIGRATOR"]),
                ("SALES_APP", current["SALES_APP"]),
                ("SALES_MIGRATOR", current["SALES_MIGRATOR"]),
            ],
            status,
        ),
        container(
            project,
            "topology",
            [
                ("BROKER_PASSWORD", current["BROKER_PASSWORD"]),
                ("SALES_BROKER_PASSWORD", current["SALES_BROKER_PASSWORD"]),
                (
                    "AMQP_URL",
                    f"amqp://outbox:{current['BROKER_PASSWORD']}@rabbitmq:5672/%2F",
                ),
            ],
            status,
        ),
        container(
            project,
            "event-service",
            [
                (
                    "EVENT_SERVICE_DATABASE_URL",
                    f"postgresql+psycopg://event_app:{current['EVENT_APP']}@db/x",
                ),
                (
                    "EVENT_SERVICE_INTERNAL_CLIENT_SECRET",
                    current["EVENT_SECRET"],
                ),
            ],
            status,
        ),
        container(
            project,
            "sales-service",
            [
                (
                    "SALES_SERVICE_DATABASE_URL",
                    f"postgresql+psycopg://sales_app:{current['SALES_APP']}@db/x",
                ),
                (
                    "SALES_SERVICE_INTERNAL_CLIENT_SECRET",
                    current["SALES_SECRET"],
                ),
            ],
            status,
        ),
    ]
    if stage == "etapa2":
        containers += [
            container(
                project,
                "assistant-migrate",
                [
                    (
                        "ASSISTANT_MIGRATION_URL",
                        (
                            "postgresql://assistant_migrator:"
                            f"{current['ASSISTANT_MIGRATOR']}@db/x"
                        ),
                    )
                ],
                status,
            ),
            container(
                project,
                "assistant-service",
                [
                    (
                        "ASSISTANT_DATABASE_URL",
                        (
                            "postgresql://assistant_runtime:"
                            f"{current['ASSISTANT_RUNTIME']}@db/x"
                        ),
                    )
                ],
                status,
            ),
        ]
    containers.append(
        container(
            project,
            "web",
            [],
            status,
            {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": current["WEB_PORT"]}]},
        )
    )
    return containers


class ValidateTests(unittest.TestCase):
    def test_accepts_both_stages(self):
        self.assertEqual(
            vault.validate(env_bytes("etapa1"), "etapa1", RUN)["WEB_PORT"], "8082"
        )
        self.assertIn(
            "ASSISTANT_RUNTIME",
            vault.validate(env_bytes("etapa2"), "etapa2", RUN),
        )

    def test_rejects_stage_mismatch(self):
        with self.assertRaises(vault.VaultError):
            vault.validate(env_bytes("etapa2"), "etapa1", RUN)
        with self.assertRaises(vault.VaultError):
            vault.validate(env_bytes("etapa1"), "etapa2", RUN)

    def test_rejects_invalid_rows(self):
        good = env_bytes("etapa2")
        missing = b"".join(
            line + b"\n"
            for line in good.split(b"\n")
            if line and not line.startswith(b"EVENT_APP=")
        )
        cases = [
            missing,
            good + b"EVENT_APP=" + b"a" * 64 + b"\n",
            good.replace(b"WEB_PORT=8082", b"WEB_PORT=0"),
            good.replace(b"WEB_PORT=8082", b"WEB_PORT=65536"),
            good.replace(b"EVENT_APP=", b"EVENT_APP=zz"),
            good.replace(b"IDENTITY_B6_RUN_ID=", b"IDENTITY_B6_RUN_ID=0"),
            good.replace(b"EVENT_APP=", b"EVENT_APP=X"),
            good.rstrip(b"\n"),
        ]
        for payload in cases:
            with self.assertRaises(vault.VaultError):
                vault.validate(payload, "etapa2", RUN)

    def test_rejects_duplicate_and_equals(self):
        good = env_bytes("etapa2")
        duplicate = good + b"EVENT_APP=" + b"f" * 64 + b"\n"
        with self.assertRaises(vault.VaultError):
            vault.validate(duplicate, "etapa2", RUN)
        with self.assertRaises(vault.VaultError):
            vault.parse_env(b"EVENT_APP=a=b\n")


class BackupRestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.ram = self.base / "ram"
        self.ram.mkdir(mode=0o700)
        os.chmod(self.ram, 0o700)
        self.root = self.base / "vault"
        self.run_env = self.ram / "run.env"
        self.run_env.write_bytes(env_bytes("etapa2"))
        os.chmod(self.run_env, 0o600)

    def tearDown(self):
        self.temp.cleanup()

    def test_private_modes(self):
        vault.backup(self.ram, self.root, "etapa2", RUN)
        target = self.root / "etapa2" / RUN
        self.assertEqual(target.stat().st_mode & 0o777, 0o700)
        self.assertEqual((target / "run.env").stat().st_mode & 0o777, 0o600)

    def test_rejects_public_run_env(self):
        os.chmod(self.run_env, 0o644)
        with self.assertRaises(vault.VaultError):
            vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertFalse(self.root.exists())

    def test_backup_is_idempotent_and_never_overwrites(self):
        vault.backup(self.ram, self.root, "etapa2", RUN)
        target = self.root / "etapa2" / RUN
        original = (target / "run.env").read_bytes()
        vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertEqual((target / "run.env").read_bytes(), original)
        changed = values("etapa2")
        changed["EVENT_APP"] = "ee" * 32
        self.run_env.write_bytes(vault.render(changed, "etapa2"))
        with self.assertRaises(vault.VaultError):
            vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertEqual((target / "run.env").read_bytes(), original)

    def test_backup_captures_owned_marker(self):
        marker = self.ram / "owned"
        marker.touch()
        os.chmod(marker, 0o600)
        vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertTrue((self.root / "etapa2" / RUN / "owned").exists())

    def test_backup_and_restore_persist_marker(self):
        marker = self.ram / "persist"
        marker.touch()
        os.chmod(marker, 0o600)
        vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertTrue((self.root / "etapa2" / RUN / "persist").exists())
        marker.unlink()
        self.run_env.unlink()
        self.ram.rmdir()
        vault.restore(self.ram, self.root, "etapa2", RUN)
        self.assertTrue(marker.exists())

    def test_backup_rejects_invalid_persist_without_writing(self):
        marker = self.ram / "persist"
        marker.write_bytes(b"unexpected")
        os.chmod(marker, 0o600)
        with self.assertRaises(vault.VaultError):
            vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertFalse(self.root.exists())

    def test_backup_rejects_invalid_owned_without_writing(self):
        marker = self.ram / "owned"
        marker.write_bytes(b"unexpected")
        os.chmod(marker, 0o600)
        with self.assertRaises(vault.VaultError):
            vault.backup(self.ram, self.root, "etapa2", RUN)
        self.assertFalse(self.root.exists())

    def test_restore_after_reboot_and_idempotent(self):
        vault.backup(self.ram, self.root, "etapa2", RUN)
        marker = self.ram / "owned"
        marker.touch()
        os.chmod(marker, 0o600)
        vault.backup(self.ram, self.root, "etapa2", RUN)
        for item in (marker, self.run_env):
            item.unlink()
        self.ram.rmdir()
        vault.restore(self.ram, self.root, "etapa2", RUN)
        vault.restore(self.ram, self.root, "etapa2", RUN)
        self.assertEqual(self.run_env.read_bytes(), env_bytes("etapa2"))
        self.assertTrue(marker.exists())
        self.assertEqual(self.run_env.stat().st_mode & 0o777, 0o600)

    def test_restore_never_overwrites_conflict(self):
        vault.backup(self.ram, self.root, "etapa2", RUN)
        changed = values("etapa2")
        changed["EVENT_APP"] = "dd" * 32
        self.run_env.write_bytes(vault.render(changed, "etapa2"))
        with self.assertRaises(vault.VaultError):
            vault.restore(self.ram, self.root, "etapa2", RUN)

    def test_forget_is_idempotent(self):
        vault.backup(self.ram, self.root, "etapa2", RUN)
        vault.forget(self.root, "etapa2", RUN)
        self.assertFalse((self.root / "etapa2" / RUN).exists())
        vault.forget(self.root, "etapa2", RUN)

    def test_forget_refuses_unknown_entries_and_keeps_known(self):
        vault.backup(self.ram, self.root, "etapa2", RUN)
        target = self.root / "etapa2" / RUN
        (target / "extra").write_bytes(b"x")
        with self.assertRaises(vault.VaultError):
            vault.forget(self.root, "etapa2", RUN)
        self.assertTrue((target / "run.env").exists())


class RecoverTests(unittest.TestCase):
    def test_derive_matches_generated_values(self):
        self.assertEqual(
            vault.derive(fixture("etapa1"), "etapa1", RUN), values("etapa1")
        )
        self.assertEqual(
            vault.derive(fixture("etapa2"), "etapa2", RUN), values("etapa2")
        )

    def test_derive_rejects_conflict(self):
        containers = fixture("etapa2")
        containers.append(
            container(f"etapa2-{RUN}", "extra", [("EVENT_APP", "ff" * 32)])
        )
        with self.assertRaises(vault.VaultError):
            vault.derive(containers, "etapa2", RUN)

    def test_derive_rejects_running_or_foreign(self):
        with self.assertRaises(vault.VaultError):
            vault.derive(fixture("etapa2", status="running"), "etapa2", RUN)
        with self.assertRaises(vault.VaultError):
            vault.derive(fixture("etapa2", project="otro"), "etapa2", RUN)

    def test_derive_rejects_missing_assistant_and_web(self):
        containers = [
            item
            for item in fixture("etapa2")
            if item["Config"]["Labels"]["com.docker.compose.service"]
            not in {"assistant-migrate", "assistant-service"}
        ]
        with self.assertRaises(vault.VaultError):
            vault.derive(containers, "etapa2", RUN)
        no_web = [
            item
            for item in fixture("etapa2")
            if item["Config"]["Labels"]["com.docker.compose.service"] != "web"
        ]
        with self.assertRaises(vault.VaultError):
            vault.derive(no_web, "etapa2", RUN)

    def test_recover_writes_vault_and_restores(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "vault"
            ram = Path(temp) / "ram"
            containers = fixture("etapa2")
            vault.recover(root, "etapa2", RUN, lambda project: containers)
            target = root / "etapa2" / RUN
            self.assertEqual((target / "run.env").read_bytes(), env_bytes("etapa2"))
            self.assertTrue((target / "owned").exists())
            vault.recover(root, "etapa2", RUN, lambda project: containers)
            vault.restore(ram, root, "etapa2", RUN)
            self.assertEqual((ram / "run.env").read_bytes(), env_bytes("etapa2"))
            self.assertTrue((ram / "owned").exists())


if __name__ == "__main__":
    unittest.main()
