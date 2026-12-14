from dataclasses import replace

from pydantic_core import to_json

from app.tools import models as m
from app.tools.context import ToolError


def authorize(ctx):
    if not ctx.bearer or not ctx.subject:
        raise ToolError(401, "UNAUTHORIZED", "Se requiere sesión", ctx)
    if "CUSTOMER" not in ctx.roles:
        raise ToolError(403, "FORBIDDEN", "Se requiere rol CUSTOMER", ctx)


def changed(ctx):
    return ToolError(409, "CONDITIONS_CHANGED", "Prepará una nueva selección", ctx)


class Preparation:
    """Read-only service with no reference to the confirmation/write client."""

    def __init__(self, store, catalog, availability):
        self.store, self.catalog, self.availability = store, catalog, availability

    def bind(self, deps):
        return replace(
            deps, prepare_reservation=self.reserve, prepare_purchase=self.purchase
        )

    def observe(self, event_id, selections, ctx, *, held=False):
        args = {"eventId": event_id}
        event = m.Event.model_validate_json(to_json(self.catalog.get_event(args, ctx)))
        if str(event.id) != event_id:
            raise ValueError("Invalid event identity")
        snapshot = {"version": event.version, "title": event.title}
        if held:
            return snapshot
        availability = m.Availability.model_validate_json(
            to_json(self.availability.get_availability(args, ctx))
        )
        if str(availability.eventId) != event_id:
            raise ValueError("Invalid availability identity")
        zones = {zone.code: zone for zone in availability.zones}
        observed = {}
        seats = set()
        for selection in selections:
            code = selection["zoneCode"]
            zone = zones.get(code)
            requested = set(selection.get("seatCodes", []))
            if code in observed or seats & requested:
                raise ToolError(422, "INVALID_SELECTION", "Selección repetida", ctx)
            if (
                not zone
                or (
                    zone.kind == "GENERAL"
                    and (
                        "quantity" not in selection
                        or zone.available < selection["quantity"]
                    )
                )
                or (
                    zone.kind == "NUMBERED"
                    and (
                        not requested
                        or not requested.issubset(zone.availableSeats or [])
                    )
                )
            ):
                raise changed(ctx)
            observed[code] = [zone.kind, zone.capacity, zone.available]
            seats.update(requested)
        return snapshot | {"zones": observed}

    def reserve(self, args, ctx):
        authorize(ctx)
        snapshot = self.observe(args["eventId"], args["selections"], ctx)
        return self.store.create(
            "reserve", args, snapshot, args | {"title": snapshot["title"]}, ctx
        )

    def purchase(self, args, ctx):
        authorize(ctx)
        receipt = self.store.held(args["reservationId"], ctx)
        snapshot = self.observe(
            receipt["eventId"], receipt["selections"], ctx, held=True
        )
        display = dict(
            args,
            title=snapshot["title"],
            eventId=receipt["eventId"],
            selections=receipt["selections"],
        )
        return self.store.create(
            "purchase", args, snapshot, display, ctx, until=receipt["expiresAt"]
        )
