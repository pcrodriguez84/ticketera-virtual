"""Publicly safe application errors, without driver exceptions or input values."""


class DuplicateEmailError(Exception):
    def __init__(self):
        super().__init__("Email already registered")


class PersistenceError(Exception):
    def __init__(self):
        super().__init__("Identity persistence failed")


class InvalidRegistrationError(ValueError):
    def __init__(self):
        super().__init__("Invalid registration")
