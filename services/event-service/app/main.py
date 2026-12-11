from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api.routes.events import router as events_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, correlation_logging_middleware
from app.infrastructure.auth.jwt import JWTVerifier
from app.infrastructure.auth.service_token_provider import IdentityTokenProvider
from app.infrastructure.cache.redis_catalog import open_catalog_cache

settings = get_settings()
configure_logging(settings)


@asynccontextmanager
async def lifespan(application):
    config = application.state.settings
    with httpx.Client(trust_env=False) as client, open_catalog_cache(config) as cache:
        yield {
            "service_tokens": IdentityTokenProvider(
                config, client, JWTVerifier(config)
            ),
            "catalog_cache": cache,
        }


app = FastAPI(
    lifespan=lifespan,
    title="Ticketera — Event Service",
    version="0.1.0-propuesta",
    description=(
        "PROPUESTA para revisión grupal. Propiedad de datos: events. "
        "Contrato fuente: docs/api/events-openapi.yaml."
    ),
)
app.state.settings = settings
app.middleware("http")(correlation_logging_middleware)
register_exception_handlers(app)
app.include_router(events_router)
