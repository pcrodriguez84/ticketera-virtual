from fastapi import FastAPI

from app.api.routes.health import router
from app.core.config import Settings
from app.core.errors import register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    configure_logging(settings.log_level)
    application = FastAPI(
        title="Ticketera — Identity Service",
        version="0.1.0",
        description="Etapa A: infraestructura y liveness; sin API de negocio.",
    )
    application.state.settings = settings
    register_exception_handlers(application)
    application.add_middleware(RequestLoggingMiddleware, settings=settings)
    application.include_router(router)
    return application


app = create_app()
