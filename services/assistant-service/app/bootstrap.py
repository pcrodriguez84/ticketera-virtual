import asyncio
from contextlib import asynccontextmanager, contextmanager
from threading import Event
from uuid import uuid4

import httpx
import psycopg
from fastapi import FastAPI

from app.actions import router as actions_router
from app.actions.confirmation import Confirmation
from app.actions.preparation import Preparation
from app.actions.sales import SalesWriter
from app.actions.store import ActionStore
from app.adapters.embeddings import SentenceEncoder
from app.adapters.event_catalog import HttpCatalog
from app.adapters.gemini import Gemini
from app.adapters.history import SalesHistory
from app.adapters.jwt import JWTVerifier
from app.adapters.vector_index import PgVectorIndex
from app.api.chat import router as chat_router
from app.api.health import router
from app.api.recommendations import configure_http
from app.application.catalog_sync import reconcile, run_worker
from app.application.recommendations.ranking import recommend
from app.infrastructure.config import Settings
from app.tools.reads import CatalogReads, SalesReads
from app.tools.registration import (
    Dependencies,
    Registry,
    recommendation_handler,
    register_tools,
)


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

        with (
            app.state.http_client(str(settings.event_base_url)) as events,
            app.state.http_client(str(settings.sales_base_url)) as sales,
        ):
            catalog, history = CatalogReads(events, HttpCatalog), SalesReads(sales)
            app.state.action_store = ActionStore(connect)
            preparation = Preparation(app.state.action_store, catalog, history)
            registry = Registry()
            register_tools(
                registry,
                preparation.bind(
                    Dependencies(
                        catalog, history, recommendation_handler(app.state.recommend)
                    )
                ),
            )
            app.state.registry = registry
            app.state.confirmation = Confirmation(preparation, SalesWriter(sales))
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
    app.state.llm = Gemini(settings)
    app.state.verifier = JWTVerifier(settings)
    app.state.http_client = lambda base: httpx.Client(
        base_url=base, trust_env=False, timeout=settings.http_timeout_seconds
    )
    configure_http(app)
    app.include_router(chat_router)
    if settings.database_url is not None:
        app.include_router(actions_router)
        app.state.encoder = SentenceEncoder(settings.model_cache_dir)

        def connect():
            return psycopg.connect(
                settings.database_url.get_secret_value(), connect_timeout=5
            )

        @contextmanager
        def open_index():
            with connect() as conn:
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
                    history=SalesHistory(SalesReads(sales)),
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
