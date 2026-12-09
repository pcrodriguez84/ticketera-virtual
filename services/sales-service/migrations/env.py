import sys
from pathlib import Path

from alembic import context
from alembic.config import Config

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.db import models  # noqa: F401, E402
from app.infrastructure.db.base import Base  # noqa: E402

config = Config(str(BASE_DIR / "alembic.ini"))
config.set_main_option("script_location", str(BASE_DIR / "migrations"))
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
config.attributes["db_schema"] = get_settings().db_schema
context.config.attributes["db_schema"] = get_settings().db_schema

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    schema = get_settings().db_schema
    if type_ == "table":
        return obj.schema == schema
    if hasattr(obj, "table"):
        return obj.table.schema == schema
    return True


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=True,
        version_table_schema=get_settings().db_schema,
        include_object=include_object,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    from sqlalchemy import engine_from_config, inspect, pool
    from sqlalchemy.schema import CreateSchema

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    schema = get_settings().db_schema
    with connectable.connect() as connection:
        if not inspect(connection).has_schema(schema):
            connection.execute(CreateSchema(schema, if_not_exists=True))
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
            version_table_schema=schema,
            include_object=include_object,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
