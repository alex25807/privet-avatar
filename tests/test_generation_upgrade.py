import json
import time
from datetime import datetime

import httpx

from app.config import settings
from app.models import GenerationJob, User, VideoOrder
from app.services.generation import GenerationService, generation_service
from app.services.messages import FULL_FAILED_USER_MESSAGE, PREVIEW_FAILED_USER_MESSAGE
from app.services.tts import resolve_tts_config
from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest
from app.services.video_providers.proxyapi import ProxyApiVideoProvider
from app.state_machine import OrderStatus
from tests.conftest import TestingSessionLocal


def _seed_order(db_session, telegram_user_id: int = 900):
    user = User(telegram_user_id=telegram_user_id, first_name="Gen")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    order = VideoOrder(
        user_id=user.id,
        correlation_id=f"corr-{telegram_user_id}",
        status="draft",
        telegram_chat_id=1001,
        price_minor_units=settings.order_price_minor_units,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    return user, order


def _wait_job(service: GenerationService, job_id: str, timeout: float = 2.0):
    deadline = time.time() + timeout
    result = None
    while time.time() < deadline:
        result = service.get_job(job_id)
        if result and result.status in {"done", "failed"}:
            return result
        time.sleep(0.05)
    return result


class _RateLimitedProvider(VideoProvider):
    name = "heygen"
    persist_output = False

    def submit(self, request: VideoRequest) -> VideoHandle:
        raise RuntimeError("429 Too Many Requests")

    def get_status(self, provider_job_id: str) -> VideoHandle:
        raise RuntimeError("429 Too Many Requests")

    def download(self, handle: VideoHandle) -> bytes:
        raise RuntimeError("not reached")


class _PreviewOkFullFailProvider(VideoProvider):
    name = "heygen"
    persist_output = False

    def submit(self, request: VideoRequest) -> VideoHandle:
        if request.kind == "preview":
            return VideoHandle(
                provider_job_id="preview-ok",
                status="done",
                result_url="https://cdn.example/preview.mp4",
            )
        raise RuntimeError("full render exploded")

    def get_status(self, provider_job_id: str) -> VideoHandle:
        if provider_job_id == "preview-ok":
            return VideoHandle(
                provider_job_id=provider_job_id,
                status="done",
                result_url="https://cdn.example/preview.mp4",
            )
        return VideoHandle(provider_job_id=provider_job_id, status="failed", error="boom")

    def download(self, handle: VideoHandle) -> bytes:
        raise RuntimeError("not persisted")


class _PersistingProvider(VideoProvider):
    name = "proxyapi"
    persist_output = True

    def submit(self, request: VideoRequest) -> VideoHandle:
        return VideoHandle(provider_job_id="stored-1", status="done", result_url="https://expire.example/v.mp4")

    def get_status(self, provider_job_id: str) -> VideoHandle:
        return VideoHandle(provider_job_id=provider_job_id, status="done", result_url="https://expire.example/v.mp4")

    def download(self, handle: VideoHandle) -> bytes:
        return b"fake-mp4-bytes"


def test_preview_rate_limit_fails_honestly_without_demo_clip(db_session):
    _, order = _seed_order(db_session)
    service = GenerationService(session_factory=TestingSessionLocal, provider=_RateLimitedProvider())
    job = service.start_job(order.id, "hello", kind="preview")
    result = _wait_job(service, job.job_id)
    assert result is not None
    assert result.status == "failed"
    assert result.result_url is None
    assert result.error
    assert "rate_limited_demo_fallback" not in (result.error or "")
    assert "mixkit" not in (result.result_url or "")


def test_full_failure_does_not_reuse_preview(db_session):
    _, order = _seed_order(db_session, telegram_user_id=901)
    service = GenerationService(session_factory=TestingSessionLocal, provider=_PreviewOkFullFailProvider())
    preview = service.start_job(order.id, "preview text", kind="preview")
    preview_result = _wait_job(service, preview.job_id)
    assert preview_result is not None
    assert preview_result.status == "done"
    assert preview_result.result_url == "https://cdn.example/preview.mp4"

    full = service.start_job(order.id, "full text", kind="full")
    full_result = _wait_job(service, full.job_id)
    assert full_result is not None
    assert full_result.status == "failed"
    assert full_result.result_url is None
    assert full_result.result_url != preview_result.result_url


def test_mock_provider_still_completes(db_session):
    _, order = _seed_order(db_session, telegram_user_id=902)
    job = generation_service.start_job(order.id, "hello mock", kind="preview")
    result = _wait_job(generation_service, job.job_id)
    assert result is not None
    assert result.status == "done"
    assert result.result_url


def test_job_persists_across_service_restart(db_session):
    _, order = _seed_order(db_session, telegram_user_id=903)
    first = GenerationService(session_factory=TestingSessionLocal)
    job = first.start_job(order.id, "persist me", kind="full")
    result = _wait_job(first, job.job_id)
    assert result is not None
    assert result.status == "done"

    restarted = GenerationService(session_factory=TestingSessionLocal)
    loaded = restarted.get_job(job.job_id)
    assert loaded is not None
    assert loaded.status == "done"
    assert loaded.result_url == result.result_url
    row = db_session.get(GenerationJob, job.job_id)
    assert row is not None
    assert row.provider == "mock"


def test_resume_incomplete_jobs_after_restart(db_session):
    _, order = _seed_order(db_session, telegram_user_id=904)
    now = datetime.utcnow()
    stuck = GenerationJob(
        id="stuck-job-1",
        order_id=order.id,
        kind="preview",
        status="queued",
        provider="mock",
        text="resume please",
        created_at=now,
        updated_at=now,
    )
    db_session.add(stuck)
    db_session.commit()

    restarted = GenerationService(session_factory=TestingSessionLocal)
    asserted = restarted.resume_incomplete_jobs()
    assert asserted == 1
    result = _wait_job(restarted, "stuck-job-1")
    assert result is not None
    assert result.status == "done"


def test_persisting_provider_stores_local_file_and_serves_it(client, db_session):
    _, order = _seed_order(db_session, telegram_user_id=905)
    service = GenerationService(session_factory=TestingSessionLocal, provider=_PersistingProvider())
    job = service.start_job(order.id, "store me", kind="full")
    result = _wait_job(service, job.job_id)
    assert result is not None
    assert result.status == "done"
    assert result.result_url and result.result_url.endswith(f"/api/videos/{job.job_id}")
    assert result.local_path
    db_session.expire_all()
    row = db_session.get(GenerationJob, job.job_id)
    assert row is not None
    assert row.local_path
    assert result.local_path == row.local_path
    response = client.get(f"/api/videos/{job.job_id}")
    assert response.status_code == 200
    assert response.content == b"fake-mp4-bytes"


def test_proxyapi_provider_submit_poll_download(monkeypatch):
    settings.proxyapi_api_key = "proxy-test-key"
    settings.video_model = "google/veo-3.1-fast"
    settings.video_full_clip_duration_seconds = 6
    settings.video_output_resolution = "720p"

    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        auth = request.headers.get("authorization")
        assert auth == "Bearer proxy-test-key"
        if request.method == "POST" and request.url.path.endswith("/v1/videos"):
            payload = json.loads(request.content.decode())
            assert payload["model"] == "google/veo-3.1-fast"
            assert payload["duration"] == 6
            assert payload["resolution"] == "720p"
            assert payload["generate_audio"] is True
            assert payload["prompt"] == "С днём рождения"
            return httpx.Response(200, json={"id": "job-abc", "status": "pending"})
        if request.url.path.endswith("/v1/videos/job-abc/content"):
            return httpx.Response(200, content=b"mp4-data")
        if request.url.path.endswith("/v1/videos/job-abc"):
            return httpx.Response(
                200,
                json={
                    "id": "job-abc",
                    "status": "completed",
                    "unsigned_urls": ["https://api.proxyapi.ru/v1/videos/job-abc/content"],
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    provider = ProxyApiVideoProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    handle = provider.submit(VideoRequest(text="С днём рождения", kind="full"))
    assert handle.provider_job_id == "job-abc"
    assert handle.status == "processing"

    status = provider.get_status("job-abc")
    assert status.status == "done"
    data = provider.download(status)
    assert data == b"mp4-data"
    assert any(method == "POST" for method, _ in calls)


def test_proxyapi_429_is_honest_failure(db_session):
    settings.proxyapi_api_key = "proxy-test-key"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    provider = ProxyApiVideoProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    service = GenerationService(session_factory=TestingSessionLocal, provider=provider)
    _, order = _seed_order(db_session, telegram_user_id=906)
    job = service.start_job(order.id, "hello", kind="preview")
    result = _wait_job(service, job.job_id, timeout=3.0)
    assert result is not None
    assert result.status == "failed"
    assert result.result_url is None


def test_tts_uses_dedicated_settings_with_ai_fallback():
    settings.tts_api_key = "tts-key"
    settings.tts_api_base = "https://api.proxyapi.ru/openai/v1"
    settings.tts_model = "eleven_multilingual_v2"
    settings.tts_voice = ""
    settings.ai_api_key = "ai-key"
    settings.ai_api_base = "https://api.openai.com/v1"
    cfg = resolve_tts_config("female")
    assert cfg is not None
    assert cfg.api_key == "tts-key"
    assert cfg.api_base == "https://api.proxyapi.ru/openai/v1"
    assert cfg.model == "eleven_multilingual_v2"
    assert cfg.voice == "nova"

    settings.tts_api_key = ""
    settings.tts_api_base = ""
    settings.tts_model = "tts-1"
    cfg = resolve_tts_config("male")
    assert cfg is not None
    assert cfg.api_key == "ai-key"
    assert cfg.api_base == "https://api.openai.com/v1"
    assert cfg.model == "tts-1"
    assert cfg.voice == "onyx"

    settings.ai_api_key = ""
    assert resolve_tts_config() is None


def test_tts_preview_endpoint_uses_configured_model(client, db_session, monkeypatch):
    _, order = _seed_order(db_session, telegram_user_id=911)
    order.preview_text = "Привет, это превью"
    db_session.commit()
    settings.tts_api_key = "tts-key"
    settings.tts_api_base = "https://api.proxyapi.ru/openai/v1"
    settings.tts_model = "fish-speech-1.5"
    captured: dict = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["payload"] = kwargs.get("json")
        captured["headers"] = kwargs.get("headers")

        class _Resp:
            status_code = 200
            content = b"ID3fake-mp3"

        return _Resp()

    monkeypatch.setattr("app.api.public.httpx.post", fake_post)
    response = client.get(f"/api/orders/{order.id}/tts-preview")
    assert response.status_code == 200
    assert response.content == b"ID3fake-mp3"
    assert captured["url"] == "https://api.proxyapi.ru/openai/v1/audio/speech"
    assert captured["payload"]["model"] == "fish-speech-1.5"
    assert captured["headers"]["Authorization"] == "Bearer tts-key"


def test_failed_preview_status_returns_russian_error(client, db_session):
    _, order = _seed_order(db_session, telegram_user_id=907)
    order.preview_job_id = "gone"
    order.preview_status = "failed"
    order.status = OrderStatus.PREVIEW_FAILED.value
    db_session.commit()
    response = client.get(f"/api/orders/{order.id}/status")
    assert response.status_code == 200
    body = response.json()
    assert body["preview_status"] == "failed"
    assert body["error"] == PREVIEW_FAILED_USER_MESSAGE
    assert body["preview_url"] is None


def test_full_retry_allowed_after_failed_paid_render(client, db_session):
    _, order = _seed_order(db_session, telegram_user_id=908)
    order.status = OrderStatus.FULL_FAILED.value
    order.full_status = "failed"
    order.description_raw = "Анна, коллега, день рождения"
    db_session.commit()
    response = client.post(f"/api/orders/{order.id}/full")
    assert response.status_code == 200
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    assert refreshed.status == OrderStatus.FULL_QUEUED.value
    assert refreshed.full_job_id


def test_full_retry_rejected_if_unpaid(client, db_session):
    _, order = _seed_order(db_session, telegram_user_id=909)
    order.status = OrderStatus.PREVIEW_DONE.value
    db_session.commit()
    response = client.post(f"/api/orders/{order.id}/full")
    assert response.status_code == 409


def test_failed_full_status_message(client, db_session):
    _, order = _seed_order(db_session, telegram_user_id=910)
    order.full_status = "failed"
    order.status = OrderStatus.FULL_FAILED.value
    db_session.commit()
    body = client.get(f"/api/orders/{order.id}/status").json()
    assert body["error"] == FULL_FAILED_USER_MESSAGE
    assert body["is_demo_result"] is True
