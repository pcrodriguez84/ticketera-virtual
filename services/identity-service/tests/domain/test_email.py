import socket

import dns.resolver
import pytest

from app.domain.email import InvalidEmailError, normalize_and_validate_email


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("Domain email validation must not access DNS or the network")

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)
    monkeypatch.setattr(socket, "create_connection", unexpected_network)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("  Cliente@Example.COM  ", "cliente@example.com"),
        ("\tCliente@Example.COM\n", "cliente@example.com"),
        ("cliente@example.com", "cliente@example.com"),
        ("Cliente+Ventas@Example.COM", "cliente+ventas@example.com"),
        ("Nombre.Apellido@Example.COM", "nombre.apellido@example.com"),
        ("Usuario@BÜCHER.DE", "usuario@bücher.de"),
        # The library normalizes this local part to NFC; we must not adopt it.
        ("U\u0308SER@Example.COM", "u\u0308ser@example.com"),
        # Syntax must not depend on whether the domain can receive mail.
        (
            "cliente@this-domain-does-not-exist-7259.com",
            "cliente@this-domain-does-not-exist-7259.com",
        ),
    ],
)
def test_s01_normalizes_before_syntax_validation(value, expected):
    assert normalize_and_validate_email(value) == expected


def test_s02_equivalent_email_variants_have_the_same_lookup_key():
    values = ["Cliente@Example.COM", " cliente@example.com ", "CLIENTE@EXAMPLE.COM"]
    assert {normalize_and_validate_email(value) for value in values} == {
        "cliente@example.com"
    }


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "cliente.example.com",
        "cliente@",
        "@example.com",
        "cliente@@example.com",
        "cli ente@example.com",
        "cliente@exam ple.com",
        "nombre..apellido@example.com",
        "Cliente <cliente@example.com>",
        "cliente\n@example.com",
        None,
        123,
        b"cliente@example.com",
        ["cliente@example.com"],
    ],
)
def test_s03_rejects_invalid_email_without_echoing_input(value):
    with pytest.raises(InvalidEmailError) as caught:
        normalize_and_validate_email(value)
    assert str(caught.value) == "Invalid email"
    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    "value",
    [
        " Cliente@Example.COM ",
        "nombre.apellido+ventas@example.com",
        "U\u0308SER@example.com",
    ],
)
def test_normalization_is_idempotent(value):
    normalized = normalize_and_validate_email(value)
    assert normalize_and_validate_email(normalized) == normalized


def test_provider_specific_variants_remain_distinct():
    values = [
        "nombreapellido@gmail.com",
        "nombre.apellido@gmail.com",
        "nombreapellido+ventas@gmail.com",
    ]
    assert len({normalize_and_validate_email(value) for value in values}) == 3


def test_library_normalization_is_not_adopted():
    decomposed = normalize_and_validate_email("U\u0308SER@example.com")
    composed = normalize_and_validate_email("ÜSER@example.com")
    assert decomposed == "u\u0308ser@example.com"
    assert composed == "üser@example.com"
    assert decomposed != composed
