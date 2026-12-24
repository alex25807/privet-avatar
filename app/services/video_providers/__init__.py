from app.config import settings
from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest
from app.services.video_providers.demo import DemoVideoProvider
from app.services.video_providers.heygen import HeyGenVideoProvider
from app.services.video_providers.mock import MockVideoProvider
from app.services.video_providers.proxyapi import ProxyApiVideoProvider

__all__ = [
    "VideoHandle",
    "VideoProvider",
    "VideoRequest",
    "get_video_provider",
]


def get_video_provider(name: str | None = None) -> VideoProvider:
    key = (name or settings.video_provider or "mock").strip().lower()
    if key == "heygen":
        return HeyGenVideoProvider()
    if key == "proxyapi":
        return ProxyApiVideoProvider()
    if key == "demo":
        return DemoVideoProvider()
    if key in {"mock", ""}:
        return MockVideoProvider()
    raise ValueError(f"Unknown video provider: {key}")
