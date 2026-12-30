"""FastAPI application entrypoint for UC02 P02 Product Flow Explorer."""

from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.auth_routes import auth_router
from app.api.routes import router
from app.api.state2_routes import state2_router
from app.api.v1_routes import v1_router
from app.config import get_settings
from app.db.state2_db import build_state2_database
from app.services.data_loader import get_data_loader
from app.services.graph_builder import get_graph_builder


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    build_state2_database(force_rebuild=False)
    loader = get_data_loader()
    builder = get_graph_builder()
    bundle = loader.load_mode(settings.default_dataset)
    builder.build(bundle)

    async def _periodic_trigger_loop():
        from app.domains.workflows.trigger_engine import run_proactive_trigger_sweep
        while True:
            try:
                await asyncio.to_thread(run_proactive_trigger_sweep, period="2025-12", event_source="BACKGROUND_SCHEDULER")
            except Exception:
                pass
            await asyncio.sleep(900)

    async def watch_mfr():
        import logging
        from app.api.desk import check_mfr
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(check_mfr)
            except Exception:
                logging.getLogger(__name__).exception("Inventory refresh failed")
    async def _warm_read_caches():
        try:
            from contextlib import closing
            from app.api.desk import source_version
            from app.db.state2_db import get_db_connection
            def _warm():
                with closing(get_db_connection()) as db:
                    source_version(db, "2025-12")
            await asyncio.to_thread(_warm)
        except Exception:
            pass

    mfr_task = asyncio.create_task(watch_mfr())
    sweep_task = asyncio.create_task(_periodic_trigger_loop())
    warm_task = asyncio.create_task(_warm_read_caches())
    try:
        yield
    finally:
        mfr_task.cancel()
        sweep_task.cancel()
        warm_task.cancel()


app = FastAPI(
    title="Transfer Pricing Intelligence – Product Flow Explorer API",
    description="UC02 P02 End-to-End Product-Flow Visibility & Transfer-Price Dependency Analysis API",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.api.flow import router as desk_router
app.include_router(desk_router)
app.include_router(router)
app.include_router(state2_router)
app.include_router(v1_router)
app.include_router(auth_router)

frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (frontend_dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
