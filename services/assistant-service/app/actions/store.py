from contextlib import contextmanager
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.tools.context import ToolError

# Shared with held(): only terminal purchase outcomes consume a receipt.
_SPENT = """EXISTS (SELECT 1 FROM assistant.actions p
    WHERE p.subject=r.subject AND p.operation='purchase'
    AND p.body->>'reservationId'=r.result->>'id'
    AND (p.status=200 OR p.result->>'code' IN ('PAYMENT_DECLINED',
         'RESERVATION_EXPIRED','RESERVATION_NOT_HELD')))"""


class ActionStore:
    """connect() supplies a fresh runtime psycopg connection/context manager."""

    def __init__(self, connect):
        self.connect = connect

    @contextmanager
    def transaction(self):
        with (
            self.connect() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            yield cur

    @staticmethod
    def locked(cur, action_id, ctx):
        cur.execute(
            "SELECT * FROM assistant.actions WHERE id=%s AND subject=%s FOR UPDATE",
            (action_id, ctx.subject),
        )
        row = cur.fetchone()
        if not row:
            raise ToolError(404, "ACTION_NOT_FOUND", "Propuesta no disponible", ctx)
        return row

    def held(self, reservation_id, ctx):
        with self.transaction() as cur:
            cur.execute(
                f"""SELECT r.result, {_SPENT} AS spent
                FROM assistant.actions r WHERE r.subject=%s AND r.operation='reserve'
                    AND r.status=200 AND r.result->>'id'=%s""",
                (ctx.subject, reservation_id),
            )
            row = cur.fetchone()
            if not row:
                raise ToolError(
                    404, "RESERVATION_NOT_FOUND", "Reserva no disponible", ctx
                )
            if row["spent"]:
                raise ToolError(409, "RESERVATION_NOT_HELD", "Reserva no vigente", ctx)
            return row["result"]

    def eligible(self, ctx, event_id=None):
        """Two rows suffice to disprove uniqueness; no latest-first heuristic."""
        with self.transaction() as cur:
            cur.execute(
                f"""SELECT r.result->>'id' AS id, r.draft->>'title' AS title
                FROM assistant.actions r WHERE r.subject=%s AND r.operation='reserve'
                AND r.status=200 AND r.result->>'status'='HELD'
                AND (r.result->>'expiresAt')::timestamptz > clock_timestamp()
                AND (%s::text IS NULL OR r.result->>'eventId'=%s)
                AND NOT {_SPENT} AND NOT EXISTS (SELECT 1 FROM assistant.actions p
                    WHERE p.subject=r.subject AND p.operation='purchase'
                    AND p.body->>'reservationId'=r.result->>'id' AND p.phase='sending')
                ORDER BY r.id LIMIT 2""",
                (ctx.subject, event_id, event_id),
            )
            return cur.fetchall()

    def create(self, operation, body, conditions, display, ctx, *, until=None):
        with self.transaction() as cur:
            cur.execute(
                """SELECT clock_timestamp() AS now,
                least(clock_timestamp()+interval '5 minutes', %s::timestamptz)
                AS expires""",
                (until,),
            )
            times = cur.fetchone()
            if times["expires"] <= times["now"]:
                raise ToolError(410, "ACTION_EXPIRED", "Reserva vencida", ctx)
            action_id = uuid4()
            draft = dict(
                display,
                operation=operation,
                actionId=str(action_id),
                expiresAt=times["expires"].isoformat(),
                notice="Compra simulada · precio no informado",
            )
            cur.execute(
                """INSERT INTO assistant.actions
                (id,subject,operation,sales_key,body,draft,conditions,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    action_id,
                    ctx.subject,
                    operation,
                    uuid4(),
                    Jsonb(body),
                    Jsonb(draft),
                    Jsonb(conditions),
                    times["expires"],
                ),
            )
            return draft

    @staticmethod
    def start(cur, row, ctx):
        cur.execute(
            """UPDATE assistant.actions SET phase='sending'
            WHERE id=%s AND expires_at > clock_timestamp()""",
            (row["id"],),
        )
        if not cur.rowcount:
            raise ToolError(410, "ACTION_EXPIRED", "Propuesta vencida", ctx)

    @staticmethod
    def finish(cur, row, status, result):
        cur.execute(
            """UPDATE assistant.actions SET phase='terminal',status=%s,result=%s
            WHERE id=%s""",
            (status, Jsonb(result), row["id"]),
        )
