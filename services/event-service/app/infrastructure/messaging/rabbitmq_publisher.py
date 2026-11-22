from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

import pika

from app.application.ports.event_publisher import (
    EventPublisher,
    PublishOutcome,
    PublishResult,
)
from app.domain.outbox import OutboxMessageRecord

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class RabbitMQPublisherConfig:
    url: str
    exchange: str
    exchange_type: str
    routing_key: str
    publish_timeout_seconds: float
    confirm_timeout_seconds: float
    mandatory: bool


class RabbitMQPublisher(EventPublisher):
    def __init__(self, config: RabbitMQPublisherConfig) -> None:
        self._config = config
        self._connection: pika.BlockingConnection | None = None
        self._channel: pika.adapters.blocking_connection.BlockingChannel | None = None
        self._returned_messages: list[tuple[int, str]] = []

    def close(self) -> None:
        try:
            if self._channel and self._channel.is_open:
                self._channel.close()
        finally:
            self._channel = None
            if self._connection and self._connection.is_open:
                self._connection.close()
            self._connection = None

    def publish(self, message: OutboxMessageRecord) -> PublishResult:
        try:
            self._ensure_connection()
            assert self._channel is not None
            self._returned_messages.clear()

            body = json.dumps(
                message.payload, separators=(",", ":"), ensure_ascii=False
            )
            properties = pika.BasicProperties(
                content_type="application/json",
                content_encoding="utf-8",
                delivery_mode=pika.DeliveryMode.Persistent,
                message_id=str(message.id),
                type=message.event_type,
                timestamp=int(message.created_at.timestamp()),
                headers={"correlationId": message.correlation_id}
                if message.correlation_id
                else None,
            )

            self._channel.basic_publish(
                exchange=self._config.exchange,
                routing_key=self._config.routing_key,
                body=body.encode("utf-8"),
                properties=properties,
                mandatory=self._config.mandatory,
            )
            self._drain_events()

            # In pika 1.x confirm mode, basic_publish returns None on ACK and
            # raises UnroutableError/NackError for those outcomes. A defensive
            # return-callback check protects against unexpected driver behavior.
            if self._returned_messages:
                reply_code, reply_text = self._returned_messages[-1]
                return PublishResult(
                    outcome=PublishOutcome.RETURNED_UNROUTABLE,
                    error=sanitize_error_message(
                        f"unroutable:{reply_code}:{reply_text}"
                    ),
                )

            return PublishResult(outcome=PublishOutcome.ACKED)
        except (
            pika.exceptions.UnroutableError,
            pika.exceptions.NackError,
        ) as exc:
            self._safe_close()
            outcome = (
                PublishOutcome.RETURNED_UNROUTABLE
                if isinstance(exc, pika.exceptions.UnroutableError)
                else PublishOutcome.NACKED
            )
            return PublishResult(outcome=outcome, error=_safe_error(exc))
        except Exception as exc:  # noqa: BLE001
            self._safe_close()
            logger.warning("rabbitmq_publish_failed", exc_info=True)
            return PublishResult(outcome=PublishOutcome.FAILED, error=_safe_error(exc))

    def _ensure_connection(self) -> None:
        if self._connection and self._connection.is_open and self._channel:
            if self._channel.is_open:
                return
        self._safe_close()

        params = pika.URLParameters(self._config.url)
        # pika BlockingConnection does not expose an independent publisher-confirm
        # timeout. We bound blocked-connection waits and rely on broker/socket
        # behavior plus process-level supervision for hard stalls.
        params.blocked_connection_timeout = self._config.publish_timeout_seconds
        params.heartbeat = max(30, int(self._config.publish_timeout_seconds * 2))
        self._connection = pika.BlockingConnection(params)
        self._channel = self._connection.channel()
        self._channel.confirm_delivery()
        self._channel.add_on_return_callback(self._on_return)
        self._channel.exchange_declare(
            exchange=self._config.exchange,
            exchange_type=self._config.exchange_type,
            durable=True,
        )

    def _on_return(self, channel, method, properties, body):  # noqa: ANN001, ARG002
        self._returned_messages.append(
            (int(method.reply_code), sanitize_error_message(str(method.reply_text)))
        )

    def _drain_events(self) -> None:
        if not self._connection or not self._connection.is_open:
            return
        self._connection.process_data_events(time_limit=0)

    def _safe_close(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001
            logger.warning("rabbitmq_close_failed", exc_info=True)
            self._channel = None
            self._connection = None


def _safe_error(exc: Exception) -> str:
    name = type(exc).__name__
    msg = sanitize_error_message(str(exc))
    if not msg:
        return name
    return f"{name}:{msg[:200]}"


def sanitize_error_message(message: str) -> str:
    sanitized = message.replace("\n", " ").strip()
    # redact amqp/amqps credentials in URLs
    sanitized = re.sub(
        r"(amqps?://)([^@\s/]+)@",
        r"\1***@",
        sanitized,
        flags=re.IGNORECASE,
    )
    return sanitized
