"""Offline SQL/transaction/privilege contracts, not PostgreSQL ACL evidence."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app.application.administration import AuditContext, AuditEvent
from app.application.errors import PersistenceError
from app.domain.user import Role
from app.infrastructure.audit import JsonAudit
from app.infrastructure.db.admin_policy import (
    BOOTSTRAP_ACCESS_SQL,
    ROLE_LOCK_KEY,
    ROLE_LOCK_SQL,
    verify_bootstrap_account,
)
from app.infrastructure.db.migration_online import _PRIVILEGES_SQL
from app.infrastructure.db.repository import SQLAlchemyUserRepository
from app.infrastructure.db.unit_of_work import SQLAlchemyUnitOfWork


class Connection:
    dialect = SimpleNamespace(name="postgresql", driver="psycopg")
    engine = SimpleNamespace(url=SimpleNamespace(username="bootstrap"))

    def __init__(self):
        from app.infrastructure.db.migration_online import (
            _FORBIDDEN_PRIVILEGES,
            _REQUIRED_PRIVILEGES,
        )

        self.flags = {
            **dict.fromkeys(_REQUIRED_PRIVILEGES, True),
            **dict.fromkeys(_FORBIDDEN_PRIVILEGES, False),
            "identity_create": False,
        }
        self.access = {
            "login_user": "bootstrap",
            "effective_user": "bootstrap",
            "users_read": True,
            "roles_read": True,
            "roles_insert": True,
            "users_write": False,
            "users_column_write": False,
            "roles_write": False,
            "roles_column_write": False,
            "foreign_data_read": False,
        }
        self.calls = []
        self.isolation = "READ COMMITTED"
        self.fail = False

    def get_isolation_level(self):
        return self.isolation

    def execute(self, statement, params=None):
        self.calls.append((statement, params))
        if self.fail:
            raise SQLAlchemyError("synthetic-secret")
        row = self.flags if statement is _PRIVILEGES_SQL else self.access
        return SimpleNamespace(mappings=lambda: SimpleNamespace(one=lambda: row))


class Session:
    def __init__(self):
        self.conn = Connection()
        self.events = []

    def begin(self):
        self.events.append("begin")

    def connection(self, **kwargs):
        self.events.append(kwargs)
        return self.conn

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


@pytest.mark.parametrize("bootstrap", [False, True])
def test_shared_transaction_lock_first_business_snapshot_and_lifecycle(bootstrap):
    session = Session()
    with SQLAlchemyUnitOfWork(lambda: session) as work:
        if bootstrap:
            work.prepare_bootstrap()
        else:
            work.prepare_administration(mutate=True)
        assert session.events[:2] == [
            "begin",
            {"execution_options": {"isolation_level": "READ COMMITTED"}},
        ]
        assert session.conn.calls[0] == (
            ROLE_LOCK_SQL,
            {"namespace": 71401, "operation": 7},
        )
        assert ROLE_LOCK_KEY == (71401, 7)
        assert "pg_catalog.pg_advisory_xact_lock" in str(ROLE_LOCK_SQL)
        work.commit()
    assert session.events[-2:] == ["commit", "close"]
    assert "rollback" not in session.events


def test_read_no_lock_and_failed_lock_or_isolation_rolls_back():
    session = Session()
    with SQLAlchemyUnitOfWork(lambda: session) as work:
        work.prepare_administration(mutate=False)
        assert session.conn.calls == []
    for setting in ("isolation", "failure"):
        session = Session()
        if setting == "isolation":
            session.conn.isolation = "REPEATABLE READ"
        else:
            session.conn.fail = True
        with pytest.raises(PersistenceError) as error:
            with SQLAlchemyUnitOfWork(lambda current=session: current) as work:
                work.prepare_administration(mutate=True)
        assert "synthetic-secret" not in str(error.value)
        assert session.events[-2:] == ["rollback", "close"]


@pytest.mark.parametrize(
    "field",
    [
        "users_write",
        "users_column_write",
        "roles_write",
        "roles_column_write",
        "roles_insert",
        "users_read",
        "roles_read",
        "login_user",
        "effective_user",
        "foreign_data_read",
    ],
)
@pytest.mark.parametrize("value", [None, "missing", "unexpected", 0])
def test_bootstrap_access_rejects_missing_null_or_wrong_types(field, value):
    connection = Connection()
    if value == "missing":
        del connection.access[field]
    else:
        connection.access[field] = value
    with pytest.raises(PersistenceError):
        verify_bootstrap_account(connection)


@pytest.mark.parametrize(
    "field",
    [
        "users_write",
        "roles_write",
        "users_column_write",
        "roles_column_write",
        "foreign_data_read",
    ],
)
def test_application_or_overprivileged_bootstrap_credential_rejected(field):
    connection = Connection()
    connection.access[field] = True
    with pytest.raises(PersistenceError):
        verify_bootstrap_account(connection)


@pytest.mark.parametrize(
    "field",
    [
        "identity_create",
        "superuser",
        "memberships",
        "db_temp",
        "foreign_relation_owner",
        "foreign_table_write",
    ],
)
def test_migrator_or_foreign_privileges_cannot_bootstrap(field):
    connection = Connection()
    connection.flags[field] = True
    with pytest.raises(PersistenceError):
        verify_bootstrap_account(connection)


def test_bootstrap_minimal_account_accepted_and_queries_only_catalog_acl():
    connection = Connection()
    verify_bootstrap_account(connection)
    assert [q for q, _ in connection.calls] == [_PRIVILEGES_SQL, BOOTSTRAP_ACCESS_SQL]
    assert all("GRANT " not in str(q) for q, _ in connection.calls)


def test_specific_role_sql_and_count_never_changes_users_or_replaces_roles():
    statements = []

    class SQLSession:
        def execute(self, statement):
            statements.append(statement.compile(dialect=postgresql.dialect()))
            return SimpleNamespace(rowcount=1, scalar_one=lambda: 2)

    repo = SQLAlchemyUserRepository(SQLSession())
    target = uuid4()
    repo.assign_role(target, Role.ADMIN)
    repo.revoke_role(target, Role.EVENT_OWNER)
    assert repo.count_admins() == 2
    assert str(statements[0]).startswith("INSERT INTO identity.user_roles")
    assert str(statements[1]).startswith("DELETE FROM identity.user_roles WHERE")
    assert target in statements[0].params.values()
    assert target in statements[1].params.values()
    assert "EVENT_OWNER" in statements[1].params.values()
    assert all("identity.users" not in str(s) for s in statements)
    repo.deactivate()
    with pytest.raises(PersistenceError):
        repo.assign_role(target, Role.ADMIN)


@pytest.mark.parametrize("count", [None, True, "1", -1])
def test_invalid_admin_count_is_not_accepted(count):
    repo = SQLAlchemyUserRepository(
        SimpleNamespace(execute=lambda s: SimpleNamespace(scalar_one=lambda: count))
    )
    with pytest.raises(PersistenceError):
        repo.count_admins()


def test_role_sql_failure_is_sanitized():
    def fail(statement):
        raise SQLAlchemyError("synthetic-private-hash")

    repo = SQLAlchemyUserRepository(SimpleNamespace(execute=fail))
    for method, args in (
        (repo.assign_role, (uuid4(), Role.ADMIN)),
        (repo.revoke_role, (uuid4(), Role.ADMIN)),
        (repo.count_admins, ()),
    ):
        with pytest.raises(PersistenceError) as error:
            method(*args)
        assert "synthetic-private-hash" not in str(error.value)


def test_audit_json_sanitization_independence_and_stdout_errors(capsys, monkeypatch):
    event = AuditEvent(
        AuditContext(uuid4(), "OPERATOR", "b7-audit"),
        "ADMIN_BOOTSTRAP",
        uuid4(),
        Role.ADMIN,
        "APPLIED",
    )
    assert JsonAudit().emit(event)
    output = json.loads(capsys.readouterr().out)
    assert output["timestamp"].endswith("+00:00")
    assert output["actorType"] == "OPERATOR"
    from dataclasses import replace

    assert not JsonAudit().emit(replace(event, result="synthetic-secret"))
    assert not JsonAudit().emit(
        replace(event, context=replace(event.context, correlation_id="bad\nsecret"))
    )
    assert capsys.readouterr().out == ""

    class Broken:
        def write(self, value):
            raise OSError("synthetic-secret")

    monkeypatch.setattr("sys.stdout", Broken())
    assert JsonAudit().emit(event) is False


def test_application_delete_privilege_policy_is_narrow():
    from integration.compose_runtime import validate_application_privileges

    statements = []

    def execute(statement):
        statements.append(" ".join(str(statement).split()))
        return SimpleNamespace(scalar_one=lambda: False)

    validate_application_privileges(SimpleNamespace(execute=execute))
    sql = statements[0]
    assert "has_table_privilege('identity.users', 'UPDATE,DELETE,TRUNCATE')" in sql
    assert "has_table_privilege('identity.user_roles', 'UPDATE,TRUNCATE')" in sql
    assert "NOT has_table_privilege('identity.user_roles', 'DELETE')" in sql
