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
    "provider_generates_native_audio",
]


def provider_generates_native_audio(name: str | None = None) -> bool:
    """True when the active video model already speaks (Veo via ProxyAPI)."""
    key = (name or settings.video_provider or "mock").strip().lower()
    if key != "proxyapi":
        return False
    return bool(settings.video_generate_audio)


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
