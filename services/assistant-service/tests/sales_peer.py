"""Loopback-only real Sales test peer; never imported by production Assistant."""

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from app.api.deps import AuthenticatedUser, get_current_user, get_event_catalog_client
from app.application.ports.event_catalog import EventSnapshot
from app.domain.inventory import ZoneDraft, ZoneKind
from app.infrastructure.db.repositories.inventory_repository import (
    SqlAlchemyInventoryRepository,
)
from app.main import app
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def main():
    config = Config("alembic.ini")
    config.set_main_option(
        "sqlalchemy.url", os.environ["SALES_SERVICE_DATABASE_URL"].replace("%", "%%")
    )
    command.upgrade(config, "head")
    event_id = UUID("10000000-0000-4000-8000-000000000001")
    engine = create_engine(os.environ["SALES_SERVICE_DATABASE_URL"])
    with Session(engine) as session:
        SqlAlchemyInventoryRepository(session).replace_inventory(
            event_id,
            [ZoneDraft(code="PISTA", name="Pista", kind=ZoneKind.GENERAL, capacity=4)],
        )
        session.commit()
    engine.dispose()
    now = datetime.now(UTC)

    class Catalog:
        def get_event(self, identifier, *, correlation_id):
            assert identifier == event_id
            return EventSnapshot(
                id=event_id,
                owner_id=uuid4(),
                status="PUBLISHED",
                version=1,
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=2, hours=2),
            )

    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id=UUID("50000000-0000-4000-8000-000000000001"), roles={"CUSTOMER"}
    )
    app.dependency_overrides[get_event_catalog_client] = Catalog
    uvicorn.run(
        app, fd=int(os.environ["TEST_LISTENER_FD"]), log_level="error", access_log=False
    )


if __name__ == "__main__":
    main()
