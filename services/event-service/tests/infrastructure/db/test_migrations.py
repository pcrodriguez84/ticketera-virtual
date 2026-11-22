from sqlalchemy import text


def test_migrations_create_only_events_objects(db_session, migrated_database) -> None:
    schema = migrated_database["schema"]
    tables = (
        db_session.execute(
            text(
                """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = :schema
            ORDER BY table_name
            """
            ),
            {"schema": schema},
        )
        .scalars()
        .all()
    )

    assert set(tables) == {"alembic_version", "events", "outbox_messages"}


def test_events_table_has_expected_columns(db_session, migrated_database) -> None:
    schema = migrated_database["schema"]
    columns = (
        db_session.execute(
            text(
                """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = :schema AND table_name = 'events'
            """
            ),
            {"schema": schema},
        )
        .scalars()
        .all()
    )

    assert set(columns) == {
        "id",
        "owner_id",
        "title",
        "description",
        "starts_at",
        "ends_at",
        "venue",
        "status",
        "version",
        "created_at",
        "updated_at",
        "published_at",
    }
