from dataclasses import dataclass


@dataclass(slots=True)
class CatalogMetrics:
    """Per-request counters, emitted with the existing correlated HTTP log."""

    hits: int = 0
    misses: int = 0
    bypass: int = 0
    errors: int = 0
    invalidations: int = 0
    origin_reads: int = 0
