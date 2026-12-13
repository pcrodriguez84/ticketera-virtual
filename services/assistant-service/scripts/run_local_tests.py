"""Run block C against a private Unix-socket PostgreSQL, never project services.

Test tooling only: pip install pgserver. Does not use Docker or read .env.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg
from pgserver import get_server
from sqlalchemy.engine import make_url


def main():
    root = Path(__file__).resolve().parents[3]
    with tempfile.TemporaryDirectory(prefix="ticketera-c-postgres-") as directory:
        server = get_server(Path(directory), cleanup_mode="delete")
        try:
            uri = server.get_uri(database="postgres")
            with psycopg.connect(uri) as conn:
                print(conn.execute("select version()").fetchone()[0], flush=True)
            parsed = make_url(uri)
            url = (
                parsed.set(query={})
                .set(drivername="postgresql+psycopg")
                .render_as_string(hide_password=False)
            )
            env = {
                key: value
                for key, value in os.environ.items()
                if not key.startswith(
                    (
                        "SALES_SERVICE_",
                        "ASSISTANT_",
                        "EVENT_SERVICE_",
                        "IDENTITY_",
                        "PG",
                    )
                )
            }
            # libpq supports PGHOST without percent-encoding the Unix socket path.
            # Event's existing Alembic fixture interpolates URL percent signs.
            socket_url = parsed.set(drivername="postgresql+psycopg").render_as_string(
                hide_password=False
            )
            env["SALES_SERVICE_TEST_ADMIN_DATABASE_URL"] = socket_url
            env["ASSISTANT_TEST_ADMIN_DATABASE_URL"] = socket_url
            env["EVENT_SERVICE_TEST_ADMIN_DATABASE_URL"] = url
            regression = "--regression" in sys.argv
            arguments = [arg for arg in sys.argv[1:] if arg != "--regression"]
            services = ["sales-service", "assistant-service"]
            if regression:
                services += ["event-service", "identity-service"]
            result = 0
            for service in services:
                print(f"\n=== {service} ===", flush=True)
                child_env = {**env, "PYTHONPATH": str(root / "services" / service)}
                if service == "event-service":
                    child_env["PGHOST"] = parsed.query["host"]
                result |= subprocess.call(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        "-o",
                        "addopts=",
                        "-q",
                        "-ra",
                        *arguments,
                    ],
                    cwd=root / "services" / service,
                    env=child_env,
                )
            return result
        finally:
            server._cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
