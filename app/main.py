import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.internal import router as internal_router
from app.api.public import router as public_router
from app.api.telegram import router as telegram_router
from app.config import settings
from app.db import SessionLocal
from app.services.logging import setup_logging
from app.services.metrics import render_metrics
from app.services.telegram_poller import run_poller

setup_logging()
logger = logging.getLogger(__name__)


def _reset_orphaned_jobs() -> None:
    """On startup, mark any orders stuck in processing/queued as failed.

    When the backend restarts, all in-memory generation jobs are lost.
    Orders that were left in preview_queued/processing or full_processing
    will never complete — reset them so the frontend shows an error instead
    of polling forever.
    """
    try:
        db = SessionLocal()
        result = db.execute(
            __import__("sqlalchemy").text(
                """
                UPDATE video_orders
                SET
                    preview_status = CASE
                        WHEN preview_status IN ('queued', 'processing') THEN 'failed'
                        ELSE preview_status
                    END,
                    full_status = CASE
                        WHEN full_status IN ('queued', 'processing') THEN 'failed'
                        ELSE full_status
                    END,
                    status = CASE
                        WHEN status IN ('preview_queued', 'preview_processing') THEN 'preview_failed'
                        WHEN status IN ('full_queued', 'full_processing') THEN 'full_failed'
                        ELSE status
                    END
                WHERE preview_status IN ('queued', 'processing')
                   OR full_status IN ('queued', 'processing')
                """
            )
        )
        db.commit()
        if result.rowcount:
            logger.warning("startup_orphaned_jobs_reset", extra={"rows": result.rowcount})
        db.close()
    except Exception:
        logger.exception("startup_orphaned_jobs_reset_failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _reset_orphaned_jobs()
    poller_task: asyncio.Task | None = None
    if not settings.telegram_stub_mode and settings.telegram_bot_token not in ("replace_me", ""):
        poller_task = asyncio.create_task(run_poller(), name="telegram_poller")
        logger.info("telegram_poller_task_created")
    yield
    if poller_task and not poller_task.done():
        poller_task.cancel()
        try:
            await poller_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Privet Avatar Backend", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(internal_router)
app.include_router(public_router)
app.include_router(telegram_router)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(content=render_metrics(), media_type="text/plain")
