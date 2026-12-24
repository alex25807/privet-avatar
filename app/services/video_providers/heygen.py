import logging
import re
import time

import httpx

from app.config import settings
from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest

logger = logging.getLogger(__name__)


def is_placeholder_asset_id(asset_id: str | None) -> bool:
    """True when the ID is a label/placeholder, not a real HeyGen asset id."""
    if not asset_id:
        return True
    if any(asset_id.startswith(prefix) for prefix in ("demo_", "avatar_", "voice_ru_")):
        return True
    if re.search(r"[а-яёА-ЯЁ\s]", asset_id):
        return True
    if re.match(r"^[a-z]{2,30}$", asset_id):
        return True
    return False


class HeyGenVideoProvider(VideoProvider):
    name = "heygen"
    persist_output = True

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client

    def submit(self, request: VideoRequest) -> VideoHandle:
        if not settings.video_api_key:
            raise RuntimeError("VIDEO_API_KEY is required for heygen provider")

        from app.services.demo_catalog import DEMO_AVATARS  # noqa: PLC0415

        selected_avatar_id = request.avatar_id if not is_placeholder_asset_id(request.avatar_id) else DEMO_AVATARS[0].id
        selected_voice_id = request.voice_id if not is_placeholder_asset_id(request.voice_id) else DEMO_AVATARS[0].default_voice_id
        selected_avatar_id = selected_avatar_id or settings.video_avatar_id
        selected_voice_id = selected_voice_id or settings.video_voice_id
        if not selected_avatar_id or not selected_voice_id:
            raise RuntimeError("VIDEO_AVATAR_ID and VIDEO_VOICE_ID are required for heygen provider")

        payload = {
            "video_inputs": [
                {
                    "character": {"type": "avatar", "avatar_id": selected_avatar_id},
                    "voice": {"type": "text", "voice_id": selected_voice_id, "input_text": request.text},
                    "background": {"type": "color", "value": "#F4F7FA"},
                }
            ],
            "dimension": {"width": 1280, "height": 720},
            "caption": False,
            "test": request.kind == "preview",
            "callback_id": f"privet-avatar-{request.kind}-{int(time.time())}",
        }
        headers = {
            "x-api-key": settings.video_api_key,
            "Content-Type": "application/json",
        }
        create_url = f"{settings.video_api_base.rstrip('/')}{settings.video_create_path}"
        with self._http_client() as client:
            response = client.post(create_url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        video_id = self._extract_video_id(data)
        ready_url = self._extract_video_url(data)
        if ready_url:
            return VideoHandle(provider_job_id=video_id or ready_url, status="done", result_url=ready_url)
        if not video_id:
            raise RuntimeError(f"video_id not found in provider response: {data}")
        return VideoHandle(provider_job_id=video_id, status="processing")

    def get_status(self, provider_job_id: str) -> VideoHandle:
        headers = {"x-api-key": settings.video_api_key}
        status_url = self._build_status_url(provider_job_id)
        with self._http_client() as client:
            response = client.get(status_url, headers=headers)
            response.raise_for_status()
            data = response.json()

        status = str(self._extract_status(data)).lower()
        ready_url = self._extract_video_url(data)
        if status in {"completed", "done", "success"} and ready_url:
            return VideoHandle(provider_job_id=provider_job_id, status="done", result_url=ready_url)
        if status in {"failed", "error"}:
            return VideoHandle(
                provider_job_id=provider_job_id,
                status="failed",
                error=f"provider failed: {data}",
            )
        return VideoHandle(provider_job_id=provider_job_id, status="processing")

    def download(self, handle: VideoHandle) -> bytes:
        if not handle.result_url:
            raise RuntimeError("heygen result url is missing")
        with self._http_client(timeout=90.0) as client:
            response = client.get(handle.result_url)
            response.raise_for_status()
            return response.content

    def _http_client(self, timeout: float = 45.0) -> httpx.Client:
        if self._client is not None:
            return _NullContext(self._client)
        return httpx.Client(timeout=timeout)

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


class _NullContext:
    """Allow an injected client to be used with `with` without closing it."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def __enter__(self) -> httpx.Client:
        return self._client

    def __exit__(self, *args) -> None:
        return None
