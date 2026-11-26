"""Exact source allowlist and deterministic tar; no Docker or dependency resolution."""

import hashlib
import io
import tarfile
from pathlib import Path

from integration.contracts import ContractError

FILES = (
    "alembic.ini",
    "app/__init__.py",
    "app/domain/__init__.py",
    "app/domain/email.py",
    "app/domain/user.py",
    "app/infrastructure/__init__.py",
    "app/infrastructure/db/__init__.py",
    "app/infrastructure/db/base.py",
    "app/infrastructure/db/migration_config.py",
    "app/infrastructure/db/migration_online.py",
    "app/infrastructure/db/migration_scope.py",
    "app/infrastructure/db/models/__init__.py",
    "app/infrastructure/db/models/user.py",
    "app/infrastructure/db/models/user_role.py",
    "migrations/env.py",
    "migrations/script.py.mako",
    "migrations/versions/0001_create_identity_tables.py",
    *(
        f"integration/{name}.py"
        for name in (
            "__init__",
            "contracts",
            "connections",
            "evidence",
            "fixture",
            "conftest",
            "test_migrations_postgres",
            "test_migration_transactions",
            "test_postgres_constraints",
            "test_postgres_privileges",
            "selection",
            "runtime_contracts",
            "bootstrap",
            "runtime",
            "runner",
        )
    ),
    "integration/docker/Dockerfile",
    "integration/docker/.dockerignore",
    "integration/docker/requirements.in",
    "integration/docker/requirements.lock",
    "integration/docker/images.json",
)


def context_bytes(root: Path):
    root = root.resolve(strict=True)
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name in sorted(FILES):
            path = root / name
            if (
                any(p.is_symlink() for p in (path, *path.parents))
                or not path.is_file()
                or not path.resolve().is_relative_to(root)
            ):
                raise ContractError()
            data = path.read_bytes()
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o444
            archive.addfile(member, io.BytesIO(data))
        # Docker reads the ignore policy at the context root, not beside -f.
        policy = (root / "integration/docker/.dockerignore").read_bytes()
        member = tarfile.TarInfo(".dockerignore")
        member.size = len(policy)
        member.mode = 0o444
        archive.addfile(member, io.BytesIO(policy))
    payload = output.getvalue()
    return payload, hashlib.sha256(payload).hexdigest()
