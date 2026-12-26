import logging
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock, Thread
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db import SessionLocal
from app.models import GenerationJob, VideoOrder
from app.services.demo_catalog import is_custom_photo_avatar
from app.services.photo_upload import PhotoUploadError, read_photo_jpeg
from app.services.speech_split import split_spoken_segments
from app.services.veo_prompt import build_veo_speech_prompt, clip_duration_for_kind
from app.services.video_providers import VideoHandle, VideoProvider, VideoRequest, get_video_provider
from app.services.video_stitch import extract_last_frame_jpeg, stitch_mp4_clips
from app.services.video_storage import job_file_path, public_video_url, save_video_bytes, storage_dir

logger = logging.getLogger(__name__)


@dataclass
class JobResult:
    job_id: str
    order_id: int
    kind: str
    status: str
    result_url: str | None = None
    local_path: str | None = None
    error: str | None = None
    avatar_id: str | None = None
    voice_id: str | None = None


def _is_rate_limited(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None:
        return exc.response.status_code == 429
    return "429" in str(exc)


def _to_result(row: GenerationJob) -> JobResult:
    return JobResult(
        job_id=row.id,
        order_id=row.order_id,
        kind=row.kind,
        status=row.status,
        result_url=row.result_url,
        local_path=row.local_path,
        error=row.error,
        avatar_id=row.avatar_id,
        voice_id=row.voice_id,
    )


class GenerationService:
    def __init__(
        self,
        session_factory: sessionmaker | None = None,
        provider: VideoProvider | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._provider_override = provider
        self._lock = Lock()
        self._in_flight: set[str] = set()

    def _session(self) -> Session:
        factory = self._session_factory or SessionLocal
        return factory()

    def _provider(self) -> VideoProvider:
        return self._provider_override or get_video_provider()

    def get_preview_url_for_order(self, order_id: int) -> str | None:
        db = self._session()
        try:
            row = db.execute(
                select(GenerationJob)
                .where(
                    GenerationJob.order_id == order_id,
                    GenerationJob.kind == "preview",
                    GenerationJob.status == "done",
                    GenerationJob.result_url.isnot(None),
                )
                .order_by(GenerationJob.created_at.desc())
            ).scalars().first()
            return row.result_url if row else None
        finally:
            db.close()

    def start_job(
        self,
        order_id: int,
        text: str,
        kind: str,
        avatar_id: str | None = None,
        voice_id: str | None = None,
    ) -> JobResult:
        job_id = str(uuid4())
        db = self._session()
        try:
            row = GenerationJob(
                id=job_id,
                order_id=order_id,
                kind=kind,
                status="queued",
                provider=self._provider().name,
                text=text,
                avatar_id=avatar_id,
                voice_id=voice_id,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            result = _to_result(row)
        finally:
            db.close()

        self._spawn(job_id, text)
        return result

    def get_job(self, job_id: str) -> JobResult | None:
        db = self._session()
        try:
            row = db.get(GenerationJob, job_id)
            return _to_result(row) if row else None
        finally:
            db.close()

    def resume_incomplete_jobs(self) -> int:
        """Re-spawn workers for jobs that survived a process restart."""
        db = self._session()
        try:
            rows = (
                db.execute(
                    select(GenerationJob).where(GenerationJob.status.in_(("queued", "processing")))
                )
                .scalars()
                .all()
            )
            pending = [(row.id, row.text or "") for row in rows]
        except Exception:
            logger.exception("resume_incomplete_jobs_query_failed")
            return 0
        finally:
            db.close()

        for job_id, text in pending:
            self._spawn(job_id, text)
        if pending:
            logger.warning("generation_jobs_resumed", extra={"count": len(pending)})
        return len(pending)

    def _spawn(self, job_id: str, text: str) -> None:
        with self._lock:
            if job_id in self._in_flight:
                return
            self._in_flight.add(job_id)
        worker = Thread(target=self._run_job, args=(job_id, text), daemon=True)
        worker.start()

    def _run_job(self, job_id: str, text: str) -> None:
        try:
            self._process_job_with_retry(job_id, text)
        except Exception:
            logger.exception("generation_worker_crashed", extra={"job_id": job_id})
        finally:
            with self._lock:
                self._in_flight.discard(job_id)

    def _process_job_with_retry(self, job_id: str, text: str) -> None:
        attempts = settings.generation_retry_attempts + 1
        for attempt in range(attempts):
            success, rate_limited = self._process_once(job_id, text)
            if success:
                return
            if attempt < attempts - 1:
                delay = (
                    settings.generation_rate_limit_retry_seconds
                    if rate_limited
                    else settings.generation_retry_delay_seconds
                )
                time.sleep(delay)

    def _mark_failed(self, db: Session, row: GenerationJob, error: str) -> None:
        row.status = "failed"
        row.error = error
        row.result_url = None
        db.commit()

    def _process_once(self, job_id: str, text: str) -> tuple[bool, bool]:
        db = self._session()
        try:
            row = db.get(GenerationJob, job_id)
            if not row:
                logger.error("generation_job_missing", extra={"job_id": job_id})
                return True, False

            row.status = "processing"
            db.commit()

            if settings.generation_fail_keyword and settings.generation_fail_keyword in text:
                self._mark_failed(db, row, "generation service failed")
                return False, False

            provider = self._provider()
            first_frame = self._order_photo_jpeg(db, row.order_id, row.avatar_id)
            try:
                if self._should_stitch_full(provider, row.kind):
                    result_url, local_path = self._render_stitched_full(
                        row, provider, text, first_frame_jpeg=first_frame
                    )
                else:
                    handle = self._submit_or_resume(
                        db, row, provider, text, first_frame_jpeg=first_frame
                    )
                    if handle.status != "done":
                        handle = self._poll_until_done(provider, handle)
                    result_url, local_path = self._persist_if_needed(job_id, provider, handle)
                row.status = "done"
                row.result_url = result_url
                row.error = None
                if local_path:
                    row.local_path = local_path
                db.commit()
                return True, False
            except Exception as exc:
                logger.exception(
                    "video_provider_failed",
                    extra={"job_id": job_id, "kind": row.kind, "provider": provider.name},
                )
                self._mark_failed(db, row, str(exc))
                return False, _is_rate_limited(exc)
        finally:
            db.close()

    def _should_stitch_full(self, provider: VideoProvider, kind: str) -> bool:
        return provider.name == "proxyapi" and kind == "full" and settings.video_full_clip_count > 1

    def _order_photo_jpeg(self, db: Session, order_id: int, avatar_id: str | None) -> bytes | None:
        order = db.get(VideoOrder, order_id)
        custom = is_custom_photo_avatar(avatar_id or (order.avatar if order else None))
        if not custom:
            return None
        if not order or not order.photo_path:
            raise RuntimeError("для режима «Своё фото» нужно загрузить фотографию")
        try:
            return read_photo_jpeg(order.photo_path)
        except PhotoUploadError as exc:
            raise RuntimeError(str(exc)) from exc

    def _prompt_for_provider(
        self,
        provider: VideoProvider,
        text: str,
        avatar_id: str | None,
        *,
        clip_index: int = 0,
        clip_count: int = 1,
        photo_mode: bool = False,
        voice_id: str | None = None,
    ) -> str:
        if provider.name != "proxyapi":
            return text
        return build_veo_speech_prompt(
            text,
            avatar_id,
            clip_index=clip_index,
            clip_count=clip_count,
            photo_mode=photo_mode or is_custom_photo_avatar(avatar_id),
            voice_id=voice_id,
        )

    def _submit_or_resume(
        self,
        db: Session,
        row: GenerationJob,
        provider: VideoProvider,
        text: str,
        first_frame_jpeg: bytes | None = None,
    ) -> VideoHandle:
        if row.provider_job_id:
            return provider.get_status(row.provider_job_id)

        duration = clip_duration_for_kind(row.kind) if provider.name == "proxyapi" else None
        request = VideoRequest(
            text=self._prompt_for_provider(
                provider,
                text,
                row.avatar_id,
                photo_mode=bool(first_frame_jpeg) and is_custom_photo_avatar(row.avatar_id),
                voice_id=row.voice_id,
            ),
            kind=row.kind,
            avatar_id=row.avatar_id,
            voice_id=row.voice_id,
            duration_seconds=duration,
            first_frame_jpeg=first_frame_jpeg,
        )
        handle = provider.submit(request)
        row.provider_job_id = handle.provider_job_id
        row.provider = provider.name
        db.commit()
        if handle.status == "failed":
            raise RuntimeError(handle.error or "provider failed")
        return handle

    def _render_one_clip(
        self,
        provider: VideoProvider,
        *,
        text: str,
        kind: str,
        avatar_id: str | None,
        voice_id: str | None,
        clip_index: int,
        clip_count: int,
        first_frame_jpeg: bytes | None = None,
        photo_mode: bool = False,
    ) -> bytes:
        duration = clip_duration_for_kind(kind) if provider.name == "proxyapi" else None
        request = VideoRequest(
            text=self._prompt_for_provider(
                provider,
                text,
                avatar_id,
                clip_index=clip_index,
                clip_count=clip_count,
                photo_mode=photo_mode or is_custom_photo_avatar(avatar_id),
                voice_id=voice_id,
            ),
            kind=kind,
            avatar_id=avatar_id,
            voice_id=voice_id,
            duration_seconds=duration,
            first_frame_jpeg=first_frame_jpeg,
        )
        handle = provider.submit(request)
        if handle.status == "failed":
            raise RuntimeError(handle.error or f"provider failed on clip {clip_index + 1}")
        if handle.status != "done":
            handle = self._poll_until_done(provider, handle)
        data = provider.download(handle)
        if not data:
            raise RuntimeError(f"provider returned empty video for clip {clip_index + 1}")
        return data

    def _render_stitched_full(
        self,
        row: GenerationJob,
        provider: VideoProvider,
        text: str,
        first_frame_jpeg: bytes | None = None,
    ) -> tuple[str, str]:
        clip_count = max(int(settings.video_full_clip_count), 1)
        segments = split_spoken_segments(text, clip_count)
        clip_paths: list[Path] = []
        work_dir = storage_dir()
        continuity_frame = first_frame_jpeg
        photo_mode = is_custom_photo_avatar(row.avatar_id)
        try:
            for index, segment in enumerate(segments):
                try:
                    data = self._render_one_clip(
                        provider,
                        text=segment,
                        kind="full",
                        avatar_id=row.avatar_id,
                        voice_id=row.voice_id,
                        clip_index=index,
                        clip_count=clip_count,
                        first_frame_jpeg=continuity_frame,
                        photo_mode=photo_mode,
                    )
                except Exception as exc:
                    raise RuntimeError(
                        f"full video clip {index + 1} of {clip_count} failed: {exc}"
                    ) from exc
                clip_path = work_dir / f"{row.id}.clip{index}.mp4"
                clip_path.write_bytes(data)
                clip_paths.append(clip_path)
                if index < clip_count - 1:
                    extracted = extract_last_frame_jpeg(clip_path)
                    if extracted:
                        continuity_frame = extracted
                    else:
                        logger.warning(
                            "last_frame_extract_skipped",
                            extra={"job_id": row.id, "clip_index": index},
                        )

            output = job_file_path(row.id)
            stitch_mp4_clips(clip_paths, output)
            return public_video_url(row.id), str(output)
        finally:
            for path in clip_paths:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("clip_cleanup_failed", extra={"path": str(path)})

    def _poll_until_done(self, provider: VideoProvider, handle: VideoHandle) -> VideoHandle:
        poll_start = time.time()
        current = handle
        while time.time() - poll_start < settings.video_poll_timeout_seconds:
            if current.status == "done":
                return current
            if current.status == "failed":
                raise RuntimeError(current.error or "provider failed")
            time.sleep(settings.video_poll_interval_seconds)
            current = provider.get_status(current.provider_job_id)
        raise TimeoutError("video provider polling timeout")

    def _persist_if_needed(
        self, job_id: str, provider: VideoProvider, handle: VideoHandle
    ) -> tuple[str, str | None]:
        if not provider.persist_output:
            if not handle.result_url:
                raise RuntimeError("provider finished without a video url")
            return handle.result_url, None

        data = provider.download(handle)
        if not data:
            raise RuntimeError("provider returned empty video")
        path = save_video_bytes(job_id, data)
        return public_video_url(job_id), str(path)


generation_service = GenerationService()
