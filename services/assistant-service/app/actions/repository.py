"""Short PostgreSQL transactions, never held open during HTTP."""

from datetime import timedelta
from uuid import UUID, uuid4

from app.tools.errors import ToolError
from sqlalchemy import func, or_, select, update

from .models import actions


class ActionRepository:
    def __init__(self, engine):
        self.engine = engine

    def add(self, value):
        with self.engine.begin() as conn:
            conn.execute(actions.insert().values(**value))

    def get(self, identifier, subject):
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(actions).where(
                        actions.c.id == str(identifier),
                        func.lower(actions.c.subject) == str(subject).lower(),
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise ToolError(404, "ACTION_NOT_FOUND", "Propuesta inexistente.")
            return dict(row)

    def reservation_receipt(self, identifier, subject):
        with self.engine.connect() as conn:
            rows = (
                conn.execute(
                    select(actions).where(
                        func.lower(actions.c.subject) == str(subject).lower(),
                        actions.c.operation == "reserve",
                        actions.c.state == "SUCCEEDED",
                        func.lower(actions.c.receipt["id"].astext)
                        == str(UUID(str(identifier))),
                    )
                )
                .mappings()
                .all()
            )
            if not rows:
                raise ToolError(
                    404, "RESERVATION_NOT_FOUND", "Sin recibo propio de reserva."
                )
            return dict(rows[0])

    def claim(self, identifier, subject):
        with self.engine.begin() as conn:
            row = (
                conn.execute(
                    select(actions)
                    .where(
                        actions.c.id == str(identifier),
                        func.lower(actions.c.subject) == str(subject).lower(),
                    )
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if row is None:
                raise ToolError(404, "ACTION_NOT_FOUND", "Propuesta inexistente.")
            value = dict(row)
            now = conn.scalar(select(func.clock_timestamp()))
            if value["state"] in ("SUCCEEDED", "REJECTED"):
                return value, None
            if value["state"] == "PREPARED" and value["expires_at"] <= now:
                raise ToolError(410, "ACTION_EXPIRED", "Propuesta vencida.")
            if value["lease_until"] and value["lease_until"] > now:
                raise ToolError(
                    504,
                    "RESULT_UNKNOWN",
                    "Operación en curso; recuperá la misma acción.",
                )
            token = str(uuid4())
            # Return PREPARED to trigger first-use checks outside the transaction.
            changed = conn.execute(
                update(actions)
                .where(actions.c.id == str(identifier))
                .values(claim=token, lease_until=now + timedelta(seconds=30))
            )
            if changed.rowcount != 1:
                raise ToolError(504, "RESULT_UNKNOWN", "Recuperá la misma acción.")
            return value, token

    def dispatch(self, identifier, claim):
        with self.engine.begin() as conn:
            result = (
                conn.execute(
                    update(actions)
                    .where(
                        actions.c.id == identifier,
                        actions.c.claim == claim,
                        actions.c.lease_until > func.clock_timestamp(),
                        or_(
                            actions.c.state != "PREPARED",
                            actions.c.expires_at > func.clock_timestamp(),
                        ),
                    )
                    .values(
                        state="DISPATCHING", dispatch_count=actions.c.dispatch_count + 1
                    )
                    .returning(actions)
                )
                .mappings()
                .first()
            )
            if result is None:
                expired = conn.scalar(
                    select(actions.c.expires_at <= func.clock_timestamp()).where(
                        actions.c.id == identifier,
                        actions.c.claim == claim,
                        actions.c.state == "PREPARED",
                    )
                )
                if expired:
                    raise ToolError(410, "ACTION_EXPIRED", "Propuesta vencida.")
                raise ToolError(504, "RESULT_UNKNOWN", "Recuperá la misma acción.")
            return dict(result)

    def finish(self, identifier, claim, state, receipt=None, status=None):
        with self.engine.begin() as conn:
            result = conn.execute(
                update(actions)
                .where(
                    actions.c.id == identifier,
                    actions.c.claim == claim,
                    actions.c.state.not_in(("SUCCEEDED", "REJECTED")),
                )
                .values(
                    state=state,
                    receipt=receipt,
                    result_status=str(status) if status else None,
                    claim=None,
                    lease_until=None,
                )
            )
            return result.rowcount == 1

    def settle(self, identifier, claim, status, receipt):
        """Resolve operation evidence, not just the most recent HTTP attempt.

        A validated Sales success is durable by key, so it can settle an uncertain
        operation even from an older claim. Errors without that guarantee cannot.
        """
        with self.engine.begin() as conn:
            value = dict(
                conn.execute(
                    select(actions).where(actions.c.id == identifier).with_for_update()
                )
                .mappings()
                .one()
            )
            if value["state"] in ("SUCCEEDED", "REJECTED"):
                return value
            if status == 200:
                state = "SUCCEEDED"
            elif value["claim"] != claim:
                return value
            elif value["operation"] == "reserve":
                # Only the sole dispatched attempt can establish a final rejection.
                state = "REJECTED" if value["dispatch_count"] == 1 else "UNKNOWN"
            else:
                state = (
                    "REJECTED"
                    if receipt["code"]
                    in {
                        "PAYMENT_DECLINED",
                        "RESERVATION_EXPIRED",
                        "RESERVATION_NOT_HELD",
                    }
                    else "UNKNOWN"
                )
            result = (
                conn.execute(
                    update(actions)
                    .where(
                        actions.c.id == identifier,
                        actions.c.state.not_in(("SUCCEEDED", "REJECTED")),
                    )
                    .values(
                        state=state,
                        claim=None,
                        lease_until=None,
                        receipt=receipt if state != "UNKNOWN" else None,
                        result_status=str(status) if state != "UNKNOWN" else None,
                    )
                    .returning(actions)
                )
                .mappings()
                .one()
            )
            return dict(result)
