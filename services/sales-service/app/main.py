from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.api.routes.internal import router as internal_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.purchases import router as purchases_router
from app.api.routes.reservations import router as reservations_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, correlation_logging_middleware
from app.infrastructure.auth.jwt import JWTVerifier
from app.infrastructure.auth.service_token_provider import IdentityTokenProvider


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings)

    @asynccontextmanager
    async def lifespan(application):
        with httpx.Client(trust_env=False, follow_redirects=False) as client:
            application.state.service_tokens = IdentityTokenProvider(
                resolved_settings, client, JWTVerifier(resolved_settings)
            )
            yield

    application = FastAPI(
        title="Ticketera — Sales Service",
        lifespan=lifespan,
        version="0.1.0-propuesta",
        description=(
            "PROPUESTA para revisión grupal. Propiedad de datos: sales. "
            "Contrato fuente: docs/api/sales-openapi.yaml."
        ),
    )
    application.state.settings = resolved_settings
    application.dependency_overrides[get_settings] = lambda: resolved_settings
    application.middleware("http")(correlation_logging_middleware)
    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(inventory_router)
    application.include_router(reservations_router)
    application.include_router(purchases_router)
    application.include_router(internal_router)
    return application


app = create_app()
