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
from app.services.generation import generation_service
from app.services.logging import setup_logging
from app.services.metrics import render_metrics
from app.services.telegram import register_bot_menu
from app.services.telegram_poller import run_poller

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        resumed = generation_service.resume_incomplete_jobs()
        if resumed:
            logger.info("startup_generation_jobs_resumed", extra={"count": resumed})
    except Exception:
        logger.exception("startup_generation_jobs_resume_failed")
    poller_task: asyncio.Task | None = None
    if not settings.telegram_stub_mode and settings.telegram_bot_token not in ("replace_me", ""):
        await register_bot_menu()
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
