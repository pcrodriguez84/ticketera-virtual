"""Reconciliación de una generación en una única transacción del índice."""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event
from typing import Protocol
from uuid import UUID

from app.ports import TextEncoder, Vector

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PublicDocument:
    event_id: UUID
    version: int
    text: str


class Catalog(Protocol):
    def page(self, number: int, size: int) -> tuple[int, list[PublicDocument]]: ...
    def detail(self, event_id: UUID) -> PublicDocument | None: ...


class SyncIndex(Protocol):
    def try_lock(self) -> bool: ...
    def previous(self) -> dict[UUID, tuple[int | None, str | None]]: ...
    def put(self, event_id: UUID, vector: Vector) -> None: ...
    def metadata(self, doc: PublicDocument, digest: str) -> None: ...
    def finish(self, removed: set[UUID], count: int) -> None: ...


class InterruptedSweep(Exception):
    pass


def reconcile(
    catalog: Catalog, index: SyncIndex, encoder: TextEncoder, size: int, stop: Event
) -> int | None:
    if not index.try_lock():
        return None
    previous = index.previous()
    seen: set[UUID] = set()

    def check_stop():
        if stop.is_set():
            raise InterruptedSweep

    def accept(doc: PublicDocument):
        check_stop()
        if doc.event_id in seen:
            raise ValueError("Evento duplicado")
        seen.add(doc.event_id)
        digest = hashlib.sha256(doc.text.encode()).hexdigest()
        version, old_hash = previous.get(doc.event_id, (None, None))
        if version is not None and doc.version < version:
            raise ValueError("Versión de catálogo regresiva")
        if old_hash != digest:
            index.put(doc.event_id, encoder.encode(doc.text))
        if (version, old_hash) != (doc.version, digest):
            index.metadata(doc, digest)

    page = 1
    expected = None
    while True:
        check_stop()
        total, docs = catalog.page(page, size)
        if expected is not None and total != expected:
            raise ValueError("Total inestable")
        expected = total
        if len(docs) != min(size, total - len(seen)):
            raise ValueError("Página incompleta")
        for doc in docs:
            accept(doc)
        if len(seen) == total:
            break
        page += 1

    removed = set()
    for missing in previous.keys() - seen:
        check_stop()
        doc = catalog.detail(missing)
        if doc is None:
            removed.add(missing)
        else:
            accept(doc)
    check_stop()
    index.finish(removed, len(seen))
    return len(seen)


def run_worker(
    sweep: Callable[[], int | None],
    stop: Event,
    interval: int,
    minimum: int,
    maximum: int,
):
    backoff = minimum
    while not stop.is_set():
        try:
            count = sweep()
            if count is not None:
                log.info("catalog_sync_complete rows=%d", count)
            delay, backoff = interval, minimum
        except InterruptedSweep:
            return
        except Exception as exc:
            log.warning(
                "catalog_sync_failed error=%s retry_s=%d", type(exc).__name__, backoff
            )
            delay, backoff = backoff, min(maximum, backoff * 2)
        stop.wait(delay)
