"""Pure argv construction only. No Docker invocation or arbitrary options."""

import json
import re
from pathlib import Path

from integration.contracts import ContractError


def build_command(base_image):
    # Repository artifacts, not a caller boolean, gate command construction.
    directory = Path(__file__).parent / "docker"
    metadata = json.loads((directory / "images.json").read_bytes())
    lock = (directory / "requirements.lock").read_text()
    if (
        metadata["status"] != "verified"
        or metadata.get("python") != base_image
        or "BLOCKED" in lock
        or "--hash=sha256:" not in lock
        or not isinstance(base_image, str)
        or not re.fullmatch(
            r"python:3\.12\.[0-9]+-slim-bookworm@sha256:[a-f0-9]{64}", base_image
        )
    ):
        raise ContractError()
    return (
        "docker",
        "build",
        "--platform",
        "linux/amd64",
        "--build-arg",
        f"BASE_IMAGE={base_image}",
        "-f",
        "integration/docker/Dockerfile",
        "-",
    )


def runner_command(image, network, command):
    if (
        type(image) is not str
        or type(network) is not str
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", image)
        or not re.fullmatch(r"[a-f0-9]{64}", network)
        or command not in ("run", "bootstrap")
    ):
        raise ContractError()
    return (
        "docker",
        "run",
        "--interactive",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--memory=512m",
        "--cpus=1",
        "--network",
        network,
        "--tmpfs",
        "/run/identity-home:rw,noexec,nosuid,nodev,uid=10001,gid=10001,mode=0700,size=1m",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--tmpfs",
        "/results:rw,noexec,nosuid,nodev,uid=10001,gid=10001,mode=0700,size=1m",
        image,
        command,
    )
