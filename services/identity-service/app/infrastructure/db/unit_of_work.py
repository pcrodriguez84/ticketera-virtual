from collections.abc import Callable

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.application.errors import B7StorageError, PersistenceError
from app.infrastructure.db.admin_policy import (
    ROLE_LOCK_KEY,
    ROLE_LOCK_SQL,
    verify_bootstrap_account,
)
from app.infrastructure.db.repository import SQLAlchemyUserRepository, database_failure


class SQLAlchemyUnitOfWork:
    def __init__(self, session_factory: Callable[[], Session]):
        self._factory = session_factory
        self._session = None
        self._users = None
        self._used = False
        self._committed = False
        self._admin_prepared = False
        self.outcome_unknown = False

    def prepare_administration(self, *, mutate):
        if self._session is None or self._committed or self._admin_prepared:
            raise PersistenceError()
        stage = "ADMIN_CONNECTION"
        try:
            # First connection acquisition, before any business query/snapshot.
            connection = self._session.connection(
                execution_options={"isolation_level": "READ COMMITTED"}
            )
            stage = "ADMIN_ISOLATION"
            if (
                connection.dialect.name != "postgresql"
                or connection.dialect.driver != "psycopg"
                or connection.get_isolation_level() != "READ COMMITTED"
            ):
                raise PersistenceError()
            if mutate:
                stage = "ADMIN_LOCK"
                connection.execute(
                    ROLE_LOCK_SQL,
                    {"namespace": ROLE_LOCK_KEY[0], "operation": ROLE_LOCK_KEY[1]},
                )
            self._admin_prepared = True
        except Exception:
            raise B7StorageError(stage) from None

    def prepare_bootstrap(self):
        self.prepare_administration(mutate=True)
        try:
            verify_bootstrap_account(self._session.connection())
        except B7StorageError:
            raise
        except Exception:
            raise B7StorageError("BOOTSTRAP_ACCOUNT") from None

    @property
    def users(self):
        if self._session is None or self._committed:
            raise PersistenceError()
        return self._users

    def __enter__(self):
        if self._used:
            raise PersistenceError()
        self._used = True
        failure = None
        try:
            self._session = self._factory()
            self._session.begin()
            self._users = SQLAlchemyUserRepository(self._session)
        except Exception as error:
            failure = database_failure(error)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        if failure is not None:
            self.__exit__(None, None, None)
            raise failure() from None
        return self

    def commit(self):
        if self._session is None or self._committed:
            raise PersistenceError()
        failure = None
        try:
            self._session.commit()
        except SQLAlchemyError as error:
            self.outcome_unknown = True
            failure = database_failure(error)
        if failure is not None:
            raise failure() from None
        self._committed = True
        self._users.deactivate()

    def __exit__(self, exc_type, exc_value, traceback):
        session, self._session = self._session, None
        if self._users is not None:
            self._users.deactivate()
        cleanup_failed = False
        if session is not None:
            try:
                if not self._committed:
                    session.rollback()
            except Exception:
                cleanup_failed = True
            finally:
                try:
                    session.close()
                except Exception:
                    cleanup_failed = True
        if cleanup_failed:
            self.outcome_unknown = True
            raise PersistenceError() from None
