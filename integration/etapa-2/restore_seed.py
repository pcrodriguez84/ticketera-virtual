"""Restaura el material inmutable de Identity desde el seed persistente."""

import os
import shutil
import stat
import sys
from pathlib import Path

SEED = Path("/seed")
DESTINATIONS = {
    "admin": Path("/run/identity-admin"),
    "application": Path("/run/identity-application"),
    "testing": Path("/run/identity-testing"),
    "keys": Path("/run/identity-keys"),
}


class RestoreError(RuntimeError):
    pass


def require_owned(path, uid, gid):
    info = path.lstat()
    if info.st_uid != uid or info.st_gid != gid:
        raise RestoreError(
            f"{path}: propietario {info.st_uid}:{info.st_gid}, esperado {uid}:{gid}"
        )


def require_seed_tree(root, uid, gid):
    require_owned(root, uid, gid)
    for entry in root.rglob("*"):
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise RestoreError(f"{entry}: enlace simbólico inesperado")
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise RestoreError(f"{entry}: tipo de archivo inesperado")
        if info.st_uid != uid or info.st_gid != gid:
            raise RestoreError(f"{entry}: propietario inesperado")


def clear(destination):
    for entry in os.scandir(destination):
        try:
            if entry.is_dir(follow_symlinks=False):
                shutil.rmtree(entry.path)
            else:
                os.unlink(entry.path)
        except OSError as exc:
            raise RestoreError(f"no se pudo limpiar {entry.path}: {exc}") from exc


def verify_copy(source, destination, uid, gid):
    expected = {path.relative_to(source): path for path in source.rglob("*")}
    copied = {path.relative_to(destination): path for path in destination.rglob("*")}
    if set(expected) != set(copied):
        raise RestoreError(f"{destination}: contenido distinto del seed")
    for relative, source_path in expected.items():
        destination_path = copied[relative]
        source_info = source_path.lstat()
        destination_info = destination_path.lstat()
        if stat.S_ISDIR(source_info.st_mode) != stat.S_ISDIR(destination_info.st_mode):
            raise RestoreError(f"{destination_path}: tipo distinto del seed")
        if (
            stat.S_ISREG(source_info.st_mode)
            and source_path.read_bytes() != destination_path.read_bytes()
        ):
            raise RestoreError(f"{destination_path}: contenido distinto del seed")
        if stat.S_IMODE(source_info.st_mode) != stat.S_IMODE(destination_info.st_mode):
            raise RestoreError(f"{destination_path}: modo distinto del seed")
        if destination_info.st_uid != uid or destination_info.st_gid != gid:
            raise RestoreError(f"{destination_path}: propietario inesperado")


def restore(seed=SEED, destinations=None, uid=None, gid=None):
    seed = Path(seed)
    destinations = DESTINATIONS if destinations is None else {
        name: Path(path) for name, path in destinations.items()
    }
    uid = os.getuid() if uid is None else uid
    gid = os.getgid() if gid is None else gid
    if not (seed / "keys" / ".prepared").is_file():
        raise RestoreError("seed incompleto: falta keys/.prepared")
    previous_umask = os.umask(0o077)
    try:
        for name, destination in destinations.items():
            source = seed / name
            if not source.is_dir():
                raise RestoreError(f"seed incompleto: falta {name}")
            require_seed_tree(source, uid, gid)
            destination = Path(destination)
            if not destination.is_dir():
                raise RestoreError(f"destino ausente: {destination}")
            require_owned(destination, uid, gid)
            if not os.access(destination, os.W_OK | os.X_OK):
                raise RestoreError(f"destino sin permiso de escritura: {destination}")
            for entry in destination.rglob("*"):
                require_owned(entry, uid, gid)
            clear(destination)
            shutil.copytree(
                source, destination, dirs_exist_ok=True, copy_function=shutil.copy2
            )
            verify_copy(source, destination, uid, gid)
    finally:
        os.umask(previous_umask)


def main():
    try:
        restore()
    except RestoreError as exc:
        print(f"restore_seed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
