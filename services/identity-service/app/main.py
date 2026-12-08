from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.administration import router as administration_router
from app.api.routes.authentication import router as authentication_router
from app.api.routes.health import router
from app.api.routes.registration import router as registration_router
from app.application.administration import RoleAdministration
from app.application.register import RegisterCustomer
from app.core.config import Settings
from app.core.errors import register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging
from app.infrastructure.audit import JsonAudit
from app.infrastructure.auth_runtime import AuthRuntime
from app.infrastructure.db.database import Database
from app.infrastructure.passwords import PBKDF2PasswordHasher


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    configure_logging(settings.log_level)
    database = Database(settings.database_url)

    @asynccontextmanager
    async def lifespan(application):
        try:
            yield
        finally:
            database.close()

    application = FastAPI(
        title="Ticketera — Identity Service",
        version="0.1.0",
        description="Identity Service: registro CUSTOMER, JWT RS256, perfil y JWKS.",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.database = database
    application.state.auth_runtime = AuthRuntime(settings, database.unit_of_work)
    application.state.registration_service = RegisterCustomer(
        database.unit_of_work, PBKDF2PasswordHasher()
    )
    application.state.administration_service = RoleAdministration(
        database.unit_of_work, JsonAudit()
    )
    register_exception_handlers(application)
    application.add_middleware(RequestLoggingMiddleware, settings=settings)
    application.include_router(router)
    application.include_router(registration_router)
    application.include_router(authentication_router)
    application.include_router(administration_router)
    return application


app = create_app()
