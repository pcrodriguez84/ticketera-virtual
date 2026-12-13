"""Entrada interactiva del host; la clave no pasa por el shell ni el entorno."""

import os
import sys
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path
from tempfile import NamedTemporaryFile


def main(path):
    if not sys.stdin.isatty():
        raise SystemExit("Se requiere una terminal interactiva")
    warnings.simplefilter("error", GetPassWarning)
    value = getpass("Clave Gemini del host (entrada oculta): ")
    if not value or not value.isascii() or not value.isprintable() or " " in value:
        raise SystemExit("Credencial vacía o inválida")
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(value.encode("ascii"))
            tmp.flush()
            os.fchmod(tmp.fileno(), 0o444)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
