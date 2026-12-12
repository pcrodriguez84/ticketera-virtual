from datetime import UTC, datetime
from math import hypot, sumprod
from uuid import UUID

from app.domain.errors import ServiceError
from app.ports import (
    CatalogUnavailable,
    HistoryUnavailable,
    PurchaseHistory,
    TextEncoder,
)


def _unit(values):
    norm = hypot(*values)
    return tuple(x / norm for x in values) if norm else None


def recommend(
    query: str,
    preferences: list[str],
    limit: int,
    subject: UUID,
    token: str,
    cid: str,
    *,
    history: PurchaseHistory,
    catalog,
    open_index,
    encoder: TextEncoder,
    interval: int,
):
    warnings = set()
    try:
        purchases = history.recent(subject, token, cid)
    except HistoryUnavailable:
        purchases = []
        warnings.add("HISTORY_UNAVAILABLE")

    with open_index() as index:
        age = index.snapshot_age()
        if age is None:
            raise ServiceError(
                503, "INDEX_UNAVAILABLE", "Catálogo todavía no disponible"
            )
        if age > interval:
            warnings.add("INDEX_STALE")
        candidates = index.nearest(encoder.encode(query), limit=max(30, limit * 4))
        vectors = index.vectors(list({m.event_id for m in candidates} | set(purchases)))

    # Solo se usan eventos del historial que aún tienen metadatos públicos.
    verified = {}
    failures = {}

    def verify(event_id):
        if event_id not in verified:
            try:
                verified[event_id] = catalog.published(event_id)
            except CatalogUnavailable as exc:
                verified[event_id] = None
                failures[event_id] = exc.timed_out
                warnings.add("INDEX_STALE")
        return verified[event_id]

    sources = [vectors[k] for k in purchases if k in vectors and verify(k) is not None]
    history_vec = (
        _unit(tuple(map(sum, zip(*sources, strict=True)))) if sources else None
    )
    prefs_vec = _unit(encoder.encode("\n".join(preferences))) if preferences else None
    labels = {
        "query": "consulta",
        "preferences": "preferencias",
        "history": "afinidad con compras",
    }
    weights = {"query": 0.5}
    if prefs_vec:
        weights["preferences"] = 0.25
    if history_vec:
        weights["history"] = 0.25
    total = sum(weights.values())
    ranked = []
    for match in candidates:
        vector = _unit(vectors[match.event_id])
        scores = {"query": match.similarity}
        if prefs_vec:
            scores["preferences"] = sumprod(vector, prefs_vec)
        if history_vec:
            scores["history"] = sumprod(vector, history_vec)
        score = sum(weights[k] * v for k, v in scores.items()) / total
        reason = "; ".join(
            f"{labels[k]}: {v:.2f} (peso {weights[k] / total:.0%})"
            for k, v in scores.items()
        )
        ranked.append((-score, match.event_id, reason))

    items = []
    for _, event_id, reason in sorted(ranked):
        event = verify(event_id)
        if event is None:
            warnings.add("INDEX_STALE")
            continue
        if event.startsAt <= datetime.now(UTC):
            continue
        items.append(dict(eventId=event_id, title=event.title, reason=reason))
        if len(items) == limit:
            break
    if not items and any(m.event_id in failures for m in candidates):
        timeout = any(failures.values())
        raise ServiceError(
            504 if timeout else 503, "CATALOG_UNAVAILABLE", "Catálogo no verificable"
        )
    return dict(
        items=items, signals=list(weights), warnings=sorted(warnings), correlationId=cid
    )
