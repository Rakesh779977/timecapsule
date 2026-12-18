from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import api_router
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.schemas.dto import HealthResponse

# Ensure repository root is importable when launching uvicorn directly from backend/
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from worker.replay_worker import generate_worker_id, run_worker_loop  # noqa: E402

logger = logging.getLogger("timecapsule.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.validate_production_secrets()

    stop_event: asyncio.Event | None = None
    worker_task: asyncio.Task[None] | None = None

    existing_task = getattr(app.state, "embedded_worker_task", None)
    if settings.embedded_worker:
        if existing_task is not None and not existing_task.done():
            logger.warning("Embedded replay worker task already running; skipping duplicate start.")
        else:
            stop_event = asyncio.Event()
            worker_id = generate_worker_id("embedded")
            worker_task = asyncio.create_task(
                run_worker_loop(stop_event, worker_id=worker_id),
                name=f"timecapsule-embedded-worker-{worker_id}",
            )
            app.state.embedded_worker_stop = stop_event
            app.state.embedded_worker_task = worker_task
            app.state.embedded_worker_id = worker_id
            logger.info("Embedded replay worker '%s' launched inside FastAPI lifespan.", worker_id)
    else:
        app.state.embedded_worker_stop = None
        app.state.embedded_worker_task = None
        app.state.embedded_worker_id = None
        logger.info("Embedded replay worker disabled (TIMECAPSULE_EMBEDDED_WORKER=false).")

    try:
        yield
    finally:
        if stop_event is not None and worker_task is not None:
            logger.info("Stopping embedded replay worker gracefully...")
            stop_event.set()
            try:
                await asyncio.wait_for(
                    worker_task,
                    timeout=settings.embedded_worker_shutdown_timeout_seconds,
                )
            except TimeoutError:
                logger.warning(
                    "Embedded replay worker exceeded %.1fs shutdown timeout; cancelling task.",
                    settings.embedded_worker_shutdown_timeout_seconds,
                )
                worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await worker_task
            except Exception as exc:
                logger.exception("Embedded replay worker terminated with error: %s", exc)
            finally:
                app.state.embedded_worker_task = None
                app.state.embedded_worker_stop = None
                logger.info("Embedded replay worker shutdown complete.")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="TimeCapsule API",
        description="Production debugging and execution replay platform API.",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-API-Key", "Authorization"],
    )

    app.include_router(api_router)

    @app.get("/api/v1/health", response_model=HealthResponse, tags=["health"])
    def health(
        db: Session = Depends(get_db),
        cfg: Settings = Depends(get_settings),
    ) -> HealthResponse:
        try:
            db.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            logger.error("Database health check failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database connection unavailable.",
            ) from exc
        return HealthResponse(status="ok", database="connected", env=cfg.env)

    return app


app = create_app()
