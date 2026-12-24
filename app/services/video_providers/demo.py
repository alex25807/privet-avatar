from uuid import uuid4

from app.services.demo_catalog import demo_media_exists, demo_media_url, demo_proxy_url, pick_demo_avatar
from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest


class DemoVideoProvider(VideoProvider):
    """Serves curated local/demo clips. Explicit VIDEO_PROVIDER=demo only."""

    name = "demo"
    persist_output = False

    def submit(self, request: VideoRequest) -> VideoHandle:
        selected = pick_demo_avatar(request.avatar_id)
        filename = selected.preview_file if request.kind == "preview" else selected.full_file
        if demo_media_exists(filename):
            url = demo_media_url(filename)
        else:
            url = demo_proxy_url(selected.id, request.kind)
        return VideoHandle(
            provider_job_id=f"demo-{uuid4()}",
            status="done",
            result_url=url,
        )

    def get_status(self, provider_job_id: str) -> VideoHandle:
        return VideoHandle(provider_job_id=provider_job_id, status="done")

    def download(self, handle: VideoHandle) -> bytes:
        raise RuntimeError("demo provider serves local or proxied catalog clips")
