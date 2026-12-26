from pathlib import Path

from app.config import settings


def storage_dir() -> Path:
    path = Path(settings.video_storage_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def job_file_path(job_id: str) -> Path:
    safe_id = Path(job_id).name
    if not safe_id or safe_id != job_id:
        raise ValueError("invalid job id")
    return storage_dir() / f"{safe_id}.mp4"


def save_video_bytes(job_id: str, data: bytes) -> Path:
    dest = job_file_path(job_id)
    dest.write_bytes(data)
    return dest


def public_video_url(job_id: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/api/videos/{job_id}"


def resolve_local_video_path(job_id: str | None, local_path: str | None = None) -> Path | None:
    """Return an on-disk MP4 for a generation job, if it exists."""
    if local_path:
        candidate = Path(local_path)
        if candidate.is_file():
            return candidate
    if not job_id:
        return None
    try:
        stored = job_file_path(job_id)
    except ValueError:
        return None
    if stored.is_file():
        return stored
    return None
