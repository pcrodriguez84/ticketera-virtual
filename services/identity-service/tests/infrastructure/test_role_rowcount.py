"""Real SQLAlchemy result processing; synthetic close/reset, in-memory DB only."""

import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session

from app.application.administration import AuditContext, BootstrapAdmin
from app.application.errors import PersistenceError
from app.domain.user import Role
from app.infrastructure.db.models import UserRoleModel
from app.infrastructure.db.repository import SQLAlchemyUserRepository


class ResettingCursor:
    def __init__(self, cursor, owner):
        self.cursor = cursor
        self.owner = owner
        self.closed = False
        self.mutation = False

    def __getattr__(self, name):
        return getattr(self.cursor, name)

    def execute(self, sql, parameters=()):
        self.mutation = sql.startswith(("INSERT", "DELETE"))
        self.cursor.execute(sql, parameters)
        if self.mutation:
            self.owner.mutations.append(self)
        return self

    @property
    def rowcount(self):
        if self.closed:
            return -1
        if self.mutation and self.owner.override:
            return self.owner.count
        return self.cursor.rowcount

    def close(self):
        self.closed = True
        self.cursor.close()


class ResettingConnection:
    def __init__(self):
        self.connection = sqlite3.connect(":memory:")
        self.mutations = []
        self.override = False
        self.count = 1

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def cursor(self):
        return ResettingCursor(self.connection.cursor(), self)


@pytest.fixture
def database():
    driver = ResettingConnection()
    engine = create_engine("sqlite://", creator=lambda: driver)
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS identity")
        connection.exec_driver_sql(
            "CREATE TABLE identity.user_roles "
            "(user_id CHAR(32), role VARCHAR(32), PRIMARY KEY (user_id, role))"
        )
    try:
        yield engine, driver
    finally:
        engine.dispose()


def test_unpreserved_insert_loses_count_after_real_result_closes_cursor(database):
    engine, driver = database
    with Session(engine) as session:
        result = session.execute(
            insert(UserRoleModel).values(user_id=uuid4(), role="ADMIN")
        )
        assert driver.mutations[-1].closed
        assert result.rowcount == -1


@pytest.mark.parametrize("operation", ["assign_role", "revoke_role"])
def test_preserved_mutation_survives_cursor_reset_and_keeps_options(
    database, operation
):
    engine, driver = database
    target = uuid4()
    with Session(engine) as session:
        repo = SQLAlchemyUserRepository(session)
        repo.assign_role(target, Role.ADMIN)
        session.commit()
        captured = []
        execute = session.execute

        def capture(statement):
            captured.append(statement.get_execution_options())
            return execute(statement)

        session.execute = capture
        role = Role.CUSTOMER if operation == "assign_role" else Role.ADMIN
        getattr(repo, operation)(target, role)
        assert driver.mutations[-1].closed
        assert driver.mutations[-1].rowcount == -1
        assert captured[0]["preserve_rowcount"] is True
        if operation == "revoke_role":
            assert captured[0]["synchronize_session"] is False
        session.commit()


@pytest.mark.parametrize("count", [0, 2, -1, None])
@pytest.mark.parametrize("operation", ["assign_role", "revoke_role"])
def test_invalid_counts_reject_and_rollback_real_mutation(database, count, operation):
    engine, driver = database
    target = uuid4()
    with Session(engine) as session:
        repo = SQLAlchemyUserRepository(session)
        repo.assign_role(target, Role.ADMIN)
        session.commit()
        driver.override, driver.count = True, count
        with pytest.raises(PersistenceError):
            role = Role.CUSTOMER if operation == "assign_role" else Role.ADMIN
            getattr(repo, operation)(target, role)
        session.rollback()
        roles = (
            session.connection()
            .exec_driver_sql("SELECT role FROM identity.user_roles")
            .scalars()
            .all()
        )
        assert roles == ["ADMIN"]


@pytest.mark.parametrize("count", [1, 0, 2, -1, None])
def test_bootstrap_commit_noop_or_rollback_with_resetting_cursor(database, count):
    engine, driver = database
    target = uuid4()
    events = []
    with Session(engine) as session:
        SQLAlchemyUserRepository(session).assign_role(target, Role.CUSTOMER)
        session.commit()
    driver.override, driver.count = True, count

    class Repository(SQLAlchemyUserRepository):
        def get_by_id(self, identity):
            roles = self._session.scalars(
                select(UserRoleModel.role).where(UserRoleModel.user_id == identity)
            ).all()
            return SimpleNamespace(roles=tuple(Role(role) for role in roles))

    class Work:
        # This adapter models transactions only, not PostgreSQL policy or locks.
        def __enter__(self):
            self.session = Session(engine)
            self.users = Repository(self.session)
            return self

        def prepare_bootstrap(self):
            events.append("prepare")

        def commit(self):
            self.session.commit()
            events.append("commit")

        def __exit__(self, kind, value, traceback):
            if kind:
                self.session.rollback()
                events.append("rollback")
            self.session.close()
            events.append("close")

    def emit(event):
        events.append(event.result)

    bootstrap = BootstrapAdmin(Work, SimpleNamespace(emit=emit))
    context = AuditContext(uuid4(), "OPERATOR", "rowcount-offline")
    if count == 1:
        assert bootstrap.execute(str(target), context).result == "APPLIED"
        assert events == ["prepare", "commit", "close", "APPLIED"]
        mutations = len(driver.mutations)
        assert bootstrap.execute(str(target), context).result == "NO_CHANGE"
        assert len(driver.mutations) == mutations
        assert events[-4:] == ["prepare", "commit", "close", "NO_CHANGE"]
    else:
        with pytest.raises(PersistenceError):
            bootstrap.execute(str(target), context)
        assert events == ["prepare", "rollback", "close", "ERROR"]
    with Session(engine) as session:
        roles = set(session.scalars(select(UserRoleModel.role)))
        assert roles == ({"ADMIN", "CUSTOMER"} if count == 1 else {"CUSTOMER"})
