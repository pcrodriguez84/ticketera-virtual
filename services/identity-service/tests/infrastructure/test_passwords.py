import base64

import pytest

from app.application.errors import InvalidRegistrationError
from app.infrastructure.passwords import ITERATIONS, PBKDF2PasswordHasher


def test_password_hashes_have_random_salt_fixed_work_and_exact_verification():
    hasher = PBKDF2PasswordHasher()
    password = "  Secret-🔐-passphrase  "
    first, second = hasher.hash(password), hasher.hash(password)
    assert first != second and first != password
    algorithm, iterations, salt, digest = first.split("$")
    assert algorithm == "pbkdf2_sha256" and int(iterations) == ITERATIONS == 600_000
    assert len(base64.b64decode(salt)) == 16
    assert len(base64.b64decode(digest)) == 32
    assert hasher.verify(password, first)
    assert not hasher.verify(password.strip(), first)
    assert not hasher.verify("incorrect", first)


@pytest.mark.parametrize(
    "encoded",
    [
        "",
        "plaintext",
        "pbkdf2_sha256$1$abc$abc",
        "pbkdf2_sha256$999999999999999999$a$b",
        "argon2$600000$a$b",
        "pbkdf2_sha256$600000$bad!$bad!",
        "x" * 161,
        None,
    ],
)
def test_malformed_hashes_fail_closed_without_unbounded_work(encoded):
    assert not PBKDF2PasswordHasher().verify("sample-password", encoded)


@pytest.mark.parametrize("password", ["short", "x" * 129, None, "x" * 7 + "\ud800"])
def test_invalid_password_errors_never_include_input(password):
    with pytest.raises(InvalidRegistrationError) as caught:
        PBKDF2PasswordHasher().hash(password)
    assert str(caught.value) == "Invalid registration"
