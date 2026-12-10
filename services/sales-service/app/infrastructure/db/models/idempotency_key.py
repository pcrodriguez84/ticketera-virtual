from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.infrastructure.db.base import Base

SCHEMA = get_settings().db_schema


class IdempotencyKeyModel(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        CheckConstraint(
            "operation IN ('RESERVATION_CREATE', 'PURCHASE_CREATE')",
            name="operation_valid",
        ),
        CheckConstraint(
            "(operation = 'RESERVATION_CREATE' "
            "AND result = 'RESERVATION_CREATED' AND response_status = 201) "
            "OR (operation = 'PURCHASE_CREATE' "
            "AND ((result = 'PURCHASE_CONFIRMED' AND response_status = 201) "
            "OR (result IN ('PAYMENT_DECLINED', 'RESERVATION_EXPIRED', "
            "'RESERVATION_NOT_HELD') AND response_status = 409)))",
            name="result_valid",
        ),
        UniqueConstraint(
            "operation",
            "customer_id",
            "key",
            name="uq_idempotency_keys_operation_customer_id_key",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(String(40), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
