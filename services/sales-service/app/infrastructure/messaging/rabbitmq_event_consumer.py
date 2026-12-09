import logging
import time
from collections.abc import Callable
from contextlib import suppress
from threading import Event

import pika
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.application.use_cases.consume_event_published import consume_event_published
from app.core.config import Settings
from app.infrastructure.db.repositories.published_event_repository import (
    SqlAlchemyPublishedEventRepository,
)
from app.infrastructure.messaging.consumer_health import ConsumerHealthProbe
from app.infrastructure.messaging.event_published import (
    InvalidEventPublishedMessage,
    decode_event_published,
)

logger = logging.getLogger("app.event_consumer")
TRANSIENT_PROCESSING_ERRORS = (
    OperationalError,
    InterfaceError,
    TimeoutError,
    ConnectionError,
)


class RabbitMQEventConsumer:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        *,
        connection_factory: Callable | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if settings.rabbitmq_url is None:
            raise ValueError("SALES_SERVICE_RABBITMQ_URL is required")
        self.settings = settings
        self.session_factory = session_factory
        self.connection_factory = connection_factory or pika.BlockingConnection
        self.sleep = sleep
        self.health = ConsumerHealthProbe(
            settings.consumer_health_file,
            max_age_seconds=settings.consumer_health_max_age_seconds,
        )
        self.stopped = Event()

    def stop(self) -> None:
        self.stopped.set()

    def handle_delivery(self, channel, method, properties, body: bytes) -> None:
        delivery_tag = method.delivery_tag
        try:
            message = decode_event_published(
                body,
                message_id=properties.message_id,
                event_type=properties.type,
                content_type=properties.content_type,
                content_encoding=properties.content_encoding,
            )
        except InvalidEventPublishedMessage:
            channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
            self._log_rejection("invalid_message", properties, attempts=0)
            return

        for attempt in range(1, self.settings.consumer_max_attempts + 1):
            try:
                with self.session_factory() as session:
                    result = consume_event_published(
                        message,
                        repo=SqlAlchemyPublishedEventRepository(session),
                        session=session,
                    )
            except TRANSIENT_PROCESSING_ERRORS as exc:
                if attempt < self.settings.consumer_max_attempts:
                    delay = self.settings.consumer_retry_backoff_seconds * (
                        2 ** (attempt - 1)
                    )
                    self.sleep(delay)
                    continue
                channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
                self._log_rejection(
                    type(exc).__name__, properties, attempts=attempt, transient=True
                )
                return
            except Exception as exc:
                channel.basic_reject(delivery_tag=delivery_tag, requeue=False)
                self._log_rejection(
                    type(exc).__name__, properties, attempts=attempt, permanent=True
                )
                return

            channel.basic_ack(delivery_tag=delivery_tag)
            logger.info(
                "event_message_processed",
                extra={
                    "json_fields": {
                        **self._context(properties),
                        "eventId": str(message.event_id),
                        "version": message.version,
                        "result": result.value,
                        "attempt": attempt,
                    }
                },
            )
            return

    def run(self) -> None:
        while not self.stopped.is_set():
            connection = None
            try:
                with self.session_factory() as session:
                    session.execute(text("SELECT 1"))
                connection = self.connection_factory(
                    pika.URLParameters(self.settings.rabbitmq_url.get_secret_value())
                )
                channel = connection.channel()
                channel.basic_qos(prefetch_count=1)
                channel.basic_consume(
                    queue=self.settings.rabbitmq_queue,
                    on_message_callback=self.handle_delivery,
                    auto_ack=False,
                )
                self.health.mark_ready()
                logger.info(
                    "event_consumer_started",
                    extra={
                        "json_fields": {
                            "service": self.settings.service_name,
                            "queue": self.settings.rabbitmq_queue,
                        }
                    },
                )
                while (
                    not self.stopped.is_set() and connection.is_open and channel.is_open
                ):
                    connection.process_data_events(
                        time_limit=self.settings.consumer_process_events_timeout_seconds
                    )
                    self.health.mark_ready()
            except (pika.exceptions.AMQPError, SQLAlchemyError, OSError) as exc:
                logger.warning(
                    "event_consumer_connection_failed",
                    extra={
                        "json_fields": {
                            "service": self.settings.service_name,
                            "errorType": type(exc).__name__,
                        }
                    },
                )
            finally:
                self.health.mark_not_ready()
                if connection is not None:
                    with suppress(Exception):
                        connection.close()

            if not self.stopped.is_set():
                self.sleep(self.settings.consumer_reconnect_seconds)

        logger.info(
            "event_consumer_stopped",
            extra={"json_fields": {"service": self.settings.service_name}},
        )

    @staticmethod
    def _context(properties) -> dict:
        headers = properties.headers or {}
        correlation_id = headers.get("correlationId")
        return {
            "service": "sales-service",
            "messageId": properties.message_id,
            "correlationId": (
                correlation_id if isinstance(correlation_id, str) else None
            ),
        }

    def _log_rejection(
        self,
        error_type: str,
        properties,
        *,
        attempts: int,
        transient: bool = False,
        permanent: bool = False,
    ) -> None:
        logger.error(
            "event_message_rejected",
            extra={
                "json_fields": {
                    **self._context(properties),
                    "errorType": error_type,
                    "attempts": attempts,
                    "transient": transient,
                    "permanent": permanent,
                    "destination": "DLQ",
                }
            },
        )
