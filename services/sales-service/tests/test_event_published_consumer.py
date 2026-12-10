import json
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.exc import OperationalError

from app.application.use_cases.consume_event_published import EventConsumptionResult
from app.core.config import Settings
from app.infrastructure.messaging import rabbitmq_event_consumer as consumer_module
from app.infrastructure.messaging.consumer_health import ConsumerHealthProbe
from app.infrastructure.messaging.rabbitmq_event_consumer import RabbitMQEventConsumer


def payload():
    message_id = uuid4()
    return {
        "messageId": str(message_id),
        "eventId": str(uuid4()),
        "version": 2,
        "occurredAt": "2026-12-09T12:00:00Z",
        "data": {
            "title": "Evento publicado",
            "startsAt": "2026-12-10T20:00:00Z",
            "endsAt": "2026-12-10T22:00:00Z",
            "venue": {"name": "Teatro", "city": "La Plata"},
        },
    }


def properties(body):
    return SimpleNamespace(
        message_id=json.loads(body)["messageId"],
        type="event.published.v1",
        content_type="application/json",
        content_encoding="utf-8",
        headers={"correlationId": "corr-test"},
    )


class Channel:
    def __init__(self, events=None):
        self.events = events if events is not None else []
        self.acks = []
        self.rejects = []
        self.is_open = True
        self.qos = None
        self.consume = None

    def basic_ack(self, delivery_tag):
        self.acks.append(delivery_tag)
        self.events.append("ack")

    def basic_reject(self, delivery_tag, requeue):
        self.rejects.append((delivery_tag, requeue))
        self.events.append("reject")

    def basic_qos(self, prefetch_count):
        self.qos = prefetch_count

    def basic_consume(self, queue, on_message_callback, auto_ack):
        self.consume = (queue, on_message_callback, auto_ack)


class Begin:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        self.session.events.append("begin")
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is None:
            self.session.events.append("commit")
            if self.session.fail_commit:
                self.session.fail_commit = False
                raise transient_error()
        return False


class Session:
    def __init__(self, events, *, fail_commit=False):
        self.events = events
        self.fail_commit = fail_commit

    def begin(self):
        return Begin(self)

    def execute(self, statement):
        self.events.append("availability")


class SessionFactory:
    def __init__(self, events, *, fail_first_commit=False):
        self.events = events
        self.fail_first_commit = fail_first_commit
        self.sessions = 0

    def __call__(self):
        fail_commit = self.fail_first_commit and self.sessions == 0
        self.sessions += 1
        return SessionContext(Session(self.events, fail_commit=fail_commit))


class SessionContext:
    def __init__(self, session):
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, exc_type, exc, traceback):
        return False


def transient_error():
    return OperationalError("statement", {}, Exception("transient"))


def make_consumer(tmp_path, monkeypatch, process, *, fail_first_commit=False):
    events = []
    factory = SessionFactory(events, fail_first_commit=fail_first_commit)
    monkeypatch.setattr(consumer_module, "consume_event_published", process)
    settings = Settings(
        rabbitmq_url="amqp://consumer:secret@rabbitmq:5672/%2F",
        consumer_health_file=str(tmp_path / "consumer.health"),
        consumer_retry_backoff_seconds=0.25,
        consumer_max_attempts=3,
    )
    consumer = RabbitMQEventConsumer(
        settings,
        factory,
        sleep=lambda delay: events.append(("sleep", delay)),
    )
    return consumer, events, factory


def successful_process(message, *, repo, session):
    with session.begin():
        session.events.append("process")
        return EventConsumptionResult.APPLIED


def test_ack_happens_after_successful_commit(tmp_path, monkeypatch) -> None:
    consumer, events, _ = make_consumer(tmp_path, monkeypatch, successful_process)
    channel = Channel(events)
    body = json.dumps(payload()).encode()

    consumer.handle_delivery(
        channel, SimpleNamespace(delivery_tag=10), properties(body), body
    )

    assert events == ["begin", "process", "commit", "ack"]
    assert channel.acks == [10]
    assert channel.rejects == []


def test_commit_failure_is_retried_without_early_ack(tmp_path, monkeypatch) -> None:
    consumer, events, factory = make_consumer(
        tmp_path,
        monkeypatch,
        successful_process,
        fail_first_commit=True,
    )
    channel = Channel(events)
    body = json.dumps(payload()).encode()

    consumer.handle_delivery(
        channel, SimpleNamespace(delivery_tag=11), properties(body), body
    )

    assert factory.sessions == 2
    assert channel.acks == [11]
    assert channel.rejects == []
    assert events.index("commit") < events.index("ack")
    assert events.count("ack") == 1


def test_transient_errors_use_bounded_backoff_then_ack(tmp_path, monkeypatch) -> None:
    attempts = []

    def flaky_process(message, *, repo, session):
        with session.begin():
            attempts.append(1)
            if len(attempts) < 3:
                raise transient_error()
            return EventConsumptionResult.APPLIED

    consumer, events, _ = make_consumer(tmp_path, monkeypatch, flaky_process)
    channel = Channel(events)
    body = json.dumps(payload()).encode()

    consumer.handle_delivery(
        channel, SimpleNamespace(delivery_tag=12), properties(body), body
    )

    assert len(attempts) == 3
    assert ("sleep", 0.25) in events
    assert ("sleep", 0.5) in events
    assert channel.acks == [12]
    assert channel.rejects == []


def test_exhausted_transient_errors_reject_to_dlq_without_requeue(
    tmp_path, monkeypatch
) -> None:
    attempts = []

    def unavailable(message, *, repo, session):
        with session.begin():
            attempts.append(1)
            raise transient_error()

    consumer, _, _ = make_consumer(tmp_path, monkeypatch, unavailable)
    channel = Channel()
    body = json.dumps(payload()).encode()

    consumer.handle_delivery(
        channel, SimpleNamespace(delivery_tag=13), properties(body), body
    )

    assert len(attempts) == 3
    assert channel.acks == []
    assert channel.rejects == [(13, False)]


def test_permanent_failure_rejects_immediately(tmp_path, monkeypatch) -> None:
    calls = []

    def permanent_failure(message, *, repo, session):
        with session.begin():
            calls.append(1)
            raise ValueError("permanent")

    consumer, events, _ = make_consumer(tmp_path, monkeypatch, permanent_failure)
    channel = Channel(events)
    body = json.dumps(payload()).encode()

    consumer.handle_delivery(
        channel, SimpleNamespace(delivery_tag=14), properties(body), body
    )

    assert len(calls) == 1
    assert not any(isinstance(event, tuple) and event[0] == "sleep" for event in events)
    assert channel.rejects == [(14, False)]


def test_invalid_message_is_rejected_without_opening_session(
    tmp_path, monkeypatch
) -> None:
    def should_not_process(message, *, repo, session):
        raise AssertionError("invalid message reached application")

    consumer, _, factory = make_consumer(tmp_path, monkeypatch, should_not_process)
    channel = Channel()

    consumer.handle_delivery(
        channel,
        SimpleNamespace(delivery_tag=15),
        SimpleNamespace(
            message_id="invalid",
            type="event.published.v1",
            content_type="application/json",
            content_encoding="utf-8",
            headers=None,
        ),
        b"not-json",
    )

    assert factory.sessions == 0
    assert channel.acks == []
    assert channel.rejects == [(15, False)]


def test_duplicate_result_is_acknowledged_after_commit(tmp_path, monkeypatch) -> None:
    def duplicate(message, *, repo, session):
        with session.begin():
            return EventConsumptionResult.DUPLICATE

    consumer, events, _ = make_consumer(tmp_path, monkeypatch, duplicate)
    channel = Channel(events)
    body = json.dumps(payload()).encode()

    consumer.handle_delivery(
        channel, SimpleNamespace(delivery_tag=16), properties(body), body
    )

    assert channel.acks == [16]
    assert events[-2:] == ["commit", "ack"]


def test_run_configures_single_unacknowledged_delivery_and_health(
    tmp_path, monkeypatch
) -> None:
    consumer, _, _ = make_consumer(tmp_path, monkeypatch, successful_process)
    channel = Channel()

    class Connection:
        is_open = True

        def channel(self):
            return channel

        def process_data_events(self, time_limit):
            assert time_limit == 1.0
            consumer.stop()

        def close(self):
            self.is_open = False

    consumer.connection_factory = lambda parameters: Connection()

    consumer.run()

    assert channel.qos == 1
    assert channel.consume[0] == "sales.event-published"
    assert channel.consume[2] is False
    assert not consumer.health.is_ready()


def test_health_probe_rejects_stale_heartbeat(tmp_path) -> None:
    path = tmp_path / "health"
    probe = ConsumerHealthProbe(str(path), max_age_seconds=10)

    assert not probe.is_ready()
    path.write_text("0", encoding="utf-8")
    assert not probe.is_ready()
    probe.mark_ready()
    assert probe.is_ready()
    probe.mark_not_ready()
    assert not probe.is_ready()
