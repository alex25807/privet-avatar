import logging
import time
from uuid import uuid4

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
import httpx

from app.config import settings
from app.db import get_db
from app.models import GenerationJob, User, VideoOrder
from app.services.demo_catalog import (
    CUSTOM_PHOTO_AVATAR_ID,
    DEMO_VOICES,
    demo_source_url,
    is_custom_photo_avatar,
)
from app.services.ai import ai_service
from app.services.generation import generation_service
from app.services.messages import FULL_FAILED_USER_MESSAGE, PREVIEW_FAILED_USER_MESSAGE
from app.services.photo_upload import PhotoUploadError, save_order_photo
from app.services.tts import resolve_tts_config
from app.services.video_assets import video_assets_service
from app.services.video_storage import storage_dir
from app.state_machine import OrderStatus

logger = logging.getLogger(__name__)

# Lookup: HeyGen voice_id → gender from demo catalog
_VOICE_GENDER_MAP: dict[str, str] = {v.id: v.gender for v in DEMO_VOICES}

_PAID_FULL_RETRY_STATUSES = {OrderStatus.PAID.value, OrderStatus.FULL_FAILED.value}

router = APIRouter(prefix="/api", tags=["public-api"])


class CreateOrderResponse(BaseModel):
    order_id: int


class UpdateOrderRequest(BaseModel):
    recipient: str | None = None
    occasion: str | None = None
    style: str | None = None
    avatar: str | None = None
    voice: str | None = None
    description: str | None = None


_DEMO_URL_MARKERS = ("mixkit.co", "assets.mixkit", "demo-media", "demo_proxy", "samplelib.com")


def _is_demo_url(url: str | None) -> bool:
    if not url:
        return True
    return any(m in url for m in _DEMO_URL_MARKERS)


class OrderStatusResponse(BaseModel):
    order_id: int
    status: str
    preview_status: str | None = None
    full_status: str | None = None
    preview_url: str | None = None
    preview_text: str | None = None
    full_url: str | None = None
    full_text: str | None = None       # AI-generated text for the full video
    is_demo_result: bool = False       # True when full_url is a demo/mock catalog clip
    error: str | None = None
    photo_url: str | None = None


class PhotoUploadResponse(BaseModel):
    ok: bool = True
    photo_url: str


class PaymentStartResponse(BaseModel):
    payment_url: str


class PaymentStatusResponse(BaseModel):
    order_id: int
    status: str
    paid: bool


class AvatarOption(BaseModel):
    id: str
    name: str
    default_voice_id: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    category: str | None = None
    emoji: str | None = None
    gradient: str | None = None
    featured: bool = False
    is_custom_photo: bool = False


class VoiceOption(BaseModel):
    id: str
    name: str
    language: str | None = None
    gender: str | None = None


class VideoAssetsResponse(BaseModel):
    avatars: list[AvatarOption]
    voices: list[VoiceOption]


def _get_order_or_404(db: Session, order_id: int) -> VideoOrder:
    order = db.get(VideoOrder, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="order not found")
    return order


def _photo_public_url(order: VideoOrder) -> str | None:
    if not order.photo_path:
        return None
    return f"{settings.app_base_url.rstrip('/')}/api/orders/{order.id}/photo"


def _require_custom_photo(order: VideoOrder) -> None:
    if is_custom_photo_avatar(order.avatar) and not order.photo_path:
        raise HTTPException(status_code=400, detail="photo_required")


def _avatar_option(item) -> AvatarOption:
    return AvatarOption(
        id=item.id,
        name=item.name,
        default_voice_id=item.default_voice_id,
        description=getattr(item, "description", None),
        tags=getattr(item, "tags", None),
        category=getattr(item, "category", None),
        emoji=getattr(item, "emoji", None),
        gradient=getattr(item, "gradient", None),
        featured=bool(getattr(item, "featured", False)),
        is_custom_photo=bool(getattr(item, "is_custom_photo", False)),
    )


def _sync_job_state(order: VideoOrder) -> None:
    if order.preview_job_id and order.preview_status in {"queued", "processing"}:
        job = generation_service.get_job(order.preview_job_id)
        if job:
            order.preview_status = job.status
            if job.status == "done":
                order.preview_url = job.result_url
                if not order.preview_text:
                    order.preview_text = "Превью готово."
                order.status = OrderStatus.PREVIEW_DONE.value
            elif job.status == "failed":
                order.status = OrderStatus.PREVIEW_FAILED.value
            else:
                order.status = OrderStatus.PREVIEW_PROCESSING.value

    if order.full_job_id and order.full_status in {"queued", "processing"}:
        job = generation_service.get_job(order.full_job_id)
        if job:
            order.full_status = job.status
            if job.status == "done":
                order.full_url = job.result_url
                order.status = OrderStatus.FULL_DONE.value
            elif job.status == "failed":
                order.status = OrderStatus.FULL_FAILED.value
            else:
                order.status = OrderStatus.FULL_PROCESSING.value


@router.post("/orders", response_model=CreateOrderResponse)
def create_order(db: Session = Depends(get_db)):
    synthetic_tg_id = -int(time.time_ns() % 2_000_000_000)
    user = User(telegram_user_id=synthetic_tg_id, username=None, first_name="web")
    db.add(user)
    db.commit()
    db.refresh(user)

    order = VideoOrder(
        user_id=user.id,
        correlation_id=str(uuid4()),
        status=OrderStatus.DRAFT.value,
        price_minor_units=settings.order_price_minor_units,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return CreateOrderResponse(order_id=order.id)


@router.patch("/orders/{order_id}")
def update_order(order_id: int, payload: UpdateOrderRequest, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    if payload.recipient is not None:
        order.recipient = payload.recipient
    if payload.occasion is not None:
        order.occasion = payload.occasion
    if payload.style is not None:
        order.style = payload.style
    if payload.avatar is not None:
        order.avatar = payload.avatar
    if payload.voice is not None:
        order.voice = payload.voice
    if payload.description is not None:
        order.description_raw = payload.description
    db.commit()
    return {"ok": True}


@router.post("/orders/{order_id}/photo", response_model=PhotoUploadResponse)
async def upload_order_photo(
    order_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    order = _get_order_or_404(db, order_id)
    data = await file.read()
    try:
        dest = save_order_photo(order.id, data, file.content_type)
    except PhotoUploadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    order.photo_path = str(dest)
    if not order.avatar:
        order.avatar = CUSTOM_PHOTO_AVATAR_ID
    db.commit()
    return PhotoUploadResponse(ok=True, photo_url=_photo_public_url(order) or "")


@router.get("/orders/{order_id}/photo")
def get_order_photo(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    if not order.photo_path:
        raise HTTPException(status_code=404, detail="photo not found")
    path = Path(order.photo_path).resolve()
    try:
        path.relative_to(storage_dir())
    except ValueError:
        raise HTTPException(status_code=404, detail="photo not found") from None
    if not path.is_file():
        raise HTTPException(status_code=404, detail="photo not found")
    return FileResponse(path, media_type="image/jpeg", filename=path.name)


@router.post("/orders/{order_id}/preview")
def start_preview(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    _require_custom_photo(order)
    if order.preview_attempts >= settings.max_preview_renders_per_order:
        raise HTTPException(status_code=409, detail="preview_limit_reached")

    text = ai_service.generate_script(order, is_preview=True)
    order.preview_attempts += 1
    if settings.preview_video_enabled:
        job = generation_service.start_job(order.id, text, kind="preview", avatar_id=order.avatar, voice_id=order.voice)
        order.preview_job_id = job.job_id
        order.preview_status = "queued"
        order.status = OrderStatus.PREVIEW_QUEUED.value
        order.preview_text = text
    else:
        order.preview_job_id = None
        order.preview_status = "done"
        order.preview_url = None
        order.preview_text = text
        order.status = OrderStatus.PREVIEW_DONE.value
    db.commit()
    return {"ok": True}


@router.get("/orders/{order_id}/status", response_model=OrderStatusResponse)
def get_order_status(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    _sync_job_state(order)
    db.commit()
    error = None
    if order.preview_status == "failed":
        error = PREVIEW_FAILED_USER_MESSAGE
    elif order.full_status == "failed":
        error = FULL_FAILED_USER_MESSAGE
    return OrderStatusResponse(
        order_id=order.id,
        status=order.status,
        preview_status=order.preview_status,
        full_status=order.full_status,
        preview_url=order.preview_url,
        preview_text=order.preview_text,
        full_url=order.full_url,
        full_text=order.description_final or order.preview_text,
        is_demo_result=_is_demo_url(order.full_url),
        error=error,
        photo_url=_photo_public_url(order),
    )


@router.post("/orders/{order_id}/payment", response_model=PaymentStartResponse)
def start_payment(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    order.status = OrderStatus.PAYMENT_WAIT.value
    order.telegram_invoice_payload = f"web-order:{order.id}"
    if settings.web_payment_auto_confirm:
        order.status = OrderStatus.PAID.value
    db.commit()
    return PaymentStartResponse(payment_url=f"{settings.app_base_url}/mock-payment/{order.id}")


@router.get("/orders/{order_id}/payment/status", response_model=PaymentStatusResponse)
def get_payment_status(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    return PaymentStatusResponse(order_id=order.id, status=order.status, paid=order.status == OrderStatus.PAID.value)


@router.post("/orders/{order_id}/full")
def start_full(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(db, order_id)
    _require_custom_photo(order)
    if order.status not in _PAID_FULL_RETRY_STATUSES:
        raise HTTPException(status_code=409, detail="payment required")
    text = ai_service.generate_script(order, is_preview=False)
    order.description_final = text
    job = generation_service.start_job(order.id, text, kind="full", avatar_id=order.avatar, voice_id=order.voice)
    order.full_job_id = job.job_id
    order.full_status = "queued"
    order.status = OrderStatus.FULL_QUEUED.value
    db.commit()
    return {"ok": True}


@router.get("/video-assets", response_model=VideoAssetsResponse)
def get_video_assets():
    avatars, voices = video_assets_service.list_assets()
    return VideoAssetsResponse(
        avatars=[_avatar_option(item) for item in avatars],
        voices=[
            VoiceOption(id=item.id, name=item.name, language=item.language, gender=item.gender) for item in voices
        ],
    )


@router.post("/video-assets/refresh", response_model=VideoAssetsResponse)
def refresh_video_assets():
    """Invalidate the assets cache and return freshly fetched data."""
    video_assets_service.invalidate_cache()
    avatars, voices = video_assets_service.list_assets()
    return VideoAssetsResponse(
        avatars=[_avatar_option(item) for item in avatars],
        voices=[
            VoiceOption(id=item.id, name=item.name, language=item.language, gender=item.gender) for item in voices
        ],
    )


@router.get("/orders/{order_id}/tts-preview")
def tts_preview(order_id: int, db: Session = Depends(get_db)):
    """Generate MP3 audio via OpenAI TTS for the order's preview text.

    Returns 200 audio/mpeg so the frontend can play it directly.
    Falls back to 204 No Content when OpenAI TTS is unavailable.
    """
    order = _get_order_or_404(db, order_id)
    text = (order.preview_text or order.description_final or "").strip()
    if not text:
        raise HTTPException(status_code=404, detail="no_preview_text")

    gender = _VOICE_GENDER_MAP.get(order.voice or "", "unknown")
    tts = resolve_tts_config(gender)
    if not tts:
        raise HTTPException(status_code=204, detail="tts_not_available")

    try:
        headers = {
            "Authorization": f"Bearer {tts.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": tts.model,
            "input": text[:500],
            "voice": tts.voice,
            "speed": 1.0,
        }
        resp = httpx.post(
            f"{tts.api_base}/audio/speech",
            headers=headers,
            json=payload,
            timeout=httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0),
        )
        if resp.status_code != 200:
            logger.warning("openai_tts_failed", extra={"status": resp.status_code, "order_id": order_id})
            raise HTTPException(status_code=502, detail="tts_upstream_failed")

        return Response(
            content=resp.content,
            media_type="audio/mpeg",
            headers={"Cache-Control": "private, max-age=300"},
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("openai_tts_error", extra={"order_id": order_id})
        raise HTTPException(status_code=502, detail="tts_error")


@router.get("/videos/{job_id}")
def serve_generated_video(job_id: str, db: Session = Depends(get_db)):
    """Serve a locally stored generated video (provider URLs expire)."""
    job = db.get(GenerationJob, job_id)
    if not job or job.status != "done" or not job.local_path:
        raise HTTPException(status_code=404, detail="video not found")
    path = Path(job.local_path).resolve()
    try:
        path.relative_to(storage_dir())
    except ValueError:
        raise HTTPException(status_code=404, detail="video not found") from None
    if not path.is_file():
        raise HTTPException(status_code=404, detail="video not found")
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@router.get("/demo-media/{avatar_id}/{kind}")
def demo_media_proxy(avatar_id: str, kind: str):
    # Allow serving demo/sample videos regardless of current video_provider.
    # Orders may have been created while provider was "demo"; URLs must remain valid.
    source_url = demo_source_url(avatar_id, kind)
    if not source_url:
        raise HTTPException(status_code=404, detail="demo_media_not_found")

    def iter_video():
        try:
            timeout = httpx.Timeout(connect=15.0, read=90.0, write=15.0, pool=15.0)
            with httpx.stream("GET", source_url, timeout=timeout) as upstream:
                upstream.raise_for_status()
                for chunk in upstream.iter_bytes(chunk_size=64 * 1024):
                    if chunk:
                        yield chunk
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"demo_media_upstream_failed: {exc}") from exc

    headers = {"Cache-Control": "public, max-age=600", "Accept-Ranges": "bytes"}
    return StreamingResponse(iter_video(), media_type="video/mp4", headers=headers)
