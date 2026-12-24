import logging
import time
from dataclasses import dataclass
from threading import Lock, Thread
from uuid import uuid4

import httpx

from app.config import settings
from app.services.demo_catalog import demo_media_exists, demo_media_url, demo_proxy_url, pick_demo_avatar

logger = logging.getLogger(__name__)


@dataclass
class JobResult:
    job_id: str
    order_id: int
    kind: str
    status: str
    result_url: str | None = None
    error: str | None = None
    avatar_id: str | None = None
    voice_id: str | None = None


class InMemoryGenerationService:
    def __init__(self) -> None:
        self.jobs: dict[str, JobResult] = {}
        self._lock = Lock()

    def get_preview_url_for_order(self, order_id: int) -> str | None:
        """Return the result_url from any completed preview job for this order."""
        with self._lock:
            for job in self.jobs.values():
                if job.order_id == order_id and job.kind == "preview" and job.status == "done" and job.result_url:
                    return job.result_url
        return None

    def start_job(self, order_id: int, text: str, kind: str, avatar_id: str | None = None, voice_id: str | None = None) -> JobResult:
        job_id = str(uuid4())
        job = JobResult(
            job_id=job_id,
            order_id=order_id,
            kind=kind,
            status="queued",
            avatar_id=avatar_id,
            voice_id=voice_id,
        )
        with self._lock:
            self.jobs[job_id] = job

        worker = Thread(target=self._process_job_with_retry, args=(job_id, text), daemon=True)
        worker.start()
        return job

    def get_job(self, job_id: str) -> JobResult | None:
        with self._lock:
            return self.jobs.get(job_id)

    def _process_job_with_retry(self, job_id: str, text: str) -> None:
        attempts = settings.generation_retry_attempts + 1
        for attempt in range(attempts):
            success, rate_limited = self._process_once(job_id, text)
            if success:
                return
            if attempt < attempts - 1:
                delay = 15.0 if rate_limited else settings.generation_retry_delay_seconds
                time.sleep(delay)

    def _process_once(self, job_id: str, text: str) -> tuple[bool, bool]:
        """Return (success, rate_limited)."""
        with self._lock:
            job = self.jobs[job_id]
            job.status = "processing"

        time.sleep(0.05)
        if settings.generation_fail_keyword and settings.generation_fail_keyword in text:
            with self._lock:
                job.status = "failed"
                job.error = "generation service failed"
            return False, False

        if settings.video_provider == "heygen" and settings.video_api_key:
            try:
                result_url = self._render_with_heygen(job.kind, text, job.avatar_id, job.voice_id)
            except Exception as exc:
                logger.exception("video_provider_failed", extra={"job_id": job_id, "kind": job.kind})
                rate_limited = "429" in str(exc)

                # For full videos: fall back to approved preview.
                if job.kind == "full":
                    fallback = self.get_preview_url_for_order(job.order_id)
                    if fallback:
                        logger.warning("full_video_failed_using_preview_fallback", extra={"job_id": job_id})
                        with self._lock:
                            job.status = "done"
                            job.result_url = fallback
                        return True, False

                # For preview on 429: use demo proxy so user still sees something.
                if rate_limited and job.kind == "preview":
                    selected = pick_demo_avatar(job.avatar_id)
                    demo_url = (
                        demo_media_url(selected.preview_file)
                        if demo_media_exists(selected.preview_file)
                        else demo_proxy_url(selected.id, "preview")
                    )
                    logger.warning(
                        "preview_rate_limited_using_demo_fallback",
                        extra={"job_id": job_id, "demo_url": demo_url},
                    )
                    with self._lock:
                        job.status = "done"
                        job.result_url = demo_url
                        job.error = "rate_limited_demo_fallback"
                    return True, False

                with self._lock:
                    job.status = "failed"
                    job.error = str(exc)
                return False, rate_limited
        else:
            if settings.video_provider == "demo":
                selected = pick_demo_avatar(job.avatar_id)
                if job.kind == "preview":
                    filename = selected.preview_file
                else:
                    filename = selected.full_file
                # Prefer local checked asset, fallback to backend proxy URL.
                if demo_media_exists(filename):
                    result_url = demo_media_url(filename)
                else:
                    result_url = demo_proxy_url(selected.id, job.kind)
            else:
                # Mock fallback if demo catalog/provider is not enabled.
                if job.kind == "preview":
                    result_url = "https://samplelib.com/lib/preview/mp4/sample-5s.mp4"
                else:
                    result_url = "https://samplelib.com/lib/preview/mp4/sample-20s.mp4"

        with self._lock:
            job.status = "done"
            job.result_url = result_url
            job.error = None
        return True, False

    @staticmethod
    def _is_mock_id(asset_id: str | None) -> bool:
        """Return True if the ID is a placeholder or text description, not a real HeyGen asset ID.

        Real HeyGen IDs look like: Aditya_public_4, Abigail_expressive_2024112501,
        or a UUID hex: aa28b796ef284c5a80497034afe9d93e.
        Text descriptions like "fun", "дружелюбный", "friendly" must be rejected.
        """
        import re  # noqa: PLC0415
        if not asset_id:
            return True
        # Known legacy mock prefixes.
        if any(asset_id.startswith(p) for p in ("demo_", "avatar_", "voice_ru_")):
            return True
        # Contains Cyrillic characters or spaces → definitely a text description.
        if re.search(r"[а-яёА-ЯЁ\s]", asset_id):
            return True
        # Pure alphabetic lowercase word without underscores or digits → text label (fun, friendly…).
        if re.match(r"^[a-z]{2,30}$", asset_id):
            return True
        return False

    def _render_with_heygen(self, kind: str, text: str, avatar_id: str | None, voice_id: str | None) -> str:
        from app.services.demo_catalog import DEMO_AVATARS, DEMO_VOICES  # noqa: PLC0415

        # If the stored IDs are mock placeholders, swap in the first real curated IDs.
        selected_avatar_id = avatar_id if not self._is_mock_id(avatar_id) else DEMO_AVATARS[0].id
        selected_voice_id = voice_id if not self._is_mock_id(voice_id) else DEMO_AVATARS[0].default_voice_id
        # Allow .env overrides to take precedence.
        selected_avatar_id = selected_avatar_id or settings.video_avatar_id
        selected_voice_id = selected_voice_id or settings.video_voice_id
        if not selected_avatar_id or not selected_voice_id:
            raise RuntimeError("VIDEO_AVATAR_ID and VIDEO_VOICE_ID are required for heygen provider")
        payload = {
            "video_inputs": [
                {
                    "character": {"type": "avatar", "avatar_id": selected_avatar_id},
                    "voice": {"type": "text", "voice_id": selected_voice_id, "input_text": text},
                    "background": {"type": "color", "value": "#F4F7FA"},
                }
            ],
            "dimension": {"width": 1280, "height": 720},
            "caption": False,
            "test": kind == "preview",
            "callback_id": f"privet-avatar-{kind}-{int(time.time())}",
        }
        headers = {
            "x-api-key": settings.video_api_key,
            "Content-Type": "application/json",
        }

        create_url = f"{settings.video_api_base.rstrip('/')}{settings.video_create_path}"
        with httpx.Client(timeout=45.0) as client:
            create_resp = client.post(create_url, json=payload, headers=headers)
            create_resp.raise_for_status()
            create_data = create_resp.json()

            video_id = self._extract_video_id(create_data)
            ready_url = self._extract_video_url(create_data)
            if ready_url:
                return ready_url
            if not video_id:
                raise RuntimeError(f"video_id not found in provider response: {create_data}")

            poll_start = time.time()
            while time.time() - poll_start < settings.video_poll_timeout_seconds:
                status_url = self._build_status_url(video_id)
                status_resp = client.get(status_url, headers={"x-api-key": settings.video_api_key})
                status_resp.raise_for_status()
                status_data = status_resp.json()

                status = str(self._extract_status(status_data)).lower()
                ready_url = self._extract_video_url(status_data)
                if status in {"completed", "done", "success"} and ready_url:
                    return ready_url
                if status in {"failed", "error"}:
                    raise RuntimeError(f"provider failed: {status_data}")

                time.sleep(settings.video_poll_interval_seconds)

        raise TimeoutError("video provider polling timeout")

    def _build_status_url(self, video_id: str) -> str:
        path = settings.video_status_path.format(video_id=video_id)
        return f"{settings.video_api_base.rstrip('/')}{path}"

    @staticmethod
    def _extract_video_id(data: dict) -> str | None:
        for key in ("video_id", "id"):
            if isinstance(data.get(key), str):
                return data[key]
        if isinstance(data.get("data"), dict):
            inner = data["data"]
            for key in ("video_id", "id"):
                if isinstance(inner.get(key), str):
                    return inner[key]
        return None

    @staticmethod
    def _extract_video_url(data: dict) -> str | None:
        for key in ("video_url", "url"):
            if isinstance(data.get(key), str):
                return data[key]
        if isinstance(data.get("data"), dict):
            inner = data["data"]
            for key in ("video_url", "url"):
                if isinstance(inner.get(key), str):
                    return inner[key]
        return None

    @staticmethod
    def _extract_status(data: dict) -> str:
        if isinstance(data.get("status"), str):
            return data["status"]
        if isinstance(data.get("data"), dict) and isinstance(data["data"].get("status"), str):
            return data["data"]["status"]
        return "processing"


generation_service = InMemoryGenerationService()
