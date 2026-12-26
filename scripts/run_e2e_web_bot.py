from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import Base, get_db
from app.main import app
from app.models import User, UserStateModel, VideoOrder
from app.state_machine import UserState


def main() -> int:
    engine = create_engine("sqlite:///./e2e_test.db", connect_args={"check_same_thread": False})
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    settings.video_provider = "mock"
    settings.ai_provider = "mock"

    def override_get_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    async def fake_send_message(chat_id: int, text: str, **kwargs):
        return None

    async def fake_send_video(chat_id: int, **kwargs):
        return True

    async def fake_send_invoice(chat_id: int, payload: str, title: str, description: str, amount: int):
        return None

    async def fake_answer_pre_checkout_query(pre_checkout_query_id: str, ok: bool, error_message: str | None = None):
        return None

    # Monkeypatch service functions directly on module import path
    import app.api.telegram as tg_api

    tg_api.send_message = fake_send_message
    tg_api.send_video = fake_send_video
    tg_api.send_invoice = fake_send_invoice
    tg_api.answer_pre_checkout_query = fake_answer_pre_checkout_query

    client = TestClient(app)

    # Web flow
    order_id = client.post("/api/orders").json()["order_id"]
    client.patch(
        f"/api/orders/{order_id}",
        json={
            "recipient": "Коллега",
            "occasion": "День рождения",
            "style": "Тепло и трогательно",
            "avatar": "avatar_casual_host",
            "voice": "voice_ru_m_1",
            "description": "Андрей, отличный коллега, любит технологичные штуки",
        },
    )
    client.post(f"/api/orders/{order_id}/preview")
    web_status = client.get(f"/api/orders/{order_id}/status").json()
    if web_status["preview_status"] not in {"done", "processing", "queued"}:
        print("E2E WEB FAILED: preview status invalid")
        return 2

    client.post(f"/api/orders/{order_id}/payment")
    pay_status = client.get(f"/api/orders/{order_id}/payment/status").json()
    if not pay_status["paid"]:
        db_for_payment = session_local()
        try:
            order = db_for_payment.get(VideoOrder, order_id)
            order.status = "paid"
            db_for_payment.commit()
        finally:
            db_for_payment.close()

    client.post(f"/api/orders/{order_id}/full")
    web_final = client.get(f"/api/orders/{order_id}/status").json()
    if web_final["full_status"] not in {"done", "processing", "queued"}:
        print("E2E WEB FAILED: full status invalid")
        return 2

    # Bot flow
    start_payload = {
        "message": {
            "chat": {"id": 1001},
            "from": {"id": 500, "username": "test", "first_name": "Test"},
            "text": "/start",
        }
    }
    headers = {"X-Telegram-Bot-Api-Secret-Token": settings.telegram_webhook_secret}
    client.post("/telegram/webhook", json=start_payload, headers=headers)

    for txt in ["Друг", "ДР", "С юмором", "1", "дальше", "Сергей, 7 лет, любит роботов и лего"]:
        payload = {
            "message": {
                "chat": {"id": 1001},
                "from": {"id": 500, "username": "test", "first_name": "Test"},
                "text": txt,
            }
        }
        client.post("/telegram/webhook", json=payload, headers=headers)

    db = session_local()
    try:
        user = db.execute(select(User).where(User.telegram_user_id == 500)).scalar_one()
        state = db.execute(select(UserStateModel).where(UserStateModel.user_id == user.id)).scalar_one()
        if state.state not in {
            UserState.SCRIPT_REVIEW.value,
            UserState.PREVIEW_WAIT.value,
            UserState.PREVIEW_SHOW.value,
            UserState.ADJUST_TEXT.value,
        }:
            print(f"E2E BOT FAILED: unexpected state={state.state}")
            return 3
    finally:
        db.close()

    print("E2E WEB+BOT OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
