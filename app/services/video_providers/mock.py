from uuid import uuid4

from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest

_PREVIEW_URL = "https://samplelib.com/lib/preview/mp4/sample-5s.mp4"
_FULL_URL = "https://samplelib.com/lib/preview/mp4/sample-20s.mp4"


class MockVideoProvider(VideoProvider):
    """Deterministic local/dev provider. Does not call external APIs."""

    name = "mock"
    persist_output = False

    def submit(self, request: VideoRequest) -> VideoHandle:
        url = _PREVIEW_URL if request.kind == "preview" else _FULL_URL
        return VideoHandle(provider_job_id=f"mock-{uuid4()}", status="done", result_url=url)

    def get_status(self, provider_job_id: str) -> VideoHandle:
        url = _PREVIEW_URL if "preview" in provider_job_id else _FULL_URL
        return VideoHandle(provider_job_id=provider_job_id, status="done", result_url=url)

    def download(self, handle: VideoHandle) -> bytes:
        raise RuntimeError("mock provider does not download remote sample clips")
