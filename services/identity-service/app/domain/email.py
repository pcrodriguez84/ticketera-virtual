from email_validator import EmailNotValidError, validate_email


class InvalidEmailError(ValueError):
    """The email is not a syntactically valid string."""


def normalize_and_validate_email(value: str) -> str:
    """Return only strip/lower normalization, with no deliverability checks."""
    if not isinstance(value, str):
        raise InvalidEmailError("Invalid email")

    normalized = value.strip().lower()
    try:
        validate_email(
            normalized,
            check_deliverability=False,
            allow_display_name=False,
        )
    except EmailNotValidError:
        # Library errors can contain the address. Keep domain errors generic.
        raise InvalidEmailError("Invalid email") from None

    # Do not adopt IDNA/NFC or other normalization returned by the library.
    return normalized
