"""Versioned PBKDF2-HMAC-SHA256 using Python/OpenSSL; no optional dependencies."""

import base64
import hashlib
import hmac
import secrets

from app.application.errors import InvalidRegistrationError

ITERATIONS = 600_000
SALT_BYTES = 16
KEY_BYTES = 32
PREFIX = "pbkdf2_sha256"


class PBKDF2PasswordHasher:
    def hash(self, password: str) -> str:
        if type(password) is not str or not 8 <= len(password) <= 128:
            raise InvalidRegistrationError()
        try:
            raw = password.encode("utf-8")
        except UnicodeError:
            raise InvalidRegistrationError() from None
        salt = secrets.token_bytes(SALT_BYTES)
        key = hashlib.pbkdf2_hmac("sha256", raw, salt, ITERATIONS, dklen=KEY_BYTES)
        return "$".join(
            (
                PREFIX,
                str(ITERATIONS),
                base64.b64encode(salt).decode("ascii"),
                base64.b64encode(key).decode("ascii"),
            )
        )

    def verify(self, password: str, encoded: str) -> bool:
        try:
            if (
                type(password) is not str
                or type(encoded) is not str
                or len(encoded) > 160
            ):
                return False
            algorithm, iterations, salt64, key64 = encoded.split("$")
            # No arbitrary work factors from stored/attacker-controlled strings.
            if algorithm != PREFIX or iterations != str(ITERATIONS):
                return False
            salt = base64.b64decode(salt64, validate=True)
            expected = base64.b64decode(key64, validate=True)
            if len(salt) != SALT_BYTES or len(expected) != KEY_BYTES:
                return False
            actual = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), salt, ITERATIONS, dklen=KEY_BYTES
            )
            return hmac.compare_digest(actual, expected)
        except (ValueError, UnicodeError):
            return False
