import argparse
import signal
from collections.abc import Sequence
from types import FrameType

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.infrastructure.db.session import get_engine, get_session_factory
from app.infrastructure.messaging.consumer_health import ConsumerHealthProbe
from app.infrastructure.messaging.rabbitmq_event_consumer import RabbitMQEventConsumer


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Consume Sales event projections.")
    parser.add_argument("--healthcheck", action="store_true")
    return parser.parse_args(argv)


def run_consumer(
    settings: Settings,
    *,
    session_factory: sessionmaker[Session] | None = None,
    connection_factory=None,
    install_signal_handlers: bool = False,
) -> int:
    owned_engine: Engine | None = None
    if session_factory is None:
        owned_engine = get_engine(settings.database_url)
        session_factory = get_session_factory(owned_engine)

    consumer = RabbitMQEventConsumer(
        settings,
        session_factory,
        connection_factory=connection_factory,
    )

    def stop(_signum: int, _frame: FrameType | None) -> None:
        consumer.stop()

    previous_handlers = {}
    if install_signal_handlers:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.getsignal(signum)
            signal.signal(signum, stop)
    try:
        consumer.run()
        return 0
    finally:
        consumer.health.mark_not_ready()
        if install_signal_handlers:
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)
        if owned_engine is not None:
            owned_engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = get_settings()
    if args.healthcheck:
        probe = ConsumerHealthProbe(
            settings.consumer_health_file,
            max_age_seconds=settings.consumer_health_max_age_seconds,
        )
        return 0 if probe.is_ready() else 1

    configure_logging(settings)
    return run_consumer(settings, install_signal_handlers=True)


if __name__ == "__main__":
    raise SystemExit(main())
