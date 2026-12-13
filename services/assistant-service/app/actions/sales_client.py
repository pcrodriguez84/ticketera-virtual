from uuid import UUID

from app.tools.errors import ToolError


def same_uuid(left, right):
    return UUID(str(left)) == UUID(str(right))


class SalesWriter:
    def __init__(self, client, contracts):
        self.client, self.contracts = client, contracts

    def send(self, action, ctx):
        path = (
            "/v1/reservations" if action["operation"] == "reserve" else "/v1/purchases"
        )
        try:
            response = self.client.post(
                path,
                content=action["body"].encode(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {ctx.bearer}",
                    "X-Correlation-ID": ctx.correlationId,
                    "Idempotency-Key": action["sales_key"],
                },
                timeout=3,
                follow_redirects=False,
            )
            body = response.json()
            schema = "Reservation" if action["operation"] == "reserve" else "Purchase"
            self.contracts.validate(
                "sales-openapi.yaml",
                "/components/schemas/"
                + (schema if response.status_code == 201 else "ErrorResponse"),
                body,
            )
        except Exception as exc:
            raise ToolError(
                504, "RESULT_UNKNOWN", "Recuperá la misma operación."
            ) from exc
        if response.status_code == 201:
            if not same_uuid(body["customerId"], ctx.subject):
                raise ToolError(504, "RESULT_UNKNOWN", "Recibo inconsistente.")
            draft = action["draft"]
            if action["operation"] == "reserve":
                valid = (
                    same_uuid(body["eventId"], draft["eventId"])
                    and body["selections"] == draft["selections"]
                    and body["status"] == "HELD"
                )
            else:
                valid = (
                    same_uuid(body["reservationId"], draft["reservationId"])
                    and body["status"] == "CONFIRMED"
                )
            if not valid:
                raise ToolError(504, "RESULT_UNKNOWN", "Recibo inconsistente.")
            return 200, body
        if response.status_code == 409:
            return 409, body
        if response.status_code in (401, 403):
            raise ToolError(response.status_code, body["code"], body["message"])
        # Other responses require the coordinated mapping; don't invent success.
        raise ToolError(504, "RESULT_UNKNOWN", "Recuperá la misma operación.")
