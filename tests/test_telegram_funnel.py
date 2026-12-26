import json
from pathlib import Path

import httpx
from sqlalchemy import select

from app.api import telegram as telegram_api
from app.config import settings
from app.models import GenerationJob, User, UserStateModel, VideoOrder
from app.services.generation import JobResult
from app.services.speech_split import split_hook_and_continuation
from app.services.telegram import TELEGRAM_VIDEO_CAPTION_LIMIT, send_video
from app.services.video_providers import provider_generates_native_audio
from app.services.video_storage import save_video_bytes
from app.state_machine import OrderStatus, UserState


HEADERS = {"X-Telegram-Bot-Api-Secret-Token": "replace_me"}


def _seed(db_session, telegram_user_id: int = 700, chat_id: int = 1700):
    user = User(telegram_user_id=telegram_user_id, first_name="Funnel", free_preview_count=0)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    order = VideoOrder(
        user_id=user.id,
        correlation_id=f"corr-{telegram_user_id}",
        status="draft",
        telegram_chat_id=chat_id,
        price_minor_units=49000,
        recipient="ребёнку",
        occasion="день рождения",
        style="тёплое и душевное",
        avatar="ded_moroz",
        voice="c458964dc4264b70a867b2ebcf36b51e",
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    state = UserStateModel(user_id=user.id, state=UserState.DESCRIPTION.value, order_id=order.id)
    db_session.add(state)
    db_session.commit()
    db_session.refresh(state)
    return user, order, state


def _message_payload(user: User, order: VideoOrder, text: str) -> dict:
    return {
        "message": {
            "chat": {"id": order.telegram_chat_id},
            "from": {
                "id": user.telegram_user_id,
                "username": "funnel",
                "first_name": user.first_name,
            },
            "text": text,
        }
    }


def _callback_payload(user: User, order: VideoOrder, data: str) -> dict:
    return {
        "callback_query": {
            "id": f"cb-{data}",
            "from": {
                "id": user.telegram_user_id,
                "username": "funnel",
                "first_name": user.first_name,
            },
            "message": {"chat": {"id": order.telegram_chat_id}},
            "data": data,
        }
    }


def _patch_telegram(monkeypatch, messages: list, videos: list | None = None, invoices: list | None = None):
    videos = videos if videos is not None else []
    invoices = invoices if invoices is not None else []

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        messages.append({"chat_id": chat_id, "text": text, **kwargs})

    async def fake_send_video(chat_id: int, **kwargs):
        videos.append({"chat_id": chat_id, **kwargs})
        return True

    async def fake_send_invoice(**kwargs):
        invoices.append(kwargs)

    async def fake_answer_callback(*args, **kwargs):
        return None

    monkeypatch.setattr(telegram_api, "send_message", fake_send_message)
    monkeypatch.setattr(telegram_api, "send_video", fake_send_video)
    monkeypatch.setattr(telegram_api, "send_invoice", fake_send_invoice)
    monkeypatch.setattr(telegram_api, "answer_callback_query", fake_answer_callback)
    return videos, invoices


def test_alembic_0006_revision_fits_postgres_version_num():
    text = Path("alembic/versions/0006_tg_preview_quota.py").read_text(encoding="utf-8")
    revision_line = next(line for line in text.splitlines() if line.startswith("revision ="))
    revision_id = revision_line.split("=", 1)[1].strip().strip("\"'")
    assert len(revision_id) <= 32
    assert revision_id == "0006_tg_preview_quota"


def test_provider_generates_native_audio_only_for_veo():
    settings.video_provider = "proxyapi"
    settings.video_generate_audio = True
    assert provider_generates_native_audio() is True
    settings.video_generate_audio = False
    assert provider_generates_native_audio() is False
    settings.video_provider = "heygen"
    settings.video_generate_audio = True
    assert provider_generates_native_audio() is False
    assert telegram_api.voice_selection_required() is True
    settings.video_provider = "proxyapi"
    assert telegram_api.voice_selection_required() is False
    kb = telegram_api.voice_step_keyboard()
    labels = [btn["text"] for row in kb["inline_keyboard"] for btn in row]
    assert any("Тёплый" in label for label in labels)
    assert any("Весёл" in label for label in labels)
    heygen_kb = telegram_api._kb_voice()
    heygen_labels = [btn["text"] for row in heygen_kb["inline_keyboard"] for btn in row]
    assert any("Надя" in label or "Андрей" in label for label in heygen_labels)


def test_send_video_uploads_local_mp4_as_multipart(tmp_path, monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "test-bot-token"
    video = tmp_path / "preview.mp4"
    video.write_bytes(b"fake-mp4-bytes")
    captured: list[dict] = []

    class _CaptureClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            captured.append({"url": url, **kwargs})
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"ok": True}, request=request)

    monkeypatch.setattr("app.services.telegram.httpx.AsyncClient", _CaptureClient)
    ok = None

    async def _run():
        return await send_video(
            42,
            video_path=video,
            video_url="http://localhost:8000/api/videos/job-1",
            caption="🎬 Видеопроба 4 сек",
        )

    import asyncio

    ok = asyncio.run(_run())
    assert ok is True
    assert captured
    call = captured[0]
    assert call["url"].endswith("/sendVideo")
    assert "files" in call
    assert "video" in call["files"]
    filename, handle, mime = call["files"]["video"]
    assert filename.endswith(".mp4")
    assert mime == "video/mp4"
    assert call["data"]["chat_id"] == "42"
    assert call["data"]["caption"] == "🎬 Видеопроба 4 сек"
    assert "json" not in call


def test_send_video_overflow_caption_goes_to_follow_up_message(tmp_path, monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "test-bot-token"
    video = tmp_path / "full.mp4"
    video.write_bytes(b"full-mp4")
    captured: list[dict] = []
    messages: list[dict] = []

    class _CaptureClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            captured.append({"url": url, **kwargs})
            request = httpx.Request("POST", url)
            return httpx.Response(200, json={"ok": True}, request=request)

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        messages.append({"chat_id": chat_id, "text": text, **kwargs})

    monkeypatch.setattr("app.services.telegram.httpx.AsyncClient", _CaptureClient)
    monkeypatch.setattr("app.services.telegram.send_message", fake_send_message)
    long_caption = "А" * (TELEGRAM_VIDEO_CAPTION_LIMIT + 40)
    markup = {"inline_keyboard": [[{"text": "pay", "callback_data": "adj:pay"}]]}

    import asyncio

    ok = asyncio.run(
        send_video(
            7,
            video_path=video,
            caption=long_caption,
            reply_markup=markup,
        )
    )
    assert ok is True
    assert captured
    assert "caption" not in captured[0].get("data", {})
    assert captured[0].get("data", {}).get("reply_markup") is None
    assert messages
    assert messages[0]["text"] == long_caption
    assert messages[0]["reply_markup"] == markup


def test_send_video_logs_and_falls_back_when_telegram_rejects_file(tmp_path, monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "test-bot-token"
    video = tmp_path / "bad.mp4"
    video.write_bytes(b"nope")
    messages: list[str] = []

    class _RejectClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            request = httpx.Request("POST", url)
            return httpx.Response(400, text="file is too small", request=request)

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        messages.append(text)

    monkeypatch.setattr("app.services.telegram.httpx.AsyncClient", _RejectClient)
    monkeypatch.setattr("app.services.telegram.send_message", fake_send_message)

    import asyncio

    ok = asyncio.run(
        send_video(
            9,
            video_path=video,
            video_url="http://localhost:8000/api/videos/x",
            caption="ok",
        )
    )
    assert ok is False
    assert messages
    assert "не принял файл" in messages[0]


def test_description_opens_full_script_review_before_video(client, db_session, monkeypatch):
    user, order, _state = _seed(db_session)
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = client.post(
        "/telegram/webhook",
        json=_message_payload(user, order, "Петя, 7 лет, любит роботов-трансформеров и лего"),
        headers=HEADERS,
    )
    assert response.status_code == 200
    db_session.expire_all()
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    refreshed = db_session.get(VideoOrder, order.id)
    assert state.state == UserState.SCRIPT_REVIEW.value
    assert refreshed.preview_job_id is None
    assert refreshed.description_final
    hook, continuation = split_hook_and_continuation(refreshed.description_final)
    assert refreshed.preview_text == hook
    assert continuation
    joined = "\n".join(item["text"] for item in messages)
    assert refreshed.description_final in joined
    assert "видео ещё не генерирую" in joined
    assert "Сделать видеопробу" in json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)


def test_script_edit_and_regenerate_before_preview(client, db_session, monkeypatch):
    user, order, state = _seed(db_session)
    state.state = UserState.SCRIPT_REVIEW.value
    order.description_final = (
        "Петя, ты собираешь трансформеров так, что им можно завидовать. "
        "С днём рождения — пусть роботы слушаются, а из лего растут целые миры!"
    )
    order.preview_text = "Петя, ты собираешь трансформеров так, что им можно завидовать."
    db_session.commit()
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    client.post("/telegram/webhook", json=_callback_payload(user, order, "scr:edit"), headers=HEADERS)
    assert any("полный текст" in item["text"].lower() or "правки" in item["text"].lower() for item in messages)

    replacement = (
        "Петя, мастер лего и роботов, сегодня твой праздник. "
        "Пусть каждый набор складывается с первого раза, а открытия не заканчиваются!"
    )
    client.post("/telegram/webhook", json=_message_payload(user, order, replacement), headers=HEADERS)
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    assert "мастер лего" in (refreshed.description_final or "")

    messages.clear()
    client.post("/telegram/webhook", json=_callback_payload(user, order, "scr:regen"), headers=HEADERS)
    db_session.expire_all()
    regenerated = db_session.get(VideoOrder, order.id)
    assert regenerated.description_final
    assert regenerated.preview_job_id is None
    assert any("Готовый текст поздравления" in item["text"] for item in messages)


def test_preview_button_starts_four_second_job_and_limit(client, db_session, monkeypatch):
    user, order, state = _seed(db_session)
    state.state = UserState.SCRIPT_REVIEW.value
    order.description_final = (
        "Петя, ты настоящий мастер трансформаций и чудес. "
        "Роботы слушаются твоих рук, а из лего ты собираешь целые миры. "
        "Пусть этот день подарит новые победы!"
    )
    order.preview_text = "Петя, ты настоящий мастер трансформаций и чудес."
    db_session.commit()
    messages: list[dict] = []
    videos: list[dict] = []
    _patch_telegram(monkeypatch, messages, videos)

    response = client.post(
        "/telegram/webhook",
        json=_callback_payload(user, order, "scr:preview"),
        headers=HEADERS,
    )
    assert response.status_code == 200
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    user = db_session.get(User, user.id)
    assert refreshed.preview_job_id
    assert refreshed.status == OrderStatus.PREVIEW_QUEUED.value
    assert user.free_preview_count == 1
    job = db_session.get(GenerationJob, refreshed.preview_job_id)
    assert job is not None
    assert job.kind == "preview"
    assert job.text == order.preview_text

    messages.clear()
    client.post("/telegram/webhook", json=_callback_payload(user, order, "scr:preview"), headers=HEADERS)
    joined = "\n".join(item["text"] for item in messages)
    assert "уже" in joined.lower()


def test_second_order_skips_free_video_and_offers_payment(client, db_session, monkeypatch):
    user, order, state = _seed(db_session)
    user.free_preview_count = 1
    state.state = UserState.SCRIPT_REVIEW.value
    order.description_final = (
        "Аня, спасибо что умеешь делать праздник из обычного вечера. "
        "Пусть рядом будут люди, которых ты любишь, и поводы улыбаться каждый день."
    )
    store_hook, _ = split_hook_and_continuation(order.description_final)
    order.preview_text = store_hook
    db_session.commit()
    messages: list[dict] = []
    invoices: list[dict] = []
    _patch_telegram(monkeypatch, messages, invoices=invoices)

    client.post("/telegram/webhook", json=_callback_payload(user, order, "scr:preview"), headers=HEADERS)
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    assert refreshed.preview_job_id is None
    joined = "\n".join(item["text"] for item in messages)
    assert "уже использована" in joined
    markup = json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    assert "Оплатить полный ролик" in markup
    assert "490 ₽" in markup

    client.post("/telegram/webhook", json=_callback_payload(user, order, "scr:pay"), headers=HEADERS)
    assert invoices
    assert invoices[-1]["amount"] == 49000


def test_preview_ready_sends_local_mp4_and_sales_copy(db_session, monkeypatch, tmp_path):
    user, order, _state = _seed(db_session)
    order.description_final = (
        "Петя, ты настоящий мастер трансформаций и чудес. "
        "Роботы-трансформеры слушаются твоих рук, а из лего ты собираешь целые миры."
    )
    hook, continuation = split_hook_and_continuation(order.description_final)
    order.preview_text = hook
    db_session.commit()
    path = save_video_bytes("preview-job-1", b"preview-mp4-bytes")
    job = JobResult(
        job_id="preview-job-1",
        order_id=order.id,
        kind="preview",
        status="done",
        result_url="http://localhost:8000/api/videos/preview-job-1",
        local_path=str(path),
    )
    messages: list[dict] = []
    videos: list[dict] = []
    _patch_telegram(monkeypatch, messages, videos)

    import asyncio

    asyncio.run(telegram_api._handle_generation_ready(order.telegram_chat_id, order, job, user, db_session, "preview"))
    assert videos
    assert Path(videos[0]["video_path"]) == path
    assert "4 сек" in (videos[0].get("caption") or "")
    sales = messages[-1]["text"]
    assert "В превью" in sales
    assert hook in sales
    assert "Откроется после оплаты" in sales
    assert continuation in sales
    assert "490 ₽" in json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    db_session.expire_all()
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    assert state.state == UserState.ADJUST_TEXT.value


def test_full_ready_uploads_local_mp4_via_send_video(db_session, monkeypatch):
    user, order, _state = _seed(db_session)
    path = save_video_bytes("full-job-1", b"full-mp4-bytes")
    job = JobResult(
        job_id="full-job-1",
        order_id=order.id,
        kind="full",
        status="done",
        result_url="http://localhost:8000/api/videos/full-job-1",
        local_path=str(path),
    )
    messages: list[dict] = []
    videos: list[dict] = []
    _patch_telegram(monkeypatch, messages, videos)

    import asyncio

    asyncio.run(telegram_api._handle_generation_ready(order.telegram_chat_id, order, job, user, db_session, "full"))
    assert videos
    assert Path(videos[0]["video_path"]) == path
    assert "готово" in (videos[0].get("caption") or "").lower()


def test_full_generation_uses_approved_script(db_session):
    user, order, _state = _seed(db_session)
    approved = (
        "Петя, ты настоящий мастер трансформаций и чудес. "
        "Роботы слушаются твоих рук, а из лего ты собираешь целые миры. "
        "С праздником — пусть открытия не заканчиваются!"
    )
    order.description_final = approved
    order.preview_text = "Петя, ты настоящий мастер трансформаций и чудес."
    db_session.commit()
    started: list[str] = []

    class _FakeJob:
        job_id = "full-approved"

    def fake_start_job(order_id, text, kind, **kwargs):
        started.append(text)
        assert kind == "full"
        return _FakeJob()

    original = telegram_api.generation_service.start_job
    telegram_api.generation_service.start_job = fake_start_job  # type: ignore[method-assign]
    try:
        telegram_api._launch_full(order, user.id, order.telegram_chat_id, db_session)
    finally:
        telegram_api.generation_service.start_job = original
    assert started == [approved]


def test_photo_intake_shows_veo_voice_mood_picker(client, db_session, monkeypatch):
    from app.services.demo_catalog import CUSTOM_PHOTO_AVATAR_ID
    from tests.test_seasonal_catalog_and_photo import _jpeg_bytes

    settings.video_provider = "proxyapi"
    settings.video_generate_audio = True
    user, order, state = _seed(db_session, telegram_user_id=701, chat_id=1701)
    state.state = UserState.PHOTO_WAIT.value
    order.avatar = CUSTOM_PHOTO_AVATAR_ID
    db_session.commit()

    async def fake_download_jpeg(file_id: str):
        return _jpeg_bytes(), "image/jpeg"

    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)
    monkeypatch.setattr(telegram_api, "download_telegram_file", fake_download_jpeg)
    payload = {
        "message": {
            "chat": {"id": order.telegram_chat_id},
            "from": {"id": user.telegram_user_id, "username": "funnel", "first_name": "Funnel"},
            "photo": [{"file_id": "tg-photo-2", "width": 640, "file_size": 1200}],
        }
    }
    response = client.post("/telegram/webhook", json=payload, headers=HEADERS)
    assert response.status_code == 200
    db_session.expire_all()
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    assert state.state == UserState.VOICE.value
    last = messages[-1]
    assert "голосом" in last["text"].lower()
    dumped = json.dumps(last.get("reply_markup"), ensure_ascii=False)
    assert "Мужской тёплый" in dumped
    assert "Женский тёплый" in dumped
    assert "Весёл" in dumped


def test_veo_character_mood_callback_persists_on_order(client, db_session, monkeypatch):
    settings.video_provider = "proxyapi"
    settings.video_generate_audio = True
    user, order, state = _seed(db_session, telegram_user_id=702, chat_id=1702)
    state.state = UserState.VOICE.value
    db_session.commit()
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = client.post(
        "/telegram/webhook",
        json=_callback_payload(user, order, "vm:playful"),
        headers=HEADERS,
    )
    assert response.status_code == 200
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    assert refreshed.voice == "veo_mood_playful"
    assert state.state == UserState.DESCRIPTION.value
    assert "Весёл" in messages[-1]["text"]


def test_veo_photo_voice_callback_persists_on_order(client, db_session, monkeypatch):
    from app.services.demo_catalog import CUSTOM_PHOTO_AVATAR_ID

    settings.video_provider = "proxyapi"
    settings.video_generate_audio = True
    user, order, state = _seed(db_session, telegram_user_id=703, chat_id=1703)
    state.state = UserState.VOICE.value
    order.avatar = CUSTOM_PHOTO_AVATAR_ID
    db_session.commit()
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = client.post(
        "/telegram/webhook",
        json=_callback_payload(user, order, "vv:male_warm"),
        headers=HEADERS,
    )
    assert response.status_code == 200
    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    assert refreshed.voice == "veo_photo_male_warm"
    assert "Мужской" in messages[-1]["text"]
