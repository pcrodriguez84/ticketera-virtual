from collections import Counter
from typing import Literal
from uuid import UUID

import httpx
from pydantic import AwareDatetime

from app.tools import models as m
from app.tools.context import ToolError


class HeldReceipt(m.Selection):
    id: UUID
    customerId: UUID
    status: Literal["HELD"]
    expiresAt: AwareDatetime


def unknown(ctx):
    return ToolError(
        504, "RESULT_UNKNOWN", "Repetí la confirmación de la misma acción", ctx
    )


def units(selections):
    result = Counter()
    for selection in selections:
        code = selection["zoneCode"]
        if "quantity" in selection:
            result[code, None] += selection["quantity"]
        else:
            result.update((code, seat) for seat in selection["seatCodes"])
    return result


class SalesWriter:
    def __init__(self, client: httpx.Client):
        self.client = client

    def send(self, row, ctx):
        reserve = row["operation"] == "reserve"
        try:
            response = self.client.post(
                "/v1/reservations" if reserve else "/v1/purchases",
                json=row["body"],
                headers={
                    "Authorization": f"Bearer {ctx.bearer}",
                    "X-Correlation-ID": ctx.correlationId,
                    "Idempotency-Key": str(row["sales_key"]),
                },
                follow_redirects=False,
            )
            if response.status_code in (401, 403):
                raise ToolError(
                    response.status_code,
                    "UNAUTHORIZED" if response.status_code == 401 else "FORBIDDEN",
                    "Sales rechazó la sesión",
                    ctx,
                )
            if response.status_code in (404, 409, 422):
                error = response.json()
                known = {
                    "RESERVATION_NOT_FOUND",
                    "EVENT_NOT_FOUND",
                    "INVENTORY_NOT_FOUND",
                    "EVENT_NOT_PUBLISHED",
                    "INSUFFICIENT_CAPACITY",
                    "SEAT_UNAVAILABLE",
                    "INVALID_SELECTION",
                    "PAYMENT_DECLINED",
                    "RESERVATION_EXPIRED",
                    "RESERVATION_NOT_HELD",
                    "IDEMPOTENCY_KEY_REUSED",
                    "VALIDATION_ERROR",
                }
                if error["code"] not in known:
                    raise unknown(ctx)
                return response.status_code, {
                    "code": error["code"],
                    "message": "Sales rechazó la operación",
                }
            if response.status_code != 201:
                raise unknown(ctx)
            receipt = (HeldReceipt if reserve else m.Purchase).model_validate_json(
                response.content
            )
            if receipt.customerId != ctx.subject:
                raise unknown(ctx)
            expected = units(row["draft"]["selections"])
            event = UUID(row["draft"]["eventId"])
            if reserve:
                if (
                    receipt.eventId != event
                    or units(receipt.model_dump()["selections"]) != expected
                ):
                    raise unknown(ctx)
            elif (
                str(receipt.reservationId) != row["body"]["reservationId"]
                or any(t.eventId != event for t in receipt.tickets)
                or len({t.id for t in receipt.tickets}) != len(receipt.tickets)
                or Counter((t.zoneCode, t.seatCode) for t in receipt.tickets)
                != expected
            ):
                raise unknown(ctx)
            return 200, receipt.model_dump(mode="json", exclude_unset=True)
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise unknown(ctx) from None
