from fastapi import FastAPI

from app.api.routes.events import router as events_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers

settings = get_settings()

app = FastAPI(
    title="Ticketera — Event Service",
    version="0.1.0-propuesta",
    description=(
        "PROPUESTA para revisión grupal. Propiedad de datos: events. "
        "Contrato fuente: docs/api/events-openapi.yaml."
    ),
)
app.state.settings = settings
register_exception_handlers(app)
app.include_router(events_router)
