"""Transport-neutral errors normalized by A's registry and HTTP error handler."""


class ToolError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details

    def body(self, correlation_id):
        value = {
            "code": self.code,
            "message": self.message,
            "correlationId": correlation_id,
        }
        if self.details is not None:
            value["details"] = self.details
        return value


def customer(ctx):
    if "CUSTOMER" not in ctx.roles:
        raise ToolError(403, "FORBIDDEN", "Se requiere CUSTOMER.")
