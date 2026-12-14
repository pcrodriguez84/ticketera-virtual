import psycopg

from app.tools.context import ToolError

from .preparation import authorize, changed
from .sales import unknown


class Confirmation:
    def __init__(self, preparation, writer):
        self.preparation = preparation
        self.store = preparation.store
        self.writer = writer

    def _begin(self, action_id, ctx):
        with self.store.transaction() as cur:
            row = self.store.locked(cur, action_id, ctx)
            if row["phase"] != "prepared":
                return
            cur.execute(
                "SELECT clock_timestamp() >= %s AS expired", (row["expires_at"],)
            )
            if cur.fetchone()["expired"]:
                raise ToolError(410, "ACTION_EXPIRED", "Propuesta vencida", ctx)
            draft = row["draft"]
            try:
                current = self.preparation.observe(
                    draft["eventId"],
                    draft["selections"],
                    ctx,
                    held=row["operation"] == "purchase",
                )
                if current != row["conditions"]:
                    raise changed(ctx)
            except ToolError as exc:
                if exc.status in (404, 409):
                    err = changed(ctx)
                    self.store.finish(
                        cur,
                        row,
                        409,
                        {"code": err.body["code"], "message": err.body["message"]},
                    )
                    return
                if exc.status == 504:
                    raise ToolError(
                        503, "SERVICE_UNAVAILABLE", "Consulta no disponible", ctx
                    ) from None
                raise
            self.store.start(cur, row, ctx)
        # COMMIT sending before any write to Sales, even across process death.

    def confirm(self, action_id, ctx):
        authorize(ctx)
        try:
            self._begin(action_id, ctx)
        except (psycopg.Error, ValueError):
            raise ToolError(
                503, "SERVICE_UNAVAILABLE", "Propuesta no verificable", ctx
            ) from None
        try:
            # Serialize dispatch/replay. Process death releases the lock, not
            # the committed sending marker. Sales deduplicates on the same key.
            with self.store.transaction() as cur:
                row = self.store.locked(cur, action_id, ctx)
                if row["phase"] == "terminal":
                    status, result = row["status"], row["result"]
                else:
                    status, result = self.writer.send(row, ctx)
                    self.store.finish(cur, row, status, result)
        except psycopg.Error:
            raise unknown(ctx) from None
        if status != 200:
            raise ToolError(status, result["code"], result["message"], ctx)
        return result
