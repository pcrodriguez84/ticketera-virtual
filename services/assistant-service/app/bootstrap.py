import asyncio
from contextlib import asynccontextmanager, contextmanager
from threading import Event
from uuid import uuid4

import httpx
import psycopg
from fastapi import FastAPI

from app.adapters.embeddings import SentenceEncoder
from app.adapters.event_catalog import HttpCatalog
from app.adapters.history import SalesHistory
from app.adapters.jwt import JWTVerifier
from app.adapters.vector_index import PgVectorIndex
from app.api.health import router
from app.api.recommendations import configure_http
from app.application.catalog_sync import reconcile, run_worker
from app.application.recommendations.ranking import recommend
from app.infrastructure.config import Settings


def create_app() -> FastAPI:
    settings = Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.database_url is None:
            yield
            return
        stop = Event()

        def sweep():
            with (
                app.state.open_index() as index,
                httpx.Client(
                    base_url=str(settings.event_base_url),
                    timeout=settings.http_timeout_seconds,
                    trust_env=False,
                ) as client,
            ):
                return reconcile(
                    HttpCatalog(client, str(uuid4())),
                    index,
                    app.state.encoder,
                    settings.sync_page_size,
                    stop,
                )

        worker = asyncio.create_task(
            asyncio.to_thread(
                run_worker,
                sweep,
                stop,
                settings.sync_interval_seconds,
                settings.sync_backoff_min_seconds,
                settings.sync_backoff_max_seconds,
            )
        )
        try:
            yield
        finally:
            stop.set()
            await worker

    app = FastAPI(
        title="Ticketera — Assistant Service", version="0.1.0", lifespan=lifespan
    )
    app.state.settings = settings
    app.state.verifier = JWTVerifier(settings)
    app.state.http_client = lambda base: httpx.Client(
        base_url=base, trust_env=False, timeout=settings.http_timeout_seconds
    )
    configure_http(app)
    if settings.database_url is not None:
        app.state.encoder = SentenceEncoder(settings.model_cache_dir)

        @contextmanager
        def open_index():
            with psycopg.connect(
                settings.database_url.get_secret_value(), connect_timeout=5
            ) as conn:
                yield PgVectorIndex(conn)

        app.state.open_index = open_index

        def recommend_for_customer(query, preferences, limit, subject, token, cid):
            with (
                app.state.http_client(str(settings.sales_base_url)) as sales,
                app.state.http_client(str(settings.event_base_url)) as events,
            ):
                return recommend(
                    query,
                    preferences,
                    limit,
                    subject,
                    token,
                    cid,
                    history=SalesHistory(sales),
                    catalog=HttpCatalog(
                        events, cid, budget=settings.http_timeout_seconds
                    ),
                    open_index=open_index,
                    encoder=app.state.encoder,
                    interval=settings.sync_interval_seconds,
                )

        app.state.recommend = recommend_for_customer
    app.include_router(router)
    return app
