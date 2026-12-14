"""Test-only entry point executed in the Sales import environment."""

import os
import socket
from uuid import UUID

import uvicorn
from alembic import command
from alembic.config import Config
from app.api.deps import get_event_catalog_client, get_jwt_verifier
from app.infrastructure.auth.jwt import JWTVerifier
from app.infrastructure.db.session import get_engine
from app.main import app
from tests.test_auth_jwt import StaticJWKSClient, _settings
from tests.test_purchases_api import (
    FakeEventCatalogClient,
    event_snapshot,
    general_zone,
    numbered_zone,
    write_inventory,
)

if __name__ == "__main__":
    command.upgrade(Config("alembic.ini"), "head")
    event = UUID(os.environ["C3_EVENT"])
    write_inventory(
        {"engine": get_engine()}, event, [general_zone(100), numbered_zone("A1", "A2")]
    )
    catalog = FakeEventCatalogClient()
    catalog.event = event_snapshot(event)
    verifier = JWTVerifier(
        _settings(), jwks_client=StaticJWKSClient(os.environ["C3_PUBLIC_PEM"].encode())
    )
    app.dependency_overrides[get_event_catalog_client] = lambda: catalog
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    server.run(sockets=[socket.socket(fileno=int(os.environ["C3_FD"]))])
