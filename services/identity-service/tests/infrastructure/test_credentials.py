from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from test_user_repository import SessionDouble, user

from app.application.errors import PersistenceError
from app.infrastructure.db.repository import SQLAlchemyUserRepository


def test_private_credentials_query_mapping_and_lifecycle():
    subject = user()
    session = SessionDouble()
    session.entity = SimpleNamespace(
        id=subject.id,
        email=subject.email,
        display_name=subject.display_name,
        created_at=subject.created_at,
        password_hash="private-hash",
        roles=[SimpleNamespace(role="CUSTOMER")],
    )
    repository = SQLAlchemyUserRepository(session)
    credentials = repository.get_credentials("TEST@EXAMPLE.COM")
    assert credentials.user == subject
    assert credentials.password_hash == "private-hash"
    assert "private-hash" not in repr(credentials)
    assert not hasattr(credentials.user, "password_hash")
    statement = session.statement.compile(dialect=postgresql.dialect())
    assert "identity.users" in str(statement)
    assert "test@example.com" in statement.params.values()
    session.entity = None
    assert repository.get_credentials("test@example.com") is None
    repository.deactivate()
    with pytest.raises(PersistenceError):
        repository.get_credentials("test@example.com")


def test_credential_query_failure_is_sanitized():
    class Failing:
        def execute(self, statement):
            raise SQLAlchemyError("private-hash")

    with pytest.raises(PersistenceError) as error:
        SQLAlchemyUserRepository(Failing()).get_credentials("test@example.com")
    assert "private-hash" not in str(error.value)
