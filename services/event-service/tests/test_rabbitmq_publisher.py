from datetime import UTC, datetime
from uuid import uuid4

import pika

from app.application.ports.event_publisher import PublishOutcome
from app.domain.outbox import OutboxMessageRecord, OutboxStatus
from app.infrastructure.messaging.rabbitmq_publisher import (
    RabbitMQPublisher,
    RabbitMQPublisherConfig,
    sanitize_error_message,
)


def _msg():
    now = datetime.now(UTC)
    return OutboxMessageRecord(
        id=uuid4(),
        aggregate_type="event",
        aggregate_id=uuid4(),
        event_type="event.published.v1",
        aggregate_version=1,
        payload={"messageId": str(uuid4())},
        status=OutboxStatus.PROCESSING,
        attempts=1,
        available_at=now,
        locked_at=now,
        locked_by="w1",
        last_error=None,
        correlation_id="c1",
        created_at=now,
        published_at=None,
    )


class FakeChannel:
    def __init__(self):
        self.is_open = True
        self.published = []
        self.return_callbacks = []
        self.confirmed = False
        self.declared = []

    def confirm_delivery(self):
        self.confirmed = True

    def add_on_return_callback(self, cb):
        self.return_callbacks.append(cb)

    def exchange_declare(self, **kwargs):
        self.declared.append(kwargs)

    def basic_publish(self, **kwargs):
        self.published.append(kwargs)
        return None  # pika 1.x confirm mode ACK

    def close(self):
        self.is_open = False


class FakeConnection:
    def __init__(self, channel):
        self.is_open = True
        self._channel = channel
        self.processed = 0

    def channel(self):
        return self._channel

    def process_data_events(self, time_limit=0):
        self.processed += 1

    def close(self):
        self.is_open = False


def _publisher(channel, connection):
    pub = RabbitMQPublisher(
        RabbitMQPublisherConfig(
            url="amqp://guest:guest@localhost:5672/%2F",
            exchange="ticketera.events",
            exchange_type="topic",
            routing_key="event.published.v1",
            publish_timeout_seconds=5,
            confirm_timeout_seconds=5,
            mandatory=True,
        )
    )
    pub._channel = channel
    pub._connection = connection
    return pub


def test_publish_ack_returns_acked_not_unconfirmed():
    ch = FakeChannel()
    conn = FakeConnection(ch)
    pub = _publisher(ch, conn)
    result = pub.publish(_msg())

    assert result.outcome == PublishOutcome.ACKED
    assert ch.confirmed is False  # already "connected" fake; no ensure path
    assert len(ch.published) == 1
    assert ch.published[0]["mandatory"] is True
    assert conn.processed == 1


def test_publish_unroutable_exception_is_not_sent():
    class UnroutableChannel(FakeChannel):
        def basic_publish(self, **kwargs):
            self.published.append(kwargs)
            raise pika.exceptions.UnroutableError([])

    ch = UnroutableChannel()
    conn = FakeConnection(ch)
    pub = _publisher(ch, conn)
    result = pub.publish(_msg())

    assert result.outcome == PublishOutcome.RETURNED_UNROUTABLE
    assert result.error is not None
    assert "UnroutableError" in result.error


def test_publish_nack_exception_is_not_sent():
    class NackChannel(FakeChannel):
        def basic_publish(self, **kwargs):
            self.published.append(kwargs)
            raise pika.exceptions.NackError([])

    ch = NackChannel()
    conn = FakeConnection(ch)
    pub = _publisher(ch, conn)
    result = pub.publish(_msg())

    assert result.outcome == PublishOutcome.NACKED
    assert "NackError" in (result.error or "")


def test_publish_return_callback_marks_unroutable():
    ch = FakeChannel()
    conn = FakeConnection(ch)
    pub = _publisher(ch, conn)
    ch.add_on_return_callback(pub._on_return)

    def basic_publish(**kwargs):
        ch.published.append(kwargs)
        for cb in ch.return_callbacks:
            method = type("M", (), {"reply_code": 312, "reply_text": "NO_ROUTE"})()
            cb(ch, method, None, b"body")
        return None

    ch.basic_publish = basic_publish
    result = pub.publish(_msg())

    assert result.outcome == PublishOutcome.RETURNED_UNROUTABLE
    assert "312" in (result.error or "")
    assert "NO_ROUTE" in (result.error or "")


def test_sanitize_error_message_redacts_amqp_credentials():
    msg = "Connection failed amqp://guest:secret@rabbitmq:5672/%2F timeout"
    sanitized = sanitize_error_message(msg)
    assert "secret" not in sanitized
    assert "guest:secret" not in sanitized
    assert "amqp://***@rabbitmq:5672/%2F" in sanitized
