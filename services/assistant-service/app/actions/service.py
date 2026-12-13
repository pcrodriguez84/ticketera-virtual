from app.tools.errors import ToolError, customer
from sqlalchemy.exc import SQLAlchemyError


class Confirmations:
    def __init__(self, repository, preparations, writer):
        self.repository, self.preparations, self.writer = (
            repository,
            preparations,
            writer,
        )

    @staticmethod
    def result(action):
        if action["state"] == "SUCCEEDED":
            return action["receipt"]
        if action["state"] == "REJECTED":
            body = action["receipt"]
            raise ToolError(
                int(action["result_status"]),
                body["code"],
                body["message"],
                body.get("details"),
            )
        raise ToolError(504, "RESULT_UNKNOWN", "Recuperá la misma operación.")

    def release_error(self, action, claim, ctx, error, dispatched):
        state = (
            "UNKNOWN"
            if dispatched
            else ("REJECTED" if error.status == 409 else "PREPARED")
        )
        try:
            changed = self.repository.finish(
                action["id"],
                claim,
                state,
                error.body(ctx.correlationId) if state == "REJECTED" else None,
                409 if state == "REJECTED" else None,
            )
            if not changed:
                # Lost ownership: use settled evidence or conservatively stay unknown.
                return self.result(self.repository.get(action["id"], ctx.subject))
        except SQLAlchemyError as exc:
            raise ToolError(
                504 if dispatched else 503,
                "RESULT_UNKNOWN" if dispatched else "STORAGE_UNAVAILABLE",
                "Recuperá la misma acción.",
            ) from exc
        raise error

    def confirm(self, identifier, ctx):
        customer(ctx)
        try:
            action, claim = self.repository.claim(str(identifier), ctx.subject)
        except SQLAlchemyError as exc:
            raise ToolError(
                503, "STORAGE_UNAVAILABLE", "Almacenamiento no disponible."
            ) from exc
        if claim is None:
            return self.result(action)
        dispatched = action["state"] != "PREPARED"
        try:
            if not dispatched:
                draft = action["draft"]
                current = (
                    self.preparations.conditions(
                        draft["eventId"], draft["selections"], ctx
                    )
                    if action["operation"] == "reserve"
                    else self.preparations.public_snapshot(draft["eventId"], ctx)
                )
                if current != action["snapshot"]:
                    raise ToolError(
                        409, "CONDITIONS_CHANGED", "Prepará una nueva selección."
                    )
            action = self.repository.dispatch(action["id"], claim)
            dispatched = True
            status, receipt = self.writer.send(action, ctx)
        except ToolError as exc:
            return self.release_error(action, claim, ctx, exc, dispatched)
        except Exception as exc:
            # A dispatch commit may be uncertain: never reset durable intent here.
            raise ToolError(
                504 if dispatched else 503,
                "RESULT_UNKNOWN" if dispatched else "STORAGE_UNAVAILABLE",
                "Recuperá la misma acción.",
            ) from exc
        try:
            settled = self.repository.settle(action["id"], claim, status, receipt)
        except SQLAlchemyError as exc:
            raise ToolError(504, "RESULT_UNKNOWN", "Recuperá la misma acción.") from exc
        return self.result(settled)
