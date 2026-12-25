from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class VideoRequest:
    text: str
    kind: str
    avatar_id: str | None = None
    voice_id: str | None = None
    duration_seconds: int | None = None
    first_frame_jpeg: bytes | None = None


@dataclass
class VideoHandle:
    provider_job_id: str
    status: str
    result_url: str | None = None
    error: str | None = None


class VideoProvider(ABC):
    """Switchable video backend: submit, poll, download.

    Bot, public API, and the order state machine talk only to GenerationService.
    """

    name: str = "base"
    persist_output: bool = True

    @abstractmethod
    def submit(self, request: VideoRequest) -> VideoHandle:
        """Create a generation job. Mock/demo may return status=done immediately."""

    @abstractmethod
    def get_status(self, provider_job_id: str) -> VideoHandle:
        """Poll a previously submitted job."""

    @abstractmethod
    def download(self, handle: VideoHandle) -> bytes:
        """Return video bytes for a completed job."""
