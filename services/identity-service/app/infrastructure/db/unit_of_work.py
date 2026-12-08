from collections.abc import Callable

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.application.errors import PersistenceError
from app.infrastructure.db.repository import SQLAlchemyUserRepository, database_failure


class SQLAlchemyUnitOfWork:
    def __init__(self, session_factory: Callable[[], Session]):
        self._factory = session_factory
        self._session = None
        self._users = None
        self._used = False
        self._committed = False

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
            raise PersistenceError() from None
