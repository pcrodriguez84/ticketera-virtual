"""Lazy application database, separate from the migration/integration factories."""

import logging
import os
from threading import Lock

import sqlalchemy as sa
from pydantic import SecretStr
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.application.errors import PersistenceError
from app.infrastructure.db.unit_of_work import SQLAlchemyUnitOfWork


class Database:
    def __init__(self, url: SecretStr | None):
        self._url = url
        self._engine = None
        self._sessions = None
        self._lock = Lock()

    def _prepare(self):
        engine = None
        try:
            if self._url is None or any(
                key.upper().startswith("PG") for key in os.environ
            ):
                raise ValueError()
            url = make_url(self._url.get_secret_value())
            if (
                url.drivername != "postgresql+psycopg"
                or not url.host
                or any(char in url.host for char in ",/\\")
                or any(c.isspace() for c in url.host)
                or url.port is None
                or not 1 <= url.port <= 65535
                or not url.database
                or not url.username
                or not url.password
                or url.query
            ):
                raise ValueError()
            engine = sa.create_engine(
                url,
                echo=False,
                echo_pool=False,
                hide_parameters=True,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=0,
                connect_args={"connect_timeout": 5},
                logging_name="identity_app",
                isolation_level="READ COMMITTED",
            )
            sessions = sessionmaker(
                bind=engine, expire_on_commit=False, autoflush=False
            )
            self._engine, self._sessions = engine, sessions
            return
        except Exception:
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    pass
        raise PersistenceError() from None

    def unit_of_work(self):
        if any(key.upper().startswith("PG") for key in os.environ):
            raise PersistenceError()
        for name in (
            "sqlalchemy.engine",
            "sqlalchemy.engine.Engine",
            "sqlalchemy.engine.Engine.identity_app",
            "sqlalchemy.pool",
            "psycopg",
        ):
            if logging.getLogger(name).isEnabledFor(logging.INFO):
                raise PersistenceError()
        with self._lock:
            if self._engine is None:
                self._prepare()
        return SQLAlchemyUnitOfWork(self._sessions)

    def close(self):
        with self._lock:
            engine, self._engine, self._sessions = self._engine, None, None
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    raise PersistenceError() from None
