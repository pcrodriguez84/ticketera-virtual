import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.tools.errors import ToolError, customer

NOTICE = "Compra simulada · precio no informado"


def timestamp(value):
    return datetime.fromisoformat(value)


class Preparations:
    def __init__(self, repository, catalog, history, clock=lambda: datetime.now(UTC)):
        self.repository, self.catalog, self.history = repository, catalog, history
        self.clock = clock

    def public_snapshot(self, event_id, ctx):
        try:
            event = self.catalog.detail(event_id, ctx)
        except ToolError as exc:
            if exc.status in (403, 404):
                raise ToolError(
                    409, "CONDITIONS_CHANGED", "Evento no disponible."
                ) from exc
            raise
        if (
            event["status"] != "PUBLISHED"
            or timestamp(event["startsAt"]) <= self.clock()
        ):
            raise ToolError(409, "CONDITIONS_CHANGED", "Evento no disponible.")
        return {
            key: event.get(key)
            for key in (
                "id",
                "title",
                "startsAt",
                "endsAt",
                "venue",
                "version",
                "status",
            )
        }

    def conditions(self, event_id, selections, ctx):
        snapshot = self.public_snapshot(event_id, ctx)
        try:
            availability = self.history.availability(event_id, ctx)
        except ToolError as exc:
            if exc.status == 404:
                raise ToolError(
                    409, "CONDITIONS_CHANGED", "Inventario no disponible."
                ) from exc
            raise
        zones = {zone["code"]: zone for zone in availability["zones"]}
        seen = set()
        seen_seats = set()
        for selection in selections:
            code = selection["zoneCode"]
            zone = zones.get(code)
            if code in seen or zone is None:
                raise ToolError(409, "CONDITIONS_CHANGED", "Zona inválida o repetida.")
            seen.add(code)
            if zone["kind"] == "GENERAL":
                valid = (
                    "seatCodes" not in selection
                    and isinstance(selection.get("quantity"), int)
                    and 0 < selection["quantity"] <= zone["available"]
                )
            else:
                seats = selection.get("seatCodes", [])
                valid = (
                    "quantity" not in selection
                    and bool(seats)
                    and len(seats) == len(set(seats))
                    and not (set(seats) & seen_seats)
                    and set(seats) <= set(zone.get("availableSeats", []))
                )
                seen_seats.update(seats)
            if not valid:
                raise ToolError(409, "CONDITIONS_CHANGED", "Selección no disponible.")
        return snapshot

    def save(
        self, ctx, operation, body, title, selections, snapshot, expires, event_id
    ):
        identifier = str(uuid4())
        draft = {
            "actionId": identifier,
            "operation": operation,
            "eventId": event_id,
            "title": title,
            "selections": selections,
            "expiresAt": expires.isoformat(),
            "notice": NOTICE,
        }
        if operation == "purchase":
            draft["reservationId"] = body["reservationId"]
        self.repository.add(
            {
                "id": identifier,
                "subject": str(ctx.subject),
                "operation": operation,
                "body": json.dumps(body, separators=(",", ":"), ensure_ascii=False),
                "sales_key": str(uuid4()),
                "draft": draft,
                "snapshot": snapshot,
                "expires_at": expires,
                "state": "PREPARED",
            }
        )
        return draft

    def reservation(self, args, ctx):
        customer(ctx)
        args = {**args, "eventId": str(UUID(args["eventId"]))}
        snapshot = self.conditions(args["eventId"], args["selections"], ctx)
        return self.save(
            ctx,
            "reserve",
            args,
            snapshot["title"],
            args["selections"],
            snapshot,
            self.clock() + timedelta(minutes=5),
            args["eventId"],
        )

    def purchase(self, args, ctx):
        customer(ctx)
        args = {**args, "reservationId": str(UUID(args["reservationId"]))}
        origin = self.repository.reservation_receipt(args["reservationId"], ctx.subject)
        receipt = origin["receipt"]
        expires = min(
            self.clock() + timedelta(minutes=5), timestamp(receipt["expiresAt"])
        )
        if expires <= self.clock() or receipt["status"] != "HELD":
            raise ToolError(409, "RESERVATION_EXPIRED", "Reserva no vigente.")
        snapshot = self.public_snapshot(receipt["eventId"], ctx)
        return self.save(
            ctx,
            "purchase",
            args,
            snapshot["title"],
            receipt["selections"],
            snapshot,
            expires,
            receipt["eventId"],
        )
