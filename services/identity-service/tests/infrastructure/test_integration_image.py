"""Image recipe is inspectable offline and explicitly blocked without hashes."""

import ast
import io
import json
import tarfile
from pathlib import Path

import pytest

from integration.build_context import FILES, context_bytes
from integration.container_commands import build_command, runner_command
from integration.contracts import ContractError

ROOT = Path(__file__).resolve().parents[2]


def test_context_exact_deterministic_and_minimal():
    payload, digest = context_bytes(ROOT)
    assert context_bytes(ROOT) == (payload, digest)
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        assert set(archive.getnames()) == set(FILES) | {".dockerignore"}
        assert all(m.isfile() and m.uid == m.gid == m.mtime == 0 for m in archive)
    assert all(
        not any(
            part in name
            for part in (".env", ".git", ".venv", "credentials", "__pycache__")
        )
        for name in FILES
    )
    assert not any("fastapi" in name or "uvicorn" in name for name in FILES)


def test_context_rejects_symlink(tmp_path):
    (tmp_path / "alembic.ini").symlink_to(ROOT / "alembic.ini")
    with pytest.raises(ContractError):
        context_bytes(tmp_path)


def test_artifacts_are_explicitly_blocked():
    directory = ROOT / "integration/docker"
    assert (
        json.loads((directory / "images.json").read_text())["status"]
        == "blocked_unverified"
    )
    assert "BLOCKED_UNVERIFIED" in (directory / "requirements.lock").read_text()
    assert "alembic==1.20.1" in (directory / "requirements.in").read_text()
    recipe = (directory / "Dockerfile").read_text()
    assert "USER 10001:10001" in recipe
    assert "--require-hashes" in recipe
    assert "COPY . ." not in recipe
    with pytest.raises(ContractError):
        build_command("python:3.12-slim")


def test_commands_are_pure_closed_and_hardened():
    argv = runner_command("sha256:" + "a" * 64, "b" * 64, "run")
    assert "--read-only" in argv and "--cap-drop=ALL" in argv
    assert "--interactive" in argv
    assert not any("docker.sock" in arg or "workspace" in arg for arg in argv)
    assert not any(
        arg in ("-e", "--env", "-v", "--volume", "--publish", "--privileged")
        for arg in argv
    )
    with pytest.raises(ContractError):
        runner_command("postgres:latest", "network", "shell")


def test_ignore_copy_sources_and_runtime_import_closure():
    payload, _ = context_bytes(ROOT)
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        assert (
            archive.extractfile(".dockerignore").read()
            == archive.extractfile("integration/docker/.dockerignore").read()
        )
        for name in FILES:
            assert archive.extractfile(name).read() == (ROOT / name).read_bytes()
    rules = (ROOT / "integration/docker/.dockerignore").read_text().splitlines()
    assert rules[0] == "**"
    allowed = {
        rule[1:] for rule in rules if rule.startswith("!") and not rule.endswith("/")
    }
    assert allowed == set(FILES)
    assert not any("*" in name for name in allowed)
    recipe = (ROOT / "integration/docker/Dockerfile").read_text()
    for line in recipe.splitlines():
        if not line.startswith("COPY "):
            continue
        _, source, _ = line.split()
        assert (
            source in FILES
            or source.endswith("/")
            and any(name.startswith(source) for name in FILES)
        )
    for name in FILES:
        if not name.endswith(".py"):
            continue
        for node in ast.walk(ast.parse((ROOT / name).read_text())):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            if node.module.split(".")[0] not in ("app", "integration"):
                continue
            path = node.module.replace(".", "/")
            assert path + ".py" in FILES or path + "/__init__.py" in FILES
            for alias in node.names:
                child = path + "/" + alias.name
                if (ROOT / (child + ".py")).exists():
                    assert child + ".py" in FILES
                if (ROOT / child / "__init__.py").exists():
                    assert child + "/__init__.py" in FILES


def test_context_ignores_sensitive_and_unlisted_files(tmp_path):
    for name in FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / name).read_bytes())
    expected = context_bytes(tmp_path)
    for name in (
        ".env",
        ".git/config",
        ".venv/credentials",
        "integration/private.pem",
        "app/secret.py",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("SENSITIVE_SENTINEL_NOT_FOR_BUILD")
    assert context_bytes(tmp_path) == expected
    assert b"SENSITIVE_SENTINEL_NOT_FOR_BUILD" not in expected[0]
