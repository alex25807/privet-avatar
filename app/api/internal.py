import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import VideoOrder
from app.schemas import (
    InternalJobStartResponse,
    InternalJobStatusResponse,
    InternalOrderStatusResponse,
    InternalOrderUpdateRequest,
    StartFullRequest,
    StartPreviewRequest,
)
from app.services.generation import generation_service
from app.services.ai import ai_service
from app.services.metrics import full_duration, preview_duration
from app.state_machine import ALLOWED_STATUSES, OrderStatus

router = APIRouter(prefix="/internal", tags=["internal"])
logger = logging.getLogger(__name__)


@router.post("/video/preview", response_model=InternalJobStartResponse)
def start_preview(payload: StartPreviewRequest, db: Session = Depends(get_db)):
    order = db.get(VideoOrder, payload.order_id)
    if not order:
        raise HTTPException(status_code=404, detail="order not found")

    start = time.perf_counter()
    text = payload.text or ai_service.generate_script(order, is_preview=True)
    job = generation_service.start_job(payload.order_id, text, kind="preview", avatar_id=order.avatar, voice_id=order.voice)
    preview_duration.observe(max(time.perf_counter() - start, 0.001))

    order.preview_job_id = job.job_id
    order.preview_status = "queued"
    order.status = OrderStatus.PREVIEW_QUEUED.value
    db.commit()
    return InternalJobStartResponse(job_id=job.job_id, status="queued")


@router.get("/video/preview/{job_id}", response_model=InternalJobStatusResponse)
def preview_status(job_id: str):
    job = generation_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return InternalJobStatusResponse(job_id=job.job_id, status=job.status, result_url=job.result_url, error=job.error)


@router.post("/video/full", response_model=InternalJobStartResponse)
def start_full(payload: StartFullRequest, db: Session = Depends(get_db)):
    order = db.get(VideoOrder, payload.order_id)
    if not order:
        raise HTTPException(status_code=404, detail="order not found")

    start = time.perf_counter()
    text = payload.text or ai_service.generate_script(order, is_preview=False)
    job = generation_service.start_job(payload.order_id, text, kind="full", avatar_id=order.avatar, voice_id=order.voice)
    full_duration.observe(max(time.perf_counter() - start, 0.001))

    order.full_job_id = job.job_id
    order.full_status = "queued"
    order.status = OrderStatus.FULL_QUEUED.value
    db.commit()
    return InternalJobStartResponse(job_id=job.job_id, status="queued")


@router.get("/video/full/{job_id}", response_model=InternalJobStatusResponse)
def full_status(job_id: str):
    job = generation_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return InternalJobStatusResponse(job_id=job.job_id, status=job.status, result_url=job.result_url, error=job.error)


@router.get("/orders/{order_id}", response_model=InternalOrderStatusResponse)
def order_status(order_id: int, db: Session = Depends(get_db)):
    order = db.get(VideoOrder, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="order not found")
    return InternalOrderStatusResponse(
        order_id=order.id,
        status=order.status,
        preview_status=order.preview_status,
        full_status=order.full_status,
        preview_url=order.preview_url,
        full_url=order.full_url,
    )


@router.post("/orders/{order_id}/status", response_model=InternalOrderStatusResponse)
def update_order_status(order_id: int, payload: InternalOrderUpdateRequest, db: Session = Depends(get_db)):
    if payload.status not in ALLOWED_STATUSES:
        raise HTTPException(status_code=400, detail="status must be queued/processing/done/failed")
    order = db.get(VideoOrder, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="order not found")

    if payload.kind == "preview":
        order.preview_status = payload.status
        if payload.status == "done":
            order.preview_url = payload.result_url
            order.status = OrderStatus.PREVIEW_DONE.value
        elif payload.status == "failed":
            order.status = OrderStatus.PREVIEW_FAILED.value
        elif payload.status == "processing":
            order.status = OrderStatus.PREVIEW_PROCESSING.value
    else:
        order.full_status = payload.status
        if payload.status == "done":
            order.full_url = payload.result_url
            order.status = OrderStatus.FULL_DONE.value
        elif payload.status == "failed":
            order.status = OrderStatus.FULL_FAILED.value
        elif payload.status == "processing":
            order.status = OrderStatus.FULL_PROCESSING.value

    db.commit()
    db.refresh(order)
    logger.info("order_status_updated", extra={"order_id": order.id, "correlation_id": order.correlation_id})
    return InternalOrderStatusResponse(
        order_id=order.id,
        status=order.status,
        preview_status=order.preview_status,
        full_status=order.full_status,
        preview_url=order.preview_url,
        full_url=order.full_url,
    )
