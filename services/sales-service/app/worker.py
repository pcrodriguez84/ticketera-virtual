import argparse
import logging
import time
from collections.abc import Sequence

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.application.use_cases.expire_reservations import expire_reservations_once
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.infrastructure.db.repositories.purchase_repository import (
    SqlAlchemyPurchaseRepository,
)
from app.infrastructure.db.session import get_engine, get_session_factory

logger = logging.getLogger("app.worker")


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Expire held reservations whose TTL has elapsed."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process a single batch and exit.",
    )
    return parser.parse_args(argv)


def process_batch(
    session_factory: sessionmaker[Session],
    *,
    batch_size: int,
) -> int:
    with session_factory() as session:
        try:
            return expire_reservations_once(
                repo=SqlAlchemyPurchaseRepository(session),
                session=session,
                batch_size=batch_size,
            )
        except Exception:
            session.rollback()
            raise


def run_worker(
    settings: Settings,
    *,
    once: bool,
    session_factory: sessionmaker[Session] | None = None,
) -> int:
    owned_engine: Engine | None = None
    if session_factory is None:
        owned_engine = get_engine(settings.database_url)
        session_factory = get_session_factory(owned_engine)

    batch_size = settings.reservation_expiration_batch_size
    poll_seconds = settings.reservation_expiration_poll_seconds
    logger.info(
        "worker_started",
        extra={
            "json_fields": {
                "service": settings.service_name,
                "batchSize": batch_size,
                "pollSeconds": poll_seconds,
                "once": once,
            }
        },
    )

    try:
        while True:
            try:
                processed = process_batch(session_factory, batch_size=batch_size)
            except Exception:
                logger.exception(
                    "expiration_batch_failed",
                    extra={
                        "json_fields": {
                            "service": settings.service_name,
                            "batchSize": batch_size,
                        }
                    },
                )
                if once:
                    return 1
            else:
                logger.info(
                    "expiration_batch_processed",
                    extra={
                        "json_fields": {
                            "service": settings.service_name,
                            "batchSize": batch_size,
                            "processed": processed,
                        }
                    },
                )
                if once:
                    return 0
                if processed >= batch_size:
                    continue

            try:
                time.sleep(poll_seconds)
            except KeyboardInterrupt:
                return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if owned_engine is not None:
            owned_engine.dispose()
        logger.info(
            "worker_stopped",
            extra={"json_fields": {"service": settings.service_name}},
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = get_settings()
    configure_logging(settings)
    return run_worker(settings, once=args.once)


if __name__ == "__main__":
    raise SystemExit(main())
