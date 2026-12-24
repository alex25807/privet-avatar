import time

from sqlalchemy import select

from app.models import User, UserStateModel, VideoOrder
from app.services.generation import generation_service
from app.state_machine import UserState


def _seed_order(db_session):
    user = User(telegram_user_id=500, first_name="Test")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    order = VideoOrder(user_id=user.id, correlation_id="corr-seed", status="draft", telegram_chat_id=1001)
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    state = UserStateModel(user_id=user.id, state=UserState.RECIPIENT.value, order_id=order.id)
    db_session.add(state)
    db_session.commit()
    return user, order


def test_internal_preview_contract(client, db_session):
    _, order = _seed_order(db_session)
    response = client.post("/internal/video/preview", json={"order_id": order.id, "text": "hello"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued"
    assert "job_id" in body


def test_internal_full_contract(client, db_session):
    _, order = _seed_order(db_session)
    response = client.post("/internal/video/full", json={"order_id": order.id, "text": "hello"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued"
    assert "job_id" in body


def test_internal_order_status_update(client, db_session):
    _, order = _seed_order(db_session)
    response = client.post(
        f"/internal/orders/{order.id}/status",
        json={"kind": "full", "status": "done", "result_url": "https://cdn/full.mp4"},
    )
    assert response.status_code == 200
    assert response.json()["full_url"] == "https://cdn/full.mp4"


def test_generation_retry_to_failed(db_session):
    _, order = _seed_order(db_session)
    job = generation_service.start_job(order_id=order.id, text="__fail__", kind="preview")
    time.sleep(0.4)
    result = generation_service.get_job(job.job_id)
    assert result is not None
    assert result.status == "failed"
    assert result.result_url is None


def test_create_order_uses_unified_price(client, db_session):
    response = client.post("/api/orders")
    assert response.status_code == 200
    order_id = response.json()["order_id"]
    db_session.expire_all()
    order = db_session.get(VideoOrder, order_id)
    assert order is not None
    assert order.price_minor_units == 49000


def test_webhook_start_flow(client, monkeypatch):
    calls = {"messages": 0}

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        calls["messages"] += 1

    monkeypatch.setattr("app.api.telegram.send_message", fake_send_message)

    payload = {
        "message": {
            "chat": {"id": 1001},
            "from": {"id": 500, "username": "test", "first_name": "Test"},
            "text": "/start",
        }
    }
    response = client.post("/telegram/webhook", json=payload, headers={"X-Telegram-Bot-Api-Secret-Token": "replace_me"})
    assert response.status_code == 200
    assert calls["messages"] == 1


def test_webhook_payment_choice(client, db_session, monkeypatch):
    user, order = _seed_order(db_session)
    state = db_session.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
    state.state = UserState.ADJUST_TEXT.value
    db_session.commit()

    calls = {"invoice": 0}

    async def fake_send_invoice(**kwargs):
        calls["invoice"] += 1

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        return None

    monkeypatch.setattr("app.api.telegram.send_invoice", fake_send_invoice)
    monkeypatch.setattr("app.api.telegram.send_message", fake_send_message)

    payload = {
        "message": {
            "chat": {"id": order.telegram_chat_id},
            "from": {"id": 500, "username": "test", "first_name": "Test"},
            "text": "оплатить",
        }
    }
    response = client.post("/telegram/webhook", json=payload, headers={"X-Telegram-Bot-Api-Secret-Token": "replace_me"})
    assert response.status_code == 200
    assert calls["invoice"] == 1


def test_successful_payment_idempotent(client, db_session, monkeypatch):
    _, order = _seed_order(db_session)
    order.status = "payment_wait"
    db_session.commit()

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        return None

    monkeypatch.setattr("app.api.telegram.send_message", fake_send_message)

    payload = {
        "message": {
            "chat": {"id": order.telegram_chat_id},
            "from": {"id": 500, "username": "test", "first_name": "Test"},
            "successful_payment": {"telegram_payment_charge_id": "charge-1"},
        }
    }

    first = client.post("/telegram/webhook", json=payload, headers={"X-Telegram-Bot-Api-Secret-Token": "replace_me"})
    second = client.post("/telegram/webhook", json=payload, headers={"X-Telegram-Bot-Api-Secret-Token": "replace_me"})
    assert first.status_code == 200
    assert second.status_code == 200

    db_session.expire_all()
    refreshed = db_session.get(VideoOrder, order.id)
    assert refreshed.payment_event_idempotency == "charge-1"
