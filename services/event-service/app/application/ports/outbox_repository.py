from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.outbox import OutboxMessageRecord


class OutboxRepository(Protocol):
    def claim_batch(
        self,
        *,
        worker_id: str,
        batch_size: int,
        now: datetime,
    ) -> list[OutboxMessageRecord]: ...

    def mark_sent(
        self,
        *,
        message_id: UUID,
        worker_id: str,
        sent_at: datetime,
    ) -> bool: ...

    def mark_retry(
        self,
        *,
        message_id: UUID,
        worker_id: str,
        available_at: datetime,
        last_error: str,
    ) -> bool: ...

    def mark_failed(
        self,
        *,
        message_id: UUID,
        worker_id: str,
        last_error: str,
        failed_at: datetime,
    ) -> bool: ...

    def reclaim_stale_processing(
        self,
        *,
        stale_before: datetime,
        now: datetime,
    ) -> int: ...

    def count_by_status(self) -> dict[str, int]: ...
