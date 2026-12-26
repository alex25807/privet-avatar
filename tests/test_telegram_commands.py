import asyncio
import json

import httpx
from sqlalchemy import func, select

from app.api import telegram as telegram_api
from app.config import settings
from app.main import app
from app.models import User, UserStateModel, VideoOrder
from app.services.telegram import BOT_COMMANDS, register_bot_menu
from app.state_machine import OrderStatus, UserState
from fastapi.testclient import TestClient


HEADERS = {"X-Telegram-Bot-Api-Secret-Token": "replace_me"}


def _seed(db_session, telegram_user_id: int = 800, chat_id: int = 1800, *, state: str | None = None):
    user = User(telegram_user_id=telegram_user_id, first_name="Menu", free_preview_count=0)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    order = VideoOrder(
        user_id=user.id,
        correlation_id=f"corr-menu-{telegram_user_id}",
        status="draft",
        telegram_chat_id=chat_id,
        price_minor_units=49000,
        recipient="другу",
        occasion="день рождения",
        style="тёплое и душевное",
        avatar="ded_moroz",
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    state_model = UserStateModel(
        user_id=user.id,
        state=state or UserState.DESCRIPTION.value,
        order_id=order.id,
    )
    db_session.add(state_model)
    db_session.commit()
    db_session.refresh(state_model)
    return user, order, state_model


def _message_payload(telegram_user_id: int, chat_id: int, text: str, first_name: str = "Menu") -> dict:
    return {
        "message": {
            "chat": {"id": chat_id},
            "from": {
                "id": telegram_user_id,
                "username": "menu",
                "first_name": first_name,
            },
            "text": text,
        }
    }


def _patch_telegram(monkeypatch, messages: list):
    async def fake_send_message(chat_id: int, text: str, **kwargs):
        messages.append({"chat_id": chat_id, "text": text, **kwargs})

    async def fake_answer_callback(*args, **kwargs):
        return None

    monkeypatch.setattr(telegram_api, "send_message", fake_send_message)
    monkeypatch.setattr(telegram_api, "answer_callback_query", fake_answer_callback)


def _post(client, telegram_user_id: int, chat_id: int, text: str, first_name: str = "Menu"):
    return client.post(
        "/telegram/webhook",
        json=_message_payload(telegram_user_id, chat_id, text, first_name=first_name),
        headers=HEADERS,
    )


def test_parse_bot_command_normalizes_suffix_and_case():
    assert telegram_api.parse_bot_command("/start") == "start"
    assert telegram_api.parse_bot_command("  /START  ") == "start"
    assert telegram_api.parse_bot_command("/start@PrivetAvatarBot") == "start"
    assert telegram_api.parse_bot_command("/HELP@PrivetAvatarBot please") == "help"
    assert telegram_api.parse_bot_command("/Price") == "price"
    assert telegram_api.parse_bot_command("/new@bot payload") == "new"
    assert telegram_api.parse_bot_command("заново") is None
    assert telegram_api.parse_bot_command("") is None
    assert telegram_api.parse_bot_command("/@Bot") is None


def test_command_new_resets_session_and_starts_greeting(client, db_session, monkeypatch):
    user, order, _state = _seed(db_session)
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, user.telegram_user_id, order.telegram_chat_id, "/new")
    assert response.status_code == 200

    db_session.expire_all()
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    orders = db_session.execute(
        select(VideoOrder).where(VideoOrder.user_id == user.id).order_by(VideoOrder.id)
    ).scalars().all()
    assert len(orders) == 2
    assert orders[0].id == order.id
    assert state.state == UserState.RECIPIENT.value
    assert state.order_id == orders[1].id
    assert messages
    assert "ПриветАватар" in messages[-1]["text"]
    dumped = json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    assert "Другу" in dumped or "другу" in dumped.lower()


def test_command_status_no_orders_invites_start(client, db_session, monkeypatch):
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, 801, 1801, "/status")
    assert response.status_code == 200
    db_session.expire_all()
    count = db_session.execute(select(func.count()).select_from(VideoOrder)).scalar_one()
    assert count == 0
    joined = "\n".join(item["text"] for item in messages)
    assert "/start" in joined
    assert "нет" in joined.lower()
    dumped = json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    assert "Создать видеопоздравление" in dumped


def test_command_status_existing_draft_order(client, db_session, monkeypatch):
    user, order, _state = _seed(db_session, telegram_user_id=802, chat_id=1802)
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, user.telegram_user_id, order.telegram_chat_id, "/status")
    assert response.status_code == 200
    db_session.expire_all()
    count = db_session.execute(
        select(func.count()).select_from(VideoOrder).where(VideoOrder.user_id == user.id)
    ).scalar_one()
    assert count == 1
    joined = "\n".join(item["text"] for item in messages)
    assert "черновик" in joined.lower() or "собирается" in joined.lower()


def test_command_status_preview_ready_offers_payment(client, db_session, monkeypatch):
    user, order, state = _seed(db_session, telegram_user_id=803, chat_id=1803)
    order.status = OrderStatus.PREVIEW_DONE.value
    state.state = UserState.ADJUST_TEXT.value
    db_session.commit()
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, user.telegram_user_id, order.telegram_chat_id, "/status")
    assert response.status_code == 200
    joined = "\n".join(item["text"] for item in messages)
    assert "видеопроба" in joined.lower()
    dumped = json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    assert "полный ролик" in dumped.lower()
    assert "adj:pay" in dumped
    assert "490 ₽" in dumped


def test_command_status_full_ready_offers_new(client, db_session, monkeypatch):
    user, order, state = _seed(db_session, telegram_user_id=804, chat_id=1804)
    order.status = OrderStatus.FULL_DONE.value
    state.state = UserState.END.value
    db_session.commit()
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, user.telegram_user_id, order.telegram_chat_id, "/status")
    assert response.status_code == 200
    joined = "\n".join(item["text"] for item in messages)
    assert "готово" in joined.lower()
    dumped = json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    assert "новое поздравление" in dumped.lower()


def test_command_status_generating_full_video(client, db_session, monkeypatch):
    user, order, state = _seed(db_session, telegram_user_id=805, chat_id=1805)
    order.status = OrderStatus.FULL_QUEUED.value
    state.state = UserState.FULL_WAIT.value
    db_session.commit()
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, user.telegram_user_id, order.telegram_chat_id, "/status")
    assert response.status_code == 200
    joined = "\n".join(item["text"] for item in messages)
    assert "генерир" in joined.lower() or "полный" in joined.lower()


def test_command_price_uses_configured_amount_and_inclusions(client, db_session, monkeypatch):
    settings.order_price_minor_units = 99000
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, 806, 1806, "/price")
    assert response.status_code == 200
    text = messages[-1]["text"]
    assert "990 ₽" in text
    assert "бесплатный полный сценарий на 16 секунд" in text
    assert "1 бесплатная 4-секундная видеопроба персонажа" in text
    assert "финальный 16-секундный HD-ролик со звуком и персональным текстом" in text
    assert "1–3 минуты" in text
    dumped = json.dumps(messages[-1].get("reply_markup"), ensure_ascii=False)
    assert "Создать видеопоздравление" in dumped
    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(VideoOrder)).scalar_one() == 0


def test_command_help_lists_steps_and_other_commands(client, monkeypatch):
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, 807, 1807, "/help")
    assert response.status_code == 200
    text = messages[-1]["text"]
    assert "персонажа" in text.lower() or "фото" in text.lower()
    assert "настроение" in text.lower() or "голос" in text.lower()
    assert "2–3 факта" in text or "2-3 факта" in text
    assert "4-секундн" in text
    assert "16-секундн" in text
    assert "/new" in text
    assert "/status" in text
    assert "/price" in text


def test_command_at_bot_username_and_mixed_case(client, db_session, monkeypatch):
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    start = _post(client, 808, 1808, "/start@PrivetAvatarBot")
    assert start.status_code == 200
    assert any("ПриветАватар" in item["text"] for item in messages)

    messages.clear()
    help_resp = _post(client, 808, 1808, "/HELP@PrivetAvatarBot")
    assert help_resp.status_code == 200
    assert any("/new" in item["text"] for item in messages)

    messages.clear()
    price_resp = _post(client, 808, 1808, "/Price")
    assert price_resp.status_code == 200
    assert any("₽" in item["text"] for item in messages)


def test_start_with_in_progress_order_offers_resume(client, db_session, monkeypatch):
    user, order, _state = _seed(db_session, telegram_user_id=809, chat_id=1809)
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)

    response = _post(client, user.telegram_user_id, order.telegram_chat_id, "/start")
    assert response.status_code == 200
    joined = "\n".join(item["text"] for item in messages)
    assert "незавершённый" in joined.lower()
    assert "/new" in joined
    db_session.expire_all()
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    assert state.state == UserState.DESCRIPTION.value
    assert state.order_id == order.id


def test_menu_start_callback_begins_greeting(client, monkeypatch):
    messages: list[dict] = []
    _patch_telegram(monkeypatch, messages)
    payload = {
        "callback_query": {
            "id": "cb-menu-start",
            "from": {"id": 810, "username": "menu", "first_name": "Menu"},
            "message": {"chat": {"id": 1810}},
            "data": "menu:start",
        }
    }
    response = client.post("/telegram/webhook", json=payload, headers=HEADERS)
    assert response.status_code == 200
    assert any("ПриветАватар" in item["text"] for item in messages)


class _CaptureClient:
    def __init__(self, captured: list, fail_method: str | None = None, raise_error: bool = False):
        self._captured = captured
        self._fail_method = fail_method
        self._raise_error = raise_error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, **kwargs):
        self._captured.append({"url": url, **kwargs})
        if self._raise_error:
            raise httpx.ConnectError("telegram unreachable")
        method = url.rsplit("/", 1)[-1]
        request = httpx.Request("POST", url)
        if self._fail_method and method == self._fail_method:
            return httpx.Response(400, text="boom", request=request)
        return httpx.Response(200, json={"ok": True}, request=request)


def _install_telegram_client(monkeypatch, captured: list, fail_method: str | None = None, raise_error: bool = False):
    def factory(*args, **kwargs):
        return _CaptureClient(captured, fail_method=fail_method, raise_error=raise_error)

    monkeypatch.setattr("app.services.telegram.httpx.AsyncClient", factory)


def test_register_bot_menu_posts_set_my_commands_and_menu_button(monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "test-bot-token"
    captured: list[dict] = []
    _install_telegram_client(monkeypatch, captured)

    asyncio.run(register_bot_menu())

    methods = [item["url"].rsplit("/", 1)[-1] for item in captured]
    assert methods == ["setMyCommands", "setChatMenuButton"]
    assert captured[0]["json"]["commands"] == BOT_COMMANDS
    assert captured[0]["json"]["commands"][0] == {
        "command": "start",
        "description": "Создать видеопоздравление",
    }
    assert captured[1]["json"] == {"menu_button": {"type": "commands"}}


def test_register_bot_menu_logs_and_continues_when_set_my_commands_fails(monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "test-bot-token"
    captured: list[dict] = []
    warnings: list[str] = []
    _install_telegram_client(monkeypatch, captured, fail_method="setMyCommands")
    monkeypatch.setattr(
        "app.services.telegram.logger.warning",
        lambda msg, *args, **kwargs: warnings.append(str(msg)),
    )

    asyncio.run(register_bot_menu())

    methods = [item["url"].rsplit("/", 1)[-1] for item in captured]
    assert methods == ["setMyCommands", "setChatMenuButton"]
    assert any("set_my_commands" in message for message in warnings)


def test_register_bot_menu_logs_and_does_not_raise_on_network_error(monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "test-bot-token"
    captured: list[dict] = []
    warnings: list[str] = []
    _install_telegram_client(monkeypatch, captured, raise_error=True)
    monkeypatch.setattr(
        "app.services.telegram.logger.warning",
        lambda msg, *args, **kwargs: warnings.append(str(msg)),
    )

    asyncio.run(register_bot_menu())
    assert captured
    assert any("failed" in message or "error" in message for message in warnings)


def test_register_bot_menu_skipped_in_stub_mode(monkeypatch):
    settings.telegram_stub_mode = True
    settings.telegram_bot_token = "real-token"
    captured: list[dict] = []
    _install_telegram_client(monkeypatch, captured)
    asyncio.run(register_bot_menu())
    assert captured == []


def test_register_bot_menu_skipped_without_real_token(monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "replace_me"
    captured: list[dict] = []
    _install_telegram_client(monkeypatch, captured)
    asyncio.run(register_bot_menu())
    assert captured == []


def test_lifespan_registers_bot_menu_when_token_configured(monkeypatch):
    settings.telegram_stub_mode = False
    settings.telegram_bot_token = "real-token"
    called: list[str] = []

    async def fake_register():
        called.append("register")

    async def fake_poller():
        await asyncio.Event().wait()

    monkeypatch.setattr("app.main.register_bot_menu", fake_register)
    monkeypatch.setattr("app.main.run_poller", fake_poller)
    with TestClient(app):
        pass
    assert called == ["register"]
