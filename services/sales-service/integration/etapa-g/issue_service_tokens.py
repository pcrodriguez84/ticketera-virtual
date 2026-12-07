"""Issue a short-lived service JWT from inside the isolated Identity container.

The private key and JWKS are read from the container's tmpfs mounts. The key is
never copied to the host or written to the repository. Only the signed token is
printed to stdout.
"""

import json
import os
import sys
import time
from pathlib import Path

import jwt


def main() -> None:
    keys_dir = Path(os.environ.get("IDENTITY_KEYS_DIR", "/run/identity-keys"))
    private_key = keys_dir / "private.pem"
    jwks_path = keys_dir / "jwks.json"

    jwks = json.loads(jwks_path.read_text())
    kid = os.environ.get("IDENTITY_TOKEN_KID") or jwks["keys"][0]["kid"]
    now = int(time.time())
    ttl = int(os.environ.get("IDENTITY_TOKEN_TTL_SECONDS", "900"))
    roles = [
        role.strip()
        for role in os.environ.get("IDENTITY_TOKEN_ROLES", "SERVICE").split(",")
        if role.strip()
    ]
    claims = {
        "iss": os.environ.get("IDENTITY_TOKEN_ISSUER", "ticketera-identity"),
        "aud": os.environ.get("IDENTITY_TOKEN_AUDIENCE", "ticketera-internal"),
        "sub": os.environ.get("IDENTITY_TOKEN_SUBJECT", "etapa-g-service"),
        "roles": roles,
        "iat": now,
        "exp": now + ttl,
    }
    token = jwt.encode(
        claims,
        private_key.read_text(),
        algorithm="RS256",
        headers={"kid": kid, "typ": "JWT"},
    )
    sys.stdout.write(token + "\n")


if __name__ == "__main__":
    main()
