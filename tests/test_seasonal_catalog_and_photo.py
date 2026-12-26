import io
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import create_engine, inspect, text
from alembic import command
from alembic.config import Config

from app.config import settings
from app.models import VideoOrder
from app.services.demo_catalog import (
    ALINA_AVATAR_ID,
    CUSTOM_PHOTO_AVATAR_ID,
    DED_MOROZ_AVATAR_ID,
    DEMO_AVATARS,
    FESTIVE_CAT_AVATAR_ID,
    IGOR_AVATAR_ID,
    MILA_AVATAR_ID,
    SNEGUROCHKA_AVATAR_ID,
    SOLEMN_HOST_AVATAR_ID,
    SPRING_MUSE_AVATAR_ID,
    character_avatars,
    is_custom_photo_avatar,
)
from app.services.photo_upload import (
    MAX_UPLOAD_BYTES,
    PhotoUploadError,
    normalize_photo_jpeg,
    save_order_photo,
    sniff_image_format,
    validate_photo_bytes,
)
from app.services.telegram import extract_photo_file_id
from app.services.veo_prompt import (
    build_photo_animation_prompt,
    build_veo_speech_prompt,
    first_frame_images_payload,
    jpeg_data_uri,
    resolve_avatar_look,
)
from app.services.video_assets import video_assets_service
from app.services.video_providers.base import VideoRequest
from app.services.video_providers.proxyapi import ProxyApiVideoProvider
from app.services.video_stitch import extract_last_frame_jpeg
from app.state_machine import UserState
from tests.test_api_and_payments import _seed_order as _seed_api_order
from tests.test_state_machine import _seed as _seed_state
from tests.test_veo_production import _tiny_mp4_bytes


def _jpeg_bytes(size: tuple[int, int] = (64, 48), color=(180, 40, 40)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), (20, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


def test_seasonal_catalog_order_and_legacy_ids():
    ids = [avatar.id for avatar in DEMO_AVATARS]
    assert ids[:3] == [DED_MOROZ_AVATAR_ID, SNEGUROCHKA_AVATAR_ID, FESTIVE_CAT_AVATAR_ID]
    assert SOLEMN_HOST_AVATAR_ID in ids
    assert SPRING_MUSE_AVATAR_ID in ids
    assert ids.index(DED_MOROZ_AVATAR_ID) < ids.index(ALINA_AVATAR_ID)
    assert ALINA_AVATAR_ID in ids
    assert IGOR_AVATAR_ID in ids
    assert MILA_AVATAR_ID in ids
    assert CUSTOM_PHOTO_AVATAR_ID in ids
    assert DEMO_AVATARS[-1].is_custom_photo
    names = {avatar.name for avatar in DEMO_AVATARS}
    assert {"Дед Мороз", "Снегурочка", "Праздничный кот", "Торжественный ведущий", "Весенняя муза", "Своё фото"} <= names
    for avatar in character_avatars():
        assert avatar.description
        assert avatar.tags
        assert avatar.emoji


def test_proxyapi_lists_seasonal_and_custom_photo():
    settings.video_provider = "proxyapi"
    video_assets_service.invalidate_cache()
    avatars, _voices = video_assets_service.list_assets()
    ids = [item.id for item in avatars]
    assert ids[:3] == [DED_MOROZ_AVATAR_ID, SNEGUROCHKA_AVATAR_ID, FESTIVE_CAT_AVATAR_ID]
    custom = next(item for item in avatars if item.id == CUSTOM_PHOTO_AVATAR_ID)
    assert custom.is_custom_photo
    assert custom.name == "Своё фото"
    assert ALINA_AVATAR_ID in ids


def test_seasonal_veo_prompts_are_distinct_and_russian():
    speech = "С Новым годом, Анна! Желаю тепла и света."
    looks = {avatar.id: resolve_avatar_look(avatar.id) for avatar in character_avatars()}
    visuals = {look.visual for look in looks.values()}
    assert len(visuals) == len(character_avatars())
    ded = build_veo_speech_prompt(speech, DED_MOROZ_AVATAR_ID)
    snegurochka = build_veo_speech_prompt(speech, SNEGUROCHKA_AVATAR_ID)
    cat = build_veo_speech_prompt(speech, FESTIVE_CAT_AVATAR_ID)
    host = build_veo_speech_prompt(speech, SOLEMN_HOST_AVATAR_ID)
    muse = build_veo_speech_prompt(speech, SPRING_MUSE_AVATAR_ID)
    assert "Grandfather Frost" in ded or "Ded Moroz" in ded
    assert "crimson" in ded
    assert "Snow Maiden" in snegurochka or "Snegurochka" in snegurochka
    assert "ginger tabby cat" in cat
    assert "New Year party hat" in cat
    assert "navy suit" in host
    assert "peonies" in muse or "spring conservatory" in muse
    for prompt in (ded, snegurochka, cat, host, muse):
        assert speech in prompt
        assert "speaking clearly in Russian" in prompt


def test_photo_animation_prompt_keeps_identity_and_russian_speech():
    speech = "Любимая, с праздником тебя!"
    prompt = build_photo_animation_prompt(speech, clip_index=1, clip_count=2)
    assert "image-to-video" in prompt
    assert "first-frame photograph" in prompt
    assert speech in prompt
    assert "conversational Russian" in prompt
    assert "Continue the greeting" in prompt
    assert is_custom_photo_avatar(CUSTOM_PHOTO_AVATAR_ID)
    assert not is_custom_photo_avatar(ALINA_AVATAR_ID)
    via_builder = build_veo_speech_prompt(speech, CUSTOM_PHOTO_AVATAR_ID)
    assert "image-to-video" in via_builder


def test_photo_validation_accepts_jpeg_png_rejects_garbage():
    jpeg = _jpeg_bytes()
    png = _png_bytes()
    assert sniff_image_format(jpeg) == "JPEG"
    assert sniff_image_format(png) == "PNG"
    assert validate_photo_bytes(jpeg, "image/jpeg") == "JPEG"
    normalized = normalize_photo_jpeg(png, "image/png")
    assert normalized[:3] == b"\xff\xd8\xff"
    huge = Image.new("RGB", (2000, 1600), (10, 10, 10))
    buf = io.BytesIO()
    huge.save(buf, format="JPEG", quality=85)
    resized = normalize_photo_jpeg(buf.getvalue(), "image/jpeg")
    out = Image.open(io.BytesIO(resized))
    assert max(out.size) <= 1280
    with pytest.raises(PhotoUploadError):
        validate_photo_bytes(b"not-an-image")
    with pytest.raises(PhotoUploadError):
        validate_photo_bytes(b"x" * (MAX_UPLOAD_BYTES + 1), "image/jpeg")


def test_save_order_photo_lives_under_storage_uploads(tmp_path):
    dest = save_order_photo(42, _jpeg_bytes((90, 60)))
    assert dest.exists()
    assert dest.parent.name == "uploads"
    assert dest.read_bytes()[:3] == b"\xff\xd8\xff"
    assert str(tmp_path) in str(dest) or dest.is_file()


def test_web_photo_upload_endpoint_and_preview_requires_photo(client, db_session):
    created = client.post("/api/orders")
    order_id = created.json()["order_id"]
    client.patch(f"/api/orders/{order_id}", json={"avatar": CUSTOM_PHOTO_AVATAR_ID})
    denied = client.post(f"/api/orders/{order_id}/preview")
    assert denied.status_code == 400
    assert denied.json()["detail"] == "photo_required"

    response = client.post(
        f"/api/orders/{order_id}/photo",
        files={"file": ("face.jpg", _jpeg_bytes((320, 240)), "image/jpeg")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert f"/api/orders/{order_id}/photo" in body["photo_url"]

    fetched = client.get(f"/api/orders/{order_id}/photo")
    assert fetched.status_code == 200
    assert fetched.headers["content-type"].startswith("image/jpeg")
    assert fetched.content[:3] == b"\xff\xd8\xff"

    db_session.expire_all()
    order = db_session.get(VideoOrder, order_id)
    assert order is not None
    assert order.photo_path
    assert Path(order.photo_path).is_file()

    bad = client.post(
        f"/api/orders/{order_id}/photo",
        files={"file": ("note.txt", b"hello", "text/plain")},
    )
    assert bad.status_code == 400


def test_telegram_extract_photo_file_id_picks_largest():
    message = {
        "photo": [
            {"file_id": "small", "width": 90, "file_size": 100},
            {"file_id": "large", "width": 1280, "file_size": 9000},
        ]
    }
    assert extract_photo_file_id(message) == "large"
    assert extract_photo_file_id({"document": {"file_id": "doc-img", "mime_type": "image/png"}}) == "doc-img"
    assert extract_photo_file_id({"text": "hi"}) is None


def test_telegram_photo_intake_saves_normalized_jpeg(client, db_session, monkeypatch):
    from app.api import telegram as telegram_api
    from app.services.demo_catalog import CUSTOM_PHOTO_AVATAR_ID as CUSTOM_ID
    from app.models import UserStateModel

    user, order = _seed_api_order(db_session)
    state = db_session.query(UserStateModel).filter_by(user_id=user.id).one()
    state.state = UserState.PHOTO_WAIT.value
    order.avatar = CUSTOM_ID
    db_session.commit()

    async def fake_download(file_id: str):
        assert file_id == "tg-photo-1"
        return _png_bytes(), "image/png"

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        return None

    monkeypatch.setattr(telegram_api, "download_telegram_file", fake_download)
    monkeypatch.setattr(telegram_api, "send_message", fake_send_message)

    payload = {
        "message": {
            "chat": {"id": order.telegram_chat_id},
            "from": {"id": 500, "username": "test", "first_name": "Test"},
            "photo": [{"file_id": "tg-photo-1", "width": 640, "file_size": 1200}],
        }
    }
    response = client.post(
        "/telegram/webhook",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "replace_me"},
    )
    assert response.status_code == 200
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    assert refreshed.photo_path
    assert Path(refreshed.photo_path).read_bytes()[:3] == b"\xff\xd8\xff"
    state = db_session.query(UserStateModel).filter_by(user_id=user.id).one()
    assert state.state == UserState.VOICE.value


def test_custom_photo_text_choice_goes_to_photo_wait(db_session):
    from app.api.telegram import _transition_text_input

    _, order, state = _seed_state(db_session)
    state.state = UserState.AVATAR.value
    custom_idx = next(i for i, avatar in enumerate(DEMO_AVATARS, 1) if avatar.is_custom_photo)
    next_state, reply = _transition_text_input(order, state, str(custom_idx))
    assert next_state == UserState.PHOTO_WAIT
    assert order.avatar == CUSTOM_PHOTO_AVATAR_ID
    assert "фото" in reply.lower()


def test_proxyapi_frame_images_payload_uses_data_uri():
    settings.proxyapi_api_key = "proxy-test-key"
    jpeg = _jpeg_bytes()
    posted: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        posted.append(__import__("json").loads(request.content.decode()))
        return httpx.Response(200, json={"id": "job-frame", "status": "pending"})

    provider = ProxyApiVideoProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    provider.submit(
        VideoRequest(
            text="Привет",
            kind="preview",
            duration_seconds=4,
            first_frame_jpeg=jpeg,
        )
    )
    assert posted
    frames = posted[0]["frame_images"]
    assert frames[0]["type"] == "image_url"
    assert frames[0]["frame_type"] == "first_frame"
    url = frames[0]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    assert jpeg_data_uri(jpeg) == url
    assert first_frame_images_payload(jpeg) == frames


def test_extract_last_frame_jpeg_returns_jpeg_or_none(tmp_path):
    missing = extract_last_frame_jpeg(tmp_path / "nope.mp4")
    assert missing is None
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(_tiny_mp4_bytes(tmp_path, color="red"))
    frame = extract_last_frame_jpeg(clip)
    if frame is None:
        pytest.skip("ffmpeg could not extract a JPEG frame in this environment")
    assert frame[:3] == b"\xff\xd8\xff"


def test_alembic_0005_adds_photo_path_on_sqlite(tmp_path, monkeypatch):
    db_file = tmp_path / "alembic.sqlite"
    url = f"sqlite:///{db_file}"
    monkeypatch.setattr(settings, "database_url", url)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    columns = {col["name"] for col in inspect(engine).get_columns("video_orders")}
    assert "photo_path" in columns
    with engine.connect() as conn:
        conn.execute(text("INSERT INTO users (telegram_user_id, created_at, updated_at) VALUES (1, datetime('now'), datetime('now'))"))
        conn.execute(
            text(
                "INSERT INTO video_orders (user_id, correlation_id, status, price_minor_units, created_at, updated_at, photo_path) "
                "VALUES (1, 'c', 'draft', 49000, datetime('now'), datetime('now'), '/data/videos/uploads/1.jpg')"
            )
        )
        conn.commit()
        value = conn.execute(text("SELECT photo_path FROM video_orders")).scalar_one()
        assert value.endswith("1.jpg")
    user_columns = {col["name"] for col in inspect(engine).get_columns("users")}
    assert "free_preview_count" in user_columns
    command.downgrade(cfg, "0004_generation_jobs_and_price")
    columns_after = {col["name"] for col in inspect(engine).get_columns("video_orders")}
    assert "photo_path" not in columns_after
    user_columns_after = {col["name"] for col in inspect(engine).get_columns("users")}
    assert "free_preview_count" not in user_columns_after
