"""SQL compilation, mapping and transaction lifecycle; no SQLite or real sockets."""

import subprocess
import sys
import traceback
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from pydantic import SecretStr
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, OperationalError
from test_integration_connections import forbid_network as forbid_network
from test_integration_fixture import _BLOCKED_CHILD, ROOT

from app.application.errors import DuplicateEmailError, PersistenceError
from app.domain.user import InvalidUserError, Role, User
from app.infrastructure.db.database import Database
from app.infrastructure.db.models import UserModel, UserRoleModel
from app.infrastructure.db.repository import SQLAlchemyUserRepository, database_failure
from app.infrastructure.db.unit_of_work import SQLAlchemyUnitOfWork

SECRET = "private-dsn-and-password-hash"


def user(roles=(Role.CUSTOMER,)):
    return User(
        id=uuid4(),
        email="Test@EXAMPLE.COM",
        display_name="Name",
        roles=roles,
        created_at=datetime.now(UTC),
    )


def error(
    sqlstate="23505",
    constraint="uq_users_email",
    schema="identity",
    table="users",
    error_type=IntegrityError,
):
    origin = Exception(SECRET)
    origin.sqlstate = sqlstate
    origin.diag = SimpleNamespace(
        constraint_name=constraint, schema_name=schema, table_name=table
    )
    return error_type("INSERT " + SECRET, {"hash": SECRET}, origin)


class SessionDouble:
    def __init__(self, failure=None):
        self.events = []
        self.failure = failure
        self.entity = None
        self.statement = None

    def _event(self, name):
        self.events.append(name)
        if self.failure == name:
            raise error()

    def begin(self):
        self._event("begin")

    def add(self, entity):
        self.entity = entity
        self._event("add")

    def flush(self):
        self._event("flush")

    def commit(self):
        self._event("commit")

    def rollback(self):
        self._event("rollback")

    def close(self):
        self._event("close")

    def execute(self, statement):
        self.statement = statement
        self._event("execute")
        return SimpleNamespace(scalar_one_or_none=lambda: self.entity)


def test_graph_is_staged_and_committed_once_with_all_explicit_roles():
    session = SessionDouble()
    subject = user((Role.EVENT_OWNER, Role.ADMIN))
    work = SQLAlchemyUnitOfWork(lambda: session)
    with work:
        repository = work.users
        repository.add(subject, SECRET)
        assert session.events == ["begin", "add", "flush"]
        assert session.entity.password_hash == SECRET
        assert {row.role for row in session.entity.roles} == {"ADMIN", "EVENT_OWNER"}
        assert all(row.user_id == subject.id for row in session.entity.roles)
        work.commit()
        with pytest.raises(PersistenceError):
            work.commit()
    assert session.events == ["begin", "add", "flush", "commit", "close"]
    with pytest.raises(PersistenceError):
        repository.get_by_email(subject.email)
    with pytest.raises(PersistenceError):
        work.__enter__()


@pytest.mark.parametrize(
    "failure", ["begin", "add", "flush", "commit", "rollback", "close"]
)
def test_every_failure_closes_and_never_exposes_driver_inputs(failure):
    session = SessionDouble(failure)
    with pytest.raises((DuplicateEmailError, PersistenceError)) as caught:
        with SQLAlchemyUnitOfWork(lambda: session) as work:
            work.users.add(user(), SECRET)
            if failure not in ("rollback", "close"):
                work.commit()
    assert session.events[-1] == "close"
    if failure in ("begin", "add", "flush", "commit", "rollback"):
        assert "rollback" in session.events
    assert SECRET not in "".join(traceback.format_exception(caught.value))


def test_no_implicit_commit_and_interruptions_roll_back():
    for exception in (None, KeyboardInterrupt):
        session = SessionDouble()
        if exception:
            with pytest.raises(KeyboardInterrupt):
                with SQLAlchemyUnitOfWork(lambda current=session: current) as work:
                    work.users.add(user(), SECRET)
                    raise exception()
        else:
            with SQLAlchemyUnitOfWork(lambda current=session: current) as work:
                work.users.add(user(), SECRET)
        assert session.events[-2:] == ["rollback", "close"]
        assert "commit" not in session.events


def test_empty_roles_rechecked_at_persistence_boundary():
    subject = user()
    object.__setattr__(subject, "roles", ())
    session = SessionDouble()
    with pytest.raises(InvalidUserError):
        with SQLAlchemyUnitOfWork(lambda: session) as work:
            work.users.add(subject, SECRET)
    assert session.events == ["begin", "rollback", "close"]


@pytest.mark.parametrize(
    "role_set", [(Role.ADMIN,), (Role.ADMIN, Role.EVENT_OWNER), (Role.CUSTOMER,)]
)
def test_reads_return_domain_user_no_credentials_and_bound_normalized_predicate(
    role_set,
):
    subject = user(role_set)
    session = SessionDouble()
    session.entity = UserModel(
        id=subject.id,
        email=subject.email,
        display_name=subject.display_name,
        password_hash=SECRET,
        created_at=subject.created_at,
    )
    session.entity.roles = [
        UserRoleModel(user_id=subject.id, role=role.value) for role in role_set
    ]
    repo = SQLAlchemyUserRepository(session)
    loaded = repo.get_by_email("  TEST@example.com ")
    assert loaded.email == "test@example.com" and set(loaded.roles) == set(role_set)
    assert not hasattr(loaded, "password_hash") and SECRET not in repr(loaded)
    compiled = session.statement.compile(dialect=postgresql.dialect())
    assert compiled.params == {"email_1": "test@example.com"}
    assert "identity.users" in str(compiled)
    assert "events." not in str(compiled) and "sales." not in str(compiled)
    assert repo.get_by_id(subject.id).id == subject.id
    assert session.statement.compile(dialect=postgresql.dialect()).params == {
        "id_1": subject.id
    }


def test_missing_users_and_invalid_email_lookup():
    session = SessionDouble()
    repo = SQLAlchemyUserRepository(session)
    assert repo.get_by_email("missing@example.com") is None
    before = list(session.events)
    with pytest.raises(ValueError):
        repo.get_by_email("invalid")
    assert session.events == before


@pytest.mark.parametrize(
    "changes",
    [
        {"sqlstate": "23503"},
        {"constraint": "pk_users"},
        {"schema": "events"},
        {"table": "user_roles"},
        {"error_type": OperationalError},
    ],
)
def test_only_exact_email_unique_violation_is_translated(changes):
    assert database_failure(error()) is DuplicateEmailError
    assert database_failure(error(**changes)) is PersistenceError


def test_database_is_lazy_uses_private_session_factory_and_disposes(monkeypatch):
    events = []
    engine = SimpleNamespace(dispose=lambda: events.append("dispose"))

    def create(url, **kwargs):
        events.append("engine")
        assert url.drivername == "postgresql+psycopg" and url.database == "identity_app"
        assert (
            kwargs["hide_parameters"] and not kwargs["echo"] and not kwargs["echo_pool"]
        )
        assert kwargs["connect_args"] == {"connect_timeout": 5}
        return engine

    # Session construction itself does not connect. No real Engine is created.
    monkeypatch.setattr(sa, "create_engine", create)
    database = Database(
        SecretStr(
            "postgresql+psycopg://identity_app:synthetic@postgres:5432/identity_app"
        )
    )
    assert not events
    first, second = database.unit_of_work(), database.unit_of_work()
    assert first is not second and events == ["engine"]
    database.close()
    assert events == ["engine", "dispose"]


@pytest.mark.parametrize(
    "url",
    [
        None,
        "postgresql://u:p@postgres:5432/test",
        "postgresql+psycopg://u:p@postgres/test",
        "postgresql+psycopg://u:p@postgres:5432/test?host=other",
        "postgresql+psycopg://u:p@postgres:0/test",
    ],
)
def test_database_configuration_has_no_implicit_or_shared_fallback(url):
    database = Database(SecretStr(url) if url else None)
    with pytest.raises(PersistenceError) as caught:
        database.unit_of_work()
    assert str(caught.value) == "Identity persistence failed"


def test_database_rejects_inherited_libpq_and_sql_logging(monkeypatch):
    import logging

    database = Database(SecretStr("postgresql+psycopg://u:p@postgres:5432/test"))
    monkeypatch.setenv("PGHOST", "shared-database")
    with pytest.raises(PersistenceError):
        database.unit_of_work()
    monkeypatch.delenv("PGHOST")
    logger = logging.getLogger("sqlalchemy.engine")
    previous = logger.level
    try:
        logger.setLevel(logging.INFO)
        with pytest.raises(PersistenceError):
            database.unit_of_work()
    finally:
        logger.setLevel(previous)


def test_session_begin_interruption_still_closes():
    session = SessionDouble()

    def interrupt():
        raise KeyboardInterrupt()

    session.begin = interrupt
    with pytest.raises(KeyboardInterrupt):
        with SQLAlchemyUnitOfWork(lambda: session):
            pytest.fail("work must not begin")
    assert session.events == ["rollback", "close"]


def test_engine_is_disposed_if_session_factory_cannot_be_prepared(monkeypatch):
    from app.infrastructure.db import database as module

    events = []
    monkeypatch.setattr(
        sa,
        "create_engine",
        lambda *a, **kw: SimpleNamespace(dispose=lambda: events.append("dispose")),
    )

    def fail(**kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(module, "sessionmaker", fail)
    instance = Database(SecretStr("postgresql+psycopg://u:p@postgres:5432/test"))
    with pytest.raises(PersistenceError) as caught:
        instance.unit_of_work()
    assert events == ["dispose"]
    assert SECRET not in "".join(traceback.format_exception(caught.value))


def test_persistence_cases_collect_offline_and_execution_is_explicitly_blocked():
    script = (
        _BLOCKED_CHILD
        + """
import pytest
path = 'integration/persistence_cases.py'
assert pytest.main(['--collect-only','-o','addopts=',path]) == 0
node = path + '::test_registration_hash_and_uniqueness'
raise SystemExit(pytest.main(['--tb=short',node]))
"""
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode != 0
    assert "5 tests collected" in result.stdout
    assert (
        "B4/B5 PostgreSQL requires inspected B6 Compose"
        in result.stdout + result.stderr
    )
    assert "skipped" not in result.stdout
