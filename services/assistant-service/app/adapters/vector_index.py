import json
import math
from uuid import UUID

import psycopg

from app.adapters.embeddings import DIMENSION, MODEL, REVISION
from app.application.catalog_sync import PublicDocument
from app.domain import SemanticMatch
from app.ports import Vector


def _literal(vector: Vector) -> str:
    if (
        len(vector) != DIMENSION
        or not all(map(math.isfinite, vector))
        or not any(vector)
    ):
        raise ValueError("Se requiere un vector finito no nulo de 384 dimensiones")
    return "[" + ",".join(map(str, vector)) + "]"


class PgVectorIndex:
    """La transacción pertenece al llamador; un lote puede revertirse completo."""

    def __init__(self, connection: psycopg.Connection):
        self._connection = connection

    def try_lock(self) -> bool:
        return self._connection.execute(
            "SELECT pg_try_advisory_xact_lock(hashtextextended('assistant.catalog', 0))"
        ).fetchone()[0]

    def snapshot_age(self) -> float | None:
        self._connection.execute(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
        )
        row = self._connection.execute(
            """SELECT EXTRACT(EPOCH FROM now()-synced_at) FROM assistant.catalog_sync
               WHERE model=%s AND revision=%s""",
            (MODEL, REVISION),
        ).fetchone()
        return float(row[0]) if row else None

    def vectors(self, ids: list[UUID]) -> dict[UUID, Vector]:
        rows = self._connection.execute(
            """SELECT event_id, embedding::text FROM assistant.catalog_vectors
               WHERE model=%s AND revision=%s AND event_id=ANY(%s::uuid[])""",
            (MODEL, REVISION, ids),
        )
        return {key: tuple(json.loads(value)) for key, value in rows}

    def previous(self) -> dict[UUID, tuple[int | None, str | None]]:
        rows = self._connection.execute(
            """SELECT event_id, model, revision, source_version, text_hash
               FROM assistant.catalog_vectors"""
        )
        return {
            key: (version, digest if (model, revision) == (MODEL, REVISION) else None)
            for key, model, revision, version, digest in rows
        }

    def metadata(self, doc: PublicDocument, digest: str) -> None:
        self._connection.execute(
            """UPDATE assistant.catalog_vectors SET source_version=%s,
               text_hash=%s, public_text=%s WHERE event_id=%s AND model=%s
               AND revision=%s""",
            (doc.version, digest, doc.text, doc.event_id, MODEL, REVISION),
        )

    def finish(self, removed: set[UUID], count: int) -> None:
        self._connection.execute(
            """DELETE FROM assistant.catalog_vectors WHERE (model, revision) <> (%s, %s)
               OR event_id = ANY(%s::uuid[])""",
            (MODEL, REVISION, list(removed)),
        )
        self._connection.execute(
            """INSERT INTO assistant.catalog_sync
               VALUES (true,%s,%s,clock_timestamp(),%s)
               ON CONFLICT (singleton) DO UPDATE SET model=excluded.model,
               revision=excluded.revision, synced_at=excluded.synced_at,
               row_count=excluded.row_count""",
            (MODEL, REVISION, count),
        )

    def put(self, event_id: UUID, vector: Vector) -> None:
        self._connection.execute(
            """INSERT INTO assistant.catalog_vectors
                   (event_id, model, revision, embedding)
               VALUES (%s, %s, %s, %s::public.vector)
               ON CONFLICT (event_id, model, revision)
               DO UPDATE SET embedding = EXCLUDED.embedding""",
            (event_id, MODEL, REVISION, _literal(vector)),
        )

    def nearest(self, vector: Vector, *, limit: int) -> list[SemanticMatch]:
        rows = self._connection.execute(
            """SELECT event_id, embedding OPERATOR(public.<=>) %s::public.vector AS d
               FROM assistant.catalog_vectors WHERE model = %s AND revision = %s
               ORDER BY d, event_id LIMIT %s""",
            (_literal(vector), MODEL, REVISION, limit),
        )
        return [SemanticMatch(event_id, 1.0 - distance) for event_id, distance in rows]
