"""Offline SQL or a coordinator-owned, verified online transaction."""

from alembic import context

from app.infrastructure.db import models  # noqa: F401
from app.infrastructure.db.base import Base
from app.infrastructure.db.migration_scope import (
    SCHEMA,
    include_name,
    include_object,
    process_revision_directives,
    validate_metadata,
)

config = context.config
target_metadata = Base.metadata


def run_migrations_offline():
    validate_metadata(target_metadata)
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table="alembic_version",
        version_table_schema=SCHEMA,
        include_schemas=True,
        include_name=include_name,
        include_object=include_object,
        process_revision_directives=process_revision_directives,
        compare_type=True,
        compare_server_default=False,
        transactional_ddl=True,
        transaction_per_migration=False,
    )
    with context.begin_transaction():
        # Alembic creates its version table before calling the first upgrade.
        # A downgrade range starts at a revision, so must not bootstrap a schema.
        if context.get_starting_revision_argument() in (None, "base"):
            context.execute("CREATE SCHEMA IF NOT EXISTS identity")
        context.run_migrations()


def run_migrations_online():
    from app.infrastructure.db.migration_online import (
        MigrationOperation,
        authorize_environment,
    )

    connection, operation = authorize_environment(config)
    validate_metadata(target_metadata)
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table="alembic_version",
        version_table_schema=SCHEMA,
        include_schemas=True,
        include_name=include_name,
        include_object=include_object,
        process_revision_directives=process_revision_directives,
        compare_type=True,
        compare_server_default=False,
        transactional_ddl=True,
        transaction_per_migration=False,
        # Inspection commands must not create a version table on an empty schema.
        dont_mutate=operation in (MigrationOperation.CURRENT, MigrationOperation.CHECK),
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
