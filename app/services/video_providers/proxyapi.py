import logging

import httpx

from app.config import settings
from app.services.veo_prompt import (
    clip_duration_for_kind,
    first_frame_images_payload,
    validate_veo_clip_duration,
)
from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest

logger = logging.getLogger(__name__)

_DONE = {"completed", "done", "success"}
_FAILED = {"failed", "error", "cancelled", "canceled"}
_PROCESSING = {"pending", "queued", "processing", "running", "in_progress"}


class ProxyApiVideoProvider(VideoProvider):
    """ProxyAPI video API: POST /v1/videos, GET /v1/videos/{id}, GET /v1/videos/{id}/content."""

    name = "proxyapi"
    persist_output = True

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client

    def submit(self, request: VideoRequest) -> VideoHandle:
        api_key = settings.resolved_proxyapi_api_key()
        if not api_key:
            raise RuntimeError("PROXYAPI_API_KEY or VIDEO_API_KEY is required for proxyapi provider")

        if request.duration_seconds is not None:
            duration = validate_veo_clip_duration(request.duration_seconds)
        else:
            duration = clip_duration_for_kind(request.kind)

        payload = {
            "model": settings.video_model,
            "prompt": request.text,
            "resolution": settings.video_output_resolution,
            "duration": duration,
            "generate_audio": settings.video_generate_audio,
        }
        if request.first_frame_jpeg:
            payload["frame_images"] = first_frame_images_payload(request.first_frame_jpeg)
        with self._http_client() as client:
            response = client.post(
                self._url("/v1/videos"),
                json=payload,
                headers=self._headers(api_key),
            )
            response.raise_for_status()
            data = response.json()

        job_id = self._extract_id(data)
        if not job_id:
            raise RuntimeError(f"video id not found in proxyapi response: {data}")
        status = self._normalize_status(data.get("status"))
        result_url = self._extract_content_url(data, job_id)
        return VideoHandle(
            provider_job_id=job_id,
            status=status,
            result_url=result_url,
            error=self._extract_error(data) if status == "failed" else None,
        )

    def get_status(self, provider_job_id: str) -> VideoHandle:
        api_key = settings.resolved_proxyapi_api_key()
        with self._http_client() as client:
            response = client.get(
                self._url(f"/v1/videos/{provider_job_id}"),
                headers=self._headers(api_key),
            )
            response.raise_for_status()
            data = response.json()

        status = self._normalize_status(data.get("status"))
        result_url = self._extract_content_url(data, provider_job_id)
        return VideoHandle(
            provider_job_id=provider_job_id,
            status=status,
            result_url=result_url,
            error=self._extract_error(data) if status == "failed" else None,
        )

    def download(self, handle: VideoHandle) -> bytes:
        api_key = settings.resolved_proxyapi_api_key()
        content_url = handle.result_url or self._url(f"/v1/videos/{handle.provider_job_id}/content")
        with self._http_client(timeout=120.0) as client:
            response = client.get(content_url, headers=self._headers(api_key))
            response.raise_for_status()
            if not response.content:
                raise RuntimeError("proxyapi returned empty video content")
            return response.content

    def _url(self, path: str) -> str:
        return f"{settings.resolved_proxyapi_api_base().rstrip('/')}{path}"

    @staticmethod
    def _headers(api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _http_client(self, timeout: float = 45.0) -> httpx.Client:
        if self._client is not None:
            return _NullContext(self._client)
        return httpx.Client(timeout=timeout)

    @staticmethod
    def _extract_id(data: dict) -> str | None:
        for key in ("id", "video_id", "task_id"):
            if isinstance(data.get(key), str) and data[key]:
                return data[key]
        return None

    def _extract_content_url(self, data: dict, job_id: str) -> str | None:
        urls = data.get("unsigned_urls")
        if isinstance(urls, list) and urls and isinstance(urls[0], str):
            return urls[0]
        for key in ("video_url", "url", "content_url"):
            if isinstance(data.get(key), str) and data[key]:
                return data[key]
        if self._normalize_status(data.get("status")) == "done":
            return self._url(f"/v1/videos/{job_id}/content")
        return None

    @staticmethod
    def _extract_error(data: dict) -> str | None:
        error = data.get("error")
        if isinstance(error, str) and error:
            return error
        if isinstance(error, dict):
            return str(error.get("message") or error)
        return None

    @staticmethod
    def _normalize_status(raw: object) -> str:
        status = str(raw or "processing").lower()
        if status in _DONE:
            return "done"
        if status in _FAILED:
            return "failed"
        if status in _PROCESSING:
            return "processing"
        return "processing"


class _NullContext:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def __enter__(self) -> httpx.Client:
        return self._client

    def __exit__(self, *args) -> None:
        return None
