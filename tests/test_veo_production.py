import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from app.config import settings
from app.models import VideoOrder
from app.services.ai import AiService, script_context_for_order, _quality_issues, _word_count
from app.services.demo_catalog import (
    ALINA_AVATAR_ID,
    CUSTOM_PHOTO_AVATAR_ID,
    DED_MOROZ_AVATAR_ID,
    DEMO_AVATARS,
    IGOR_AVATAR_ID,
    character_avatars,
)
from app.services.generation import GenerationService
from app.services.speech_split import split_hook_and_continuation, split_spoken_segments
from app.services.veo_prompt import (
    DEFAULT_AVATAR_LOOK,
    VEO_ALLOWED_CLIP_DURATIONS,
    build_veo_speech_prompt,
    resolve_avatar_look,
    validate_veo_clip_duration,
)
from app.services.video_assets import video_assets_service
from app.services.video_providers.base import VideoHandle, VideoProvider, VideoRequest
from app.services.video_providers.proxyapi import ProxyApiVideoProvider
from app.services.video_stitch import stitch_mp4_clips
from tests.conftest import TestingSessionLocal
from tests.test_generation_upgrade import _seed_order, _wait_job

FFMPEG = shutil.which("ffmpeg")


def _greeting_full() -> str:
    return (
        "Привет, Анна! Поздравляю тебя с днём рождения. "
        "Пусть рядом будут близкие люди, которых ты любишь. "
        "Радости, света и тепла в этом светлом дне!"
    )


class _RecordingProxy(VideoProvider):
    name = "proxyapi"
    persist_output = True

    def __init__(self, clip_bytes: bytes, fail_second: bool = False) -> None:
        self.requests: list[VideoRequest] = []
        self.clip_bytes = clip_bytes
        self.fail_second = fail_second

    def submit(self, request: VideoRequest) -> VideoHandle:
        self.requests.append(request)
        if self.fail_second and len(self.requests) % 2 == 0:
            raise RuntimeError("second clip failed")
        job_id = f"clip-{len(self.requests)}"
        return VideoHandle(provider_job_id=job_id, status="done", result_url=f"https://expire.example/{job_id}.mp4")

    def get_status(self, provider_job_id: str) -> VideoHandle:
        return VideoHandle(
            provider_job_id=provider_job_id,
            status="done",
            result_url=f"https://expire.example/{provider_job_id}.mp4",
        )

    def download(self, handle: VideoHandle) -> bytes:
        return self.clip_bytes


def _tiny_mp4_bytes(tmp_path: Path, color: str = "red") -> bytes:
    if not FFMPEG:
        pytest.skip("ffmpeg is required for stitched video tests")
    dest = tmp_path / f"{color}.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=320x240:d=0.25",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.25",
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )
    return dest.read_bytes()


def test_validate_veo_clip_duration_allows_only_4_6_8():
    for allowed in sorted(VEO_ALLOWED_CLIP_DURATIONS):
        assert validate_veo_clip_duration(allowed) == allowed
    for bad in (7, 35, 0, 5, 16):
        with pytest.raises(ValueError, match="4, 6, or 8"):
            validate_veo_clip_duration(bad)


def test_proxyapi_never_sends_invalid_duration():
    settings.proxyapi_api_key = "proxy-test-key"
    posted: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        posted.append(json.loads(request.content.decode()))
        return httpx.Response(200, json={"id": "job-bad", "status": "pending"})

    provider = ProxyApiVideoProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ValueError, match="4, 6, or 8"):
        provider.submit(VideoRequest(text="hi", kind="preview", duration_seconds=7))
    with pytest.raises(ValueError, match="4, 6, or 8"):
        provider.submit(VideoRequest(text="hi", kind="full", duration_seconds=35))
    settings.video_preview_duration_seconds = 7
    with pytest.raises(ValueError, match="4, 6, or 8"):
        provider.submit(VideoRequest(text="hi", kind="preview"))
    assert posted == []


def test_avatar_prompt_builder_is_consistent_across_catalog_and_default():
    speech = "Привет, Анна! Поздравляю тебя с праздником!"
    seen_visuals: set[str] = set()
    for avatar in character_avatars():
        look = resolve_avatar_look(avatar.id)
        prompt = build_veo_speech_prompt(speech, avatar.id)
        assert look.visual in prompt
        assert look.setting in prompt
        assert "medium close-up" in prompt
        assert "looking directly at the camera" in prompt
        assert "speaking clearly in Russian" in prompt
        assert speech in prompt
        seen_visuals.add(look.visual)
        clip0 = build_veo_speech_prompt(speech, avatar.id, clip_index=0, clip_count=2)
        clip1 = build_veo_speech_prompt("Вторая фраза поздравления.", avatar.id, clip_index=1, clip_count=2)
        assert look.visual in clip0 and look.visual in clip1
        assert "Same person" in clip0 and "Same person" in clip1
        assert "Вторая фраза поздравления." in clip1
    assert len(seen_visuals) == len(character_avatars())

    alina = resolve_avatar_look(ALINA_AVATAR_ID)
    alina_prompt = build_veo_speech_prompt(speech, ALINA_AVATAR_ID)
    assert "cozy festive living room" in alina_prompt
    assert "Christmas tree" in alina_prompt
    assert alina.setting in alina_prompt

    default_prompt = build_veo_speech_prompt(speech, "unknown-avatar-xyz")
    assert DEFAULT_AVATAR_LOOK.visual in default_prompt
    assert speech in default_prompt

    assert resolve_avatar_look("avatar_casual_host").id == IGOR_AVATAR_ID
    assert resolve_avatar_look("Алина, ведущая").name == "Алина"
    assert resolve_avatar_look(DED_MOROZ_AVATAR_ID).name == "Дед Мороз"

    photo_prompt = build_veo_speech_prompt(speech, CUSTOM_PHOTO_AVATAR_ID)
    assert "image-to-video" in photo_prompt
    assert speech in photo_prompt
    assert "conversational Russian" in photo_prompt

    playful = build_veo_speech_prompt(speech, DED_MOROZ_AVATAR_ID, voice_id="veo_mood_playful")
    assert "upbeat energetic intonation" in playful
    assert "deep warm grandfatherly Russian voice" in playful
    male_photo = build_veo_speech_prompt(
        speech, CUSTOM_PHOTO_AVATAR_ID, voice_id="veo_photo_male_warm"
    )
    assert "male Russian voice" in male_photo
    assert "warm heartfelt intonation" in male_photo


def test_split_russian_greeting_into_two_balanced_segments():
    text = _greeting_full()
    segments = split_spoken_segments(text, 2)
    assert len(segments) == 2
    assert all(segments)
    joined = " ".join(segments)
    for word in ("Анна", "рождения", "любишь", "Радости"):
        assert word in joined
    counts = [_word_count(s) for s in segments]
    assert abs(counts[0] - counts[1]) <= 4
    assert split_spoken_segments(text, 1) == [text]


def test_split_hook_and_continuation_keeps_opening_phrase():
    text = _greeting_full()
    hook, continuation = split_hook_and_continuation(text)
    assert hook.startswith("Привет, Анна")
    assert "любишь" in continuation
    assert hook not in continuation
    assert _word_count(hook) <= 10


def test_fallback_greeting_lengths_fit_preview_and_full():
    service = AiService()
    order = VideoOrder(
        user_id=1,
        correlation_id="c1",
        description_raw="Коллега Анна, день рождения",
        occasion="днём рождения",
        style="теплый",
        recipient="коллега",
        avatar="Abigail_expressive_2024112501",
        voice="aa28b796ef284c5a80497034afe9d93e",
    )
    preview = service.generate_script(order, is_preview=True)
    full = service.generate_script(order, is_preview=False)
    assert 6 <= _word_count(preview) <= 12
    assert 25 <= _word_count(full) <= 38
    assert "Анна" in preview and "Анна" in full
    preview_issues = _quality_issues(preview, "Анна", is_preview=True)
    full_issues = _quality_issues(full, "Анна", is_preview=False)
    assert not any("короткий" in i or "длинный" in i or "короткое" in i or "длинное" in i for i in preview_issues)
    assert not any("короткий" in i or "длинный" in i for i in full_issues)


def test_script_context_uses_veo_delivery_mood_and_gender():
    warm_photo = VideoOrder(
        user_id=1,
        correlation_id="c-voice",
        style="официальное",
        avatar=CUSTOM_PHOTO_AVATAR_ID,
        voice="veo_photo_male_warm",
        description_raw="Петя любит роботов",
    )
    ctx = script_context_for_order(warm_photo)
    assert ctx["style"] == "warm"
    assert ctx["narrator_gender"] == "male"
    assert ctx["delivery_mood"] == "warm"
    assert "male" in ctx["delivery_voice"]

    playful = VideoOrder(
        user_id=1,
        correlation_id="c-mood",
        style="тёплое и душевное",
        avatar=DED_MOROZ_AVATAR_ID,
        voice="veo_mood_playful",
        description_raw="Петя любит роботов",
        occasion="день рождения",
        recipient="ребёнку",
    )
    ctx2 = script_context_for_order(playful)
    assert ctx2["style"] == "fun"
    assert ctx2["delivery_mood"] == "playful"
    fallback = AiService()._generate_fallback(playful, is_preview=False, narrator_gender="male")
    assert "смеяться" in fallback or "энергии" in fallback or "лучше" in fallback


def test_proxyapi_catalog_avatars_are_listed(monkeypatch):
    settings.video_provider = "proxyapi"
    video_assets_service.invalidate_cache()
    avatars, voices = video_assets_service.list_assets()
    ids = {item.id for item in avatars}
    assert {item.id for item in DEMO_AVATARS} <= ids
    assert voices


def test_4s_preview_and_stitched_2x8s_full_with_mocked_proxyapi(db_session, tmp_path):
    clip_bytes = _tiny_mp4_bytes(tmp_path)
    provider = _RecordingProxy(clip_bytes)
    settings.video_full_clip_count = 2
    settings.video_preview_duration_seconds = 4
    settings.video_full_clip_duration_seconds = 8
    settings.generation_retry_attempts = 0
    service = GenerationService(session_factory=TestingSessionLocal, provider=provider)
    _, order = _seed_order(db_session, telegram_user_id=920)
    avatar_id = ALINA_AVATAR_ID

    preview = service.start_job(
        order.id,
        "Привет, Анна! Поздравляю тебя!",
        kind="preview",
        avatar_id=avatar_id,
        voice_id="veo_mood_ceremonial",
    )
    preview_result = _wait_job(service, preview.job_id, timeout=8.0)
    assert preview_result is not None
    assert preview_result.status == "done"
    assert preview_result.result_url and preview_result.result_url.endswith(f"/api/videos/{preview.job_id}")
    assert len(provider.requests) == 1
    preview_req = provider.requests[0]
    assert preview_req.duration_seconds == 4
    assert "Привет, Анна! Поздравляю тебя!" in preview_req.text
    assert resolve_avatar_look(avatar_id).visual in preview_req.text
    assert "solemn ceremonial intonation" in preview_req.text
    assert preview_req.voice_id == "veo_mood_ceremonial"

    full_text = _greeting_full()
    full = service.start_job(order.id, full_text, kind="full", avatar_id=avatar_id)
    full_result = _wait_job(service, full.job_id, timeout=15.0)
    assert full_result is not None
    assert full_result.status == "done"
    assert full_result.result_url and full_result.result_url.endswith(f"/api/videos/{full.job_id}")
    assert len(provider.requests) == 3
    clip_reqs = provider.requests[1:]
    assert [req.duration_seconds for req in clip_reqs] == [8, 8]
    assert clip_reqs[0].text != clip_reqs[1].text
    look = resolve_avatar_look(avatar_id)
    for req in clip_reqs:
        assert look.visual in req.text
        assert look.setting in req.text
        assert "speaking clearly in Russian" in req.text
    assert "Привет, Анна" in clip_reqs[0].text
    stitched = Path(settings.video_storage_dir) / f"{full.job_id}.mp4"
    assert stitched.exists() and stitched.stat().st_size > 0
    leftover = list(Path(settings.video_storage_dir).glob(f"{full.job_id}.clip*.mp4"))
    assert leftover == []
    if clip_reqs[1].first_frame_jpeg:
        assert clip_reqs[1].first_frame_jpeg[:3] == b"\xff\xd8\xff"
        assert clip_reqs[0].first_frame_jpeg is None


def test_stitched_full_fails_honestly_if_second_clip_fails(db_session, tmp_path):
    clip_bytes = _tiny_mp4_bytes(tmp_path, color="blue")
    provider = _RecordingProxy(clip_bytes, fail_second=True)
    settings.video_full_clip_count = 2
    settings.generation_retry_attempts = 0
    service = GenerationService(session_factory=TestingSessionLocal, provider=provider)
    _, order = _seed_order(db_session, telegram_user_id=921)
    job = service.start_job(order.id, _greeting_full(), kind="full", avatar_id=IGOR_AVATAR_ID)
    result = _wait_job(service, job.job_id, timeout=8.0)
    assert result is not None
    assert result.status == "failed"
    assert result.result_url is None
    assert result.error
    assert "clip 2" in (result.error or "").lower() or "second clip failed" in (result.error or "")
    assert not (Path(settings.video_storage_dir) / f"{job.job_id}.mp4").exists()


def test_ffmpeg_stitch_joins_video_and_audio(tmp_path):
    if not FFMPEG:
        pytest.skip("ffmpeg is required")
    _tiny_mp4_bytes(tmp_path, "red")
    _tiny_mp4_bytes(tmp_path, "green")
    out = tmp_path / "out.mp4"
    stitch_mp4_clips([tmp_path / "red.mp4", tmp_path / "green.mp4"], out)
    assert out.exists() and out.stat().st_size > 0
    probe = subprocess.run(
        [FFMPEG, "-i", str(out)],
        check=False,
        capture_output=True,
        text=True,
    )
    combined = (probe.stdout or "") + (probe.stderr or "")
    assert "Audio" in combined
    assert "Video" in combined
