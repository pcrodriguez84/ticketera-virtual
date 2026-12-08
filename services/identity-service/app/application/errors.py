"""Publicly safe application errors, without driver exceptions or input values."""


class DuplicateEmailError(Exception):
    def __init__(self):
        super().__init__("Email already registered")


class PersistenceError(Exception):
    def __init__(self):
        super().__init__("Identity persistence failed")


class B7StorageError(PersistenceError):
    """Internal B7 diagnostic metadata; the public error remains generic."""

    def __init__(self, stage, failed_checks=None):
        super().__init__()
        self.stage = stage
        self.failed_checks = dict(failed_checks or {})


class InvalidRegistrationError(ValueError):
    def __init__(self):
        super().__init__("Invalid registration")


class AdministrationError(Exception):
    """Only fixed public codes/messages; never retain request or SQL values."""

    ERRORS = {
        "UNAUTHORIZED": (401, "Invalid token"),
        "FORBIDDEN": (403, "Insufficient permissions"),
        "USER_NOT_FOUND": (404, "User not found"),
        "LAST_ADMIN_REQUIRED": (409, "At least one administrator is required"),
        "USER_REQUIRES_ROLE": (409, "User must retain at least one role"),
        "VALIDATION_ERROR": (422, "Request validation failed"),
        "BOOTSTRAP_ALREADY_INITIALIZED": (409, "Bootstrap already initialized"),
    }

    def __init__(self, code):
        self.status, self.message = self.ERRORS[code]
        self.code = code
        super().__init__(self.message)
