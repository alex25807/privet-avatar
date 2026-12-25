import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, get_db
from app.models import UserStateModel, VideoOrder
from app.services.ai import ai_service
from app.services.demo_catalog import DEMO_AVATARS, DEMO_VOICES, is_custom_photo_avatar
from app.services.generation import generation_service
from app.services.messages import FULL_FAILED_USER_MESSAGE, PREVIEW_FAILED_USER_MESSAGE
from app.services.moderation import apply_safe_constraints, has_forbidden_content
from app.services.orders import ensure_user_state, get_active_or_create_order, get_or_create_user, set_user_state
from app.services.photo_upload import PhotoUploadError, save_order_photo
from app.services.telegram import (
    answer_callback_query,
    answer_pre_checkout_query,
    download_telegram_file,
    extract_photo_file_id,
    send_invoice,
    send_message,
)
from app.services.metrics import payment_conversion, step_drops, step_entries
from app.state_machine import OrderStatus, UserState

router = APIRouter(prefix="/telegram", tags=["telegram"])
logger = logging.getLogger(__name__)


# ── Inline keyboard builders ───────────────────────────────────────────────────

def _kb(rows: list[list[tuple[str, str]]]) -> dict:
    """Build Telegram inline keyboard from rows of (label, callback_data)."""
    return {
        "inline_keyboard": [
            [{"text": label, "callback_data": data} for label, data in row]
            for row in rows
        ]
    }


def _kb_recipient() -> dict:
    return _kb([
        [("👫 Другу/подруге", "rec:friend"), ("❤️ Парню/девушке", "rec:couple")],
        [("👨‍👩‍👧 Маме/папе", "rec:family"), ("🤝 Коллеге", "rec:colleague")],
        [("👔 Руководителю", "rec:boss"), ("🧒 Ребёнку", "rec:child")],
        [("✍️ Другой вариант", "rec:custom")],
    ])


def _kb_occasion() -> dict:
    return _kb([
        [("🎂 День рождения", "occ:birthday"), ("🎊 Юбилей", "occ:jubilee")],
        [("💍 Годовщина", "occ:anniversary"), ("🎄 Новый год", "occ:newyear")],
        [("🚀 Повышение", "occ:promo"), ("🙏 Просто так", "occ:thanks")],
        [("✍️ Другой повод", "occ:custom")],
    ])


def _kb_style() -> dict:
    return _kb([
        [("❤️ Тёплое и душевное", "sty:warm"), ("😄 С юмором", "sty:fun")],
        [("👔 Официальное", "sty:official"), ("🤣 Жёсткий юмор", "sty:roast")],
    ])


def _kb_avatar() -> dict:
    rows = []
    for i, av in enumerate(DEMO_AVATARS):
        icon = av.emoji or "🎬"
        rows.append([(f"{icon} {av.name}", f"av:{i}")])
    return _kb(rows)


def _kb_voice() -> dict:
    ru_voices = [v for v in DEMO_VOICES if v.language == "ru"]
    rows = []
    for i in range(0, len(ru_voices), 2):
        row = []
        for j_offset, v in enumerate(ru_voices[i:i + 2]):
            j = i + j_offset
            icon = "👩" if v.gender == "female" else "👨"
            row.append((f"{icon} {v.name}", f"vo:{j}"))
        rows.append(row)
    rows.append([("✅ Оставить по умолчанию", "vo:skip")])
    return _kb(rows)


def _kb_after_preview() -> dict:
    return _kb([
        [("✅ Нравится — оплатить", "adj:pay"), ("✏️ Изменить текст", "adj:redo")],
    ])


def _kb_for_state(state: str) -> dict | None:
    return {
        UserState.RECIPIENT.value: _kb_recipient(),
        UserState.OCCASION.value:  _kb_occasion(),
        UserState.STYLE.value:     _kb_style(),
        UserState.AVATAR.value:    _kb_avatar(),
        UserState.PHOTO_WAIT.value: None,
        UserState.VOICE.value:     _kb_voice(),
        UserState.ADJUST_TEXT.value: _kb_after_preview(),
    }.get(state)


# ── Callback data → plain text mapping ────────────────────────────────────────

_CB_TEXT_MAP: dict[str, str] = {
    "rec:friend":    "другу",
    "rec:couple":    "любимому человеку",
    "rec:family":    "маме или папе",
    "rec:colleague": "коллеге",
    "rec:boss":      "руководителю",
    "rec:child":     "ребёнку",
    "occ:birthday":  "день рождения",
    "occ:jubilee":   "юбилей",
    "occ:anniversary": "годовщина",
    "occ:newyear":   "Новый год",
    "occ:promo":     "повышение",
    "occ:thanks":    "просто так",
    "sty:warm":      "тёплое и душевное",
    "sty:fun":       "с юмором",
    "sty:official":  "официальное",
    "sty:roast":     "жёсткий юмор",
}

_CB_ASK_TEXT: set[str] = {"rec:custom", "occ:custom"}


# ── Prompts ────────────────────────────────────────────────────────────────────

_WELCOME = (
    "Привет! Я — ПриветАватар 🎬\n"
    "Сделаю персональное видеопоздравление с AI-аватаром за пару минут.\n\n"
    "Кому адресовано поздравление?"
)

_STYLE_SAFEGUARD = (
    "⚠️ Жёсткий юмор может обидеть. Уверены, что это подойдёт человеку?\n"
    "Если да — напишите «да» или нажмите другую кнопку чтобы выбрать стиль помягче."
)


def _avatar_menu() -> str:
    lines = [
        "Выберите персонажа — нажмите кнопку или напишите номер.",
        "Новогодние хиты сверху, внизу можно оживить своё фото:",
        "",
    ]
    for i, av in enumerate(DEMO_AVATARS, 1):
        tags = f" — {', '.join(av.tags)}" if av.tags else ""
        lines.append(f"{i}. {av.emoji} {av.name}{tags}")
        if av.description:
            lines.append(f"    {av.description}")
    return "\n".join(lines)


def _photo_prompt() -> str:
    return (
        "Отлично! Пришлите фото, которое нужно оживить 📷\n\n"
        "Лучше портрет крупным планом, JPEG / PNG / WebP, до 8 МБ.\n"
        "Отправьте снимок как фото в чат."
    )


def _voice_menu() -> str:
    ru_voices = [v for v in DEMO_VOICES if v.language == "ru"]
    lines = ["Выберите голос — нажмите кнопку или напишите номер:"]
    for i, v in enumerate(ru_voices, 1):
        gender_label = "жен." if v.gender == "female" else "муж."
        lines.append(f"{i}. {v.name} ({gender_label})")
    return "\n".join(lines)


def _resolve_avatar(text: str) -> str | None:
    text = text.strip()
    if text.isdigit():
        idx = int(text) - 1
        if 0 <= idx < len(DEMO_AVATARS):
            return DEMO_AVATARS[idx].id
    for av in DEMO_AVATARS:
        if av.id == text:
            return av.id
    text_low = text.lower()
    for av in DEMO_AVATARS:
        if text_low in av.name.lower():
            return av.id
    return None


def _resolve_voice(text: str) -> str | None:
    ru_voices = [v for v in DEMO_VOICES if v.language == "ru"]
    text = text.strip()
    if text.isdigit():
        idx = int(text) - 1
        if 0 <= idx < len(ru_voices):
            return ru_voices[idx].id
    for v in DEMO_VOICES:
        if v.id == text:
            return v.id
    text_low = text.lower()
    for v in DEMO_VOICES:
        if text_low in v.name.lower():
            return v.id
    return None


def _q(state: str) -> str:
    return {
        UserState.RECIPIENT.value:   "Кому адресовано поздравление?",
        UserState.OCCASION.value:    "По какому поводу поздравляем?",
        UserState.STYLE.value:       "Какой стиль поздравления выбираем?",
        UserState.AVATAR.value:      _avatar_menu(),
        UserState.PHOTO_WAIT.value:  _photo_prompt(),
        UserState.VOICE.value:       _voice_menu(),
        UserState.DESCRIPTION.value: (
            "Отлично! Теперь опишите получателя 🖊\n\n"
            "Напишите:\n"
            "1. Имя человека\n"
            "2. 2–3 факта или короткие истории про него\n\n"
            "Можно в свободной форме — я разберу и вставлю в поздравление."
        ),
        UserState.ADJUST_TEXT.value: (
            "Хотите что-то поправить в тексте?\n"
            "Напишите правки или нажмите «Оплатить» для финального видео."
        ),
    }.get(state, "Продолжим оформление заказа.")


# ── Background auto-notify ────────────────────────────────────────────────────

async def _notify_when_ready(chat_id: int, order_id: int, job_id: str, user_id: int, kind: str) -> None:
    """Poll generation job and proactively send result to user when ready."""
    poll_interval = 8
    max_wait = 600
    elapsed = 0

    while elapsed < max_wait:
        await asyncio.sleep(poll_interval)
        elapsed += poll_interval

        job = generation_service.get_job(job_id)
        if not job or job.status in ("queued", "processing"):
            continue

        db = SessionLocal()
        try:
            order = db.get(VideoOrder, order_id)
            if not order:
                return

            if job.status == "done":
                if kind == "preview":
                    order.preview_status = "done"
                    order.preview_url = job.result_url
                    order.status = OrderStatus.PREVIEW_DONE.value
                    set_user_state(db, user_id, UserState.ADJUST_TEXT, order_id)
                    db.commit()

                    # Show generated text prominently
                    preview_text = order.preview_text or ""
                    if preview_text:
                        msg = (
                            "✅ Превью готово!\n\n"
                            "📝 Текст поздравления:\n\n"
                            f"{preview_text}\n\n"
                            "Нравится? Выберите действие:"
                        )
                    else:
                        msg = "✅ Превью готово! Нравится?"
                    await send_message(chat_id, msg, reply_markup=_kb_after_preview())

                else:  # full
                    order.full_status = "done"
                    order.full_url = job.result_url
                    order.status = OrderStatus.FULL_DONE.value
                    set_user_state(db, user_id, UserState.END, order_id)
                    db.commit()
                    if job.result_url:
                        await send_message(chat_id, f"🎉 Ваше видео готово!\n{job.result_url}")
                    else:
                        await send_message(chat_id, "🎉 Ваше видео готово!")
                    await send_message(chat_id, "Хотите сделать ещё одно поздравление? Напишите /start")
                return

            if job.status == "failed":
                if kind == "preview":
                    order.preview_status = "failed"
                    order.status = OrderStatus.PREVIEW_FAILED.value
                    db.commit()
                    await send_message(
                        chat_id,
                        f"{PREVIEW_FAILED_USER_MESSAGE}\n"
                        "Опишите получателя заново или напишите «повторить».",
                    )
                else:
                    order.full_status = "failed"
                    order.status = OrderStatus.FULL_FAILED.value
                    db.commit()
                    await send_message(
                        chat_id,
                        f"{FULL_FAILED_USER_MESSAGE}\nНапишите «повторить», когда будете готовы.",
                    )
                return
        except Exception:
            logger.exception("notify_when_ready_error", extra={"order_id": order_id, "kind": kind})
            return
        finally:
            db.close()

    await send_message(chat_id, "⏳ Генерация занимает дольше обычного. Мы разберёмся — проверьте позже.")


def _start_notify_task(chat_id: int, order_id: int, job_id: str, user_id: int, kind: str) -> None:
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(
            _notify_when_ready(chat_id, order_id, job_id, user_id, kind),
            name=f"notify_{kind}_{order_id}",
        )
    except RuntimeError:
        logger.warning("no_running_loop_for_notify_task", extra={"order_id": order_id})


# ── Launch preview helper ─────────────────────────────────────────────────────

def _launch_full(order: VideoOrder, user_id: int, chat_id: int, db: Session) -> None:
    """Start paid full-video generation without creating a new charge."""
    text_for_full = ai_service.generate_script(order, is_preview=False)
    order.description_final = text_for_full
    full_job = generation_service.start_job(
        order.id, text_for_full, kind="full",
        avatar_id=order.avatar, voice_id=order.voice,
    )
    order.full_job_id = full_job.job_id
    order.full_status = "queued"
    order.status = OrderStatus.FULL_QUEUED.value
    set_user_state(db, user_id, UserState.FULL_WAIT, order.id)
    db.commit()
    _start_notify_task(chat_id, order.id, full_job.job_id, user_id, "full")


def _launch_preview(order: VideoOrder, user_id: int, chat_id: int, db: Session) -> None:
    """Generate preview text, start job, schedule notify task."""
    if order.preview_job_id:
        return
    text_for_preview = ai_service.generate_script(order, is_preview=True)
    order.preview_text = text_for_preview
    preview_job = generation_service.start_job(
        order.id, text_for_preview, kind="preview",
        avatar_id=order.avatar, voice_id=order.voice,
    )
    order.preview_job_id = preview_job.job_id
    order.preview_status = "queued"
    db.commit()
    set_user_state(db, user_id, UserState.PREVIEW_WAIT, order.id)
    db.commit()
    _start_notify_task(chat_id, order.id, preview_job.job_id, user_id, "preview")


# ── State transitions ─────────────────────────────────────────────────────────

def _transition_text_input(order: VideoOrder, state_model: UserStateModel, text: str) -> tuple[UserState, str]:
    current = UserState(state_model.state)
    if current == UserState.RECIPIENT:
        order.recipient = text
        return UserState.OCCASION, _q(UserState.OCCASION.value)
    if current == UserState.OCCASION:
        order.occasion = text
        return UserState.STYLE, _q(UserState.STYLE.value)
    if current == UserState.STYLE:
        order.style = text
        return UserState.AVATAR, _q(UserState.AVATAR.value)
    if current == UserState.AVATAR:
        avatar_id = _resolve_avatar(text)
        if not avatar_id:
            return current, (
                "Не распознал выбор. Пожалуйста, нажмите кнопку или напишите номер аватара:\n\n"
                + _avatar_menu()
            )
        order.avatar = avatar_id
        for av in DEMO_AVATARS:
            if av.id == avatar_id:
                order.voice = av.default_voice_id
                break
        if is_custom_photo_avatar(avatar_id):
            return UserState.PHOTO_WAIT, _photo_prompt()
        return UserState.VOICE, _q(UserState.VOICE.value)
    if current == UserState.PHOTO_WAIT:
        return current, _photo_prompt()
    if current == UserState.VOICE:
        skip_words = {"дальше", "пропустить", "ok", "ок", "далее", "продолжить", "любой"}
        if text.strip().lower() in skip_words:
            return UserState.DESCRIPTION, _q(UserState.DESCRIPTION.value)
        voice_id = _resolve_voice(text)
        if not voice_id:
            return current, (
                "Не распознал выбор. Нажмите кнопку или напишите номер:\n\n"
                + _voice_menu()
                + "\n\nИли напишите 'дальше' чтобы оставить голос по умолчанию."
            )
        order.voice = voice_id
        return UserState.DESCRIPTION, _q(UserState.DESCRIPTION.value)
    if current == UserState.DESCRIPTION:
        order.description_raw = text
        safe_text = apply_safe_constraints(text) if has_forbidden_content(text) else text
        order.description_final = safe_text
        order.status = OrderStatus.PREVIEW_QUEUED.value
        return UserState.PREVIEW_WAIT, (
            "⏳ Генерирую поздравление с вашим аватаром — обычно 1–3 минуты.\n"
            "Я напишу сам как только будет готово, ждать здесь не нужно 👌"
        )
    if current == UserState.ADJUST_TEXT:
        order.description_final = text
        return UserState.PAYMENT_CHOICE, "Текст обновлён. Напишите 'оплатить' для финального видео."
    return current, "Сообщение принято."


# ── Callback query handler ────────────────────────────────────────────────────

async def _handle_callback(
    cb: dict,
    db: Session,
) -> None:
    """Process inline button presses."""
    cb_id: str = cb["id"]
    tg_user: dict = cb["from"]
    chat_id: int = cb["message"]["chat"]["id"]
    data: str = cb.get("data", "")

    # Acknowledge immediately to remove loading indicator
    await answer_callback_query(cb_id)

    user = get_or_create_user(
        db,
        telegram_user_id=tg_user["id"],
        username=tg_user.get("username"),
        first_name=tg_user.get("first_name"),
    )
    state_model = ensure_user_state(db, user.id)
    order = get_active_or_create_order(db, user.id, chat_id)

    if not order.telegram_chat_id:
        order.telegram_chat_id = chat_id
    if not state_model.order_id:
        state_model.order_id = order.id
        db.commit()
        db.refresh(state_model)

    # "Type your own" — prompt for text input
    if data in _CB_ASK_TEXT:
        prompts = {
            "rec:custom": "Опишите кому адресовано поздравление (например: другу детства, тёте из Самары):",
            "occ:custom": "Опишите повод (например: защита диссертации, первый день на новой работе):",
        }
        await send_message(chat_id, prompts.get(data, "Введите свой вариант:"))
        return

    # Avatar selection by index
    if data.startswith("av:"):
        try:
            idx = int(data[3:])
        except ValueError:
            return
        if 0 <= idx < len(DEMO_AVATARS):
            av = DEMO_AVATARS[idx]
            order.avatar = av.id
            order.voice = av.default_voice_id
            db.commit()
            if av.is_custom_photo:
                set_user_state(db, user.id, UserState.PHOTO_WAIT, order.id)
                db.commit()
                await send_message(chat_id, f"Выбрано: {av.name}\n\n" + _photo_prompt())
            else:
                set_user_state(db, user.id, UserState.VOICE, order.id)
                db.commit()
                await send_message(
                    chat_id,
                    f"Аватар выбран: {av.name}\n\n" + _q(UserState.VOICE.value),
                    reply_markup=_kb_voice(),
                )
        return

    # Voice selection by index or skip
    if data.startswith("vo:"):
        val = data[3:]
        if val == "skip":
            set_user_state(db, user.id, UserState.DESCRIPTION, order.id)
            db.commit()
            await send_message(chat_id, _q(UserState.DESCRIPTION.value))
        else:
            try:
                idx = int(val)
            except ValueError:
                return
            ru_voices = [v for v in DEMO_VOICES if v.language == "ru"]
            if 0 <= idx < len(ru_voices):
                order.voice = ru_voices[idx].id
                db.commit()
                set_user_state(db, user.id, UserState.DESCRIPTION, order.id)
                db.commit()
                voice_name = ru_voices[idx].name
                await send_message(
                    chat_id,
                    f"Голос выбран: {voice_name}\n\n" + _q(UserState.DESCRIPTION.value),
                )
        return

    # After-preview actions
    if data == "adj:pay":
        order.status = OrderStatus.PAYMENT_WAIT.value
        order.telegram_invoice_payload = f"order:{order.id}"
        db.commit()
        set_user_state(db, user.id, UserState.PAYMENT_WAIT, order.id)
        db.commit()
        await send_invoice(
            chat_id=chat_id,
            payload=order.telegram_invoice_payload,
            title="Финальное видеопоздравление с AI-аватаром",
            description="Персонализированный ролик без водяного знака",
            amount=order.price_minor_units,
        )
        return

    if data == "adj:redo":
        # Reset preview so a new one can be generated
        order.preview_job_id = None
        order.preview_text = None
        order.preview_status = None
        db.commit()
        set_user_state(db, user.id, UserState.DESCRIPTION, order.id)
        db.commit()
        await send_message(chat_id, "Опишите получателя заново — я подготовлю новый вариант текста:")
        return

    # Standard text-mapped buttons (recipient, occasion, style)
    if data in _CB_TEXT_MAP:
        mapped_text = _CB_TEXT_MAP[data]
        next_state, reply = _transition_text_input(order, state_model, mapped_text)
        step_entries.labels(step=next_state.value).inc()

        if next_state == UserState.PREVIEW_WAIT and not order.preview_job_id:
            db.commit()
            await send_message(chat_id, reply)
            _launch_preview(order, user.id, chat_id, db)
            return

        db.commit()
        set_user_state(db, user.id, next_state, order.id)
        db.commit()
        kb = _kb_for_state(next_state.value)
        await send_message(chat_id, reply, reply_markup=kb)


# ── Webhook handler ────────────────────────────────────────────────────────────

@router.post("/webhook")
async def telegram_webhook(
    update: dict,
    db: Session = Depends(get_db),
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    if settings.telegram_webhook_secret and x_telegram_bot_api_secret_token != settings.telegram_webhook_secret:
        raise HTTPException(status_code=401, detail="invalid webhook secret")

    if update.get("pre_checkout_query"):
        await answer_pre_checkout_query(update["pre_checkout_query"]["id"], ok=True)
        return {"ok": True}

    # ── Inline button callback ─────────────────────────────────────────────────
    if update.get("callback_query"):
        await _handle_callback(update["callback_query"], db)
        return {"ok": True}

    message = update.get("message")
    if not message:
        return {"ok": True}

    chat_id: int = message["chat"]["id"]
    tg_user: dict = message["from"]
    text: str = (message.get("text") or "").strip()
    photo_file_id = extract_photo_file_id(message)

    user = get_or_create_user(
        db,
        telegram_user_id=tg_user["id"],
        username=tg_user.get("username"),
        first_name=tg_user.get("first_name"),
    )
    state_model = ensure_user_state(db, user.id)
    order = get_active_or_create_order(db, user.id, chat_id)

    if not order.telegram_chat_id:
        order.telegram_chat_id = chat_id

    if not state_model.order_id:
        state_model.order_id = order.id
        db.commit()
        db.refresh(state_model)

    # ── Payment callback ──────────────────────────────────────────────────────
    if message.get("successful_payment"):
        sp = message["successful_payment"]
        idempotency_key = sp.get("telegram_payment_charge_id") or str(uuid4())
        existing = db.execute(
            select(VideoOrder).where(VideoOrder.payment_event_idempotency == idempotency_key)
        ).scalar_one_or_none()
        if existing:
            await send_message(chat_id, "Платёж уже обработан. Финальное видео готовится.")
            return {"ok": True}

        order.payment_event_idempotency = idempotency_key
        order.status = OrderStatus.PAID.value
        payment_conversion.inc()
        db.commit()
        await send_message(
            chat_id,
            "✅ Оплата подтверждена! Запускаю финальную генерацию — 1–5 минут.\n"
            "Пришлю ссылку как только будет готово 🎬"
        )
        _launch_full(order, user.id, chat_id, db)
        return {"ok": True}

    low = text.lower()
    current_state = UserState(state_model.state)

    if current_state == UserState.PHOTO_WAIT and not message.get("successful_payment"):
        if photo_file_id:
            try:
                raw, mime = await download_telegram_file(photo_file_id)
                dest = save_order_photo(order.id, raw, mime)
            except PhotoUploadError as exc:
                await send_message(chat_id, f"{exc}\n\n" + _photo_prompt())
                return {"ok": True}
            except Exception:
                logger.exception("telegram_photo_download_failed", extra={"order_id": order.id})
                await send_message(
                    chat_id,
                    "Не удалось скачать фото. Пришлите снимок ещё раз как фото в чат.",
                )
                return {"ok": True}
            order.photo_path = str(dest)
            db.commit()
            set_user_state(db, user.id, UserState.VOICE, order.id)
            db.commit()
            await send_message(
                chat_id,
                "Фото получено! Теперь выберите голос.\n\n" + _q(UserState.VOICE.value),
                reply_markup=_kb_voice(),
            )
            return {"ok": True}
        if not text:
            await send_message(chat_id, _photo_prompt())
            return {"ok": True}

    if low in {"повторить", "retry", "ещё раз", "еще раз"}:
        if order.status == OrderStatus.FULL_FAILED.value or order.full_status == "failed":
            await send_message(chat_id, "⏳ Запускаю генерацию ещё раз. Напишу, как будет готово.")
            _launch_full(order, user.id, chat_id, db)
            return {"ok": True}
        if order.status == OrderStatus.PREVIEW_FAILED.value or (
            current_state == UserState.PREVIEW_WAIT and order.preview_status == "failed"
        ):
            order.preview_job_id = None
            order.preview_status = None
            db.commit()
            await send_message(chat_id, "⏳ Запускаю превью ещё раз.")
            _launch_preview(order, user.id, chat_id, db)
            return {"ok": True}

    # ── /start ────────────────────────────────────────────────────────────────
    if low == "/start":
        if current_state not in (UserState.START, UserState.END, UserState.RECIPIENT):
            await send_message(
                chat_id,
                "У вас уже есть незавершённый заказ.\n\n"
                "Напишите «заново» чтобы начать с нуля, или продолжите — "
                f"текущий шаг:\n{_q(current_state.value)}",
                reply_markup=_kb_for_state(current_state.value),
            )
            return {"ok": True}
        step_entries.labels(step=UserState.RECIPIENT.value).inc()
        set_user_state(db, user.id, UserState.RECIPIENT, order.id)
        db.commit()
        await send_message(chat_id, _WELCOME, reply_markup=_kb_recipient())
        return {"ok": True}

    # ── 'заново' ──────────────────────────────────────────────────────────────
    if low in ("заново", "начать заново", "restart"):
        new_order = get_active_or_create_order(db, user.id, chat_id, force_new=True)
        new_order.telegram_chat_id = chat_id
        set_user_state(db, user.id, UserState.RECIPIENT, new_order.id)
        db.commit()
        await send_message(chat_id, _WELCOME, reply_markup=_kb_recipient())
        return {"ok": True}

    # ── 'оплатить' ───────────────────────────────────────────────────────────
    if low == "оплатить":
        step_entries.labels(step=UserState.PAYMENT_WAIT.value).inc()
        order.status = OrderStatus.PAYMENT_WAIT.value
        order.telegram_invoice_payload = f"order:{order.id}"
        db.commit()
        set_user_state(db, user.id, UserState.PAYMENT_WAIT, order.id)
        await send_invoice(
            chat_id=chat_id,
            payload=order.telegram_invoice_payload,
            title="Финальное видеопоздравление с AI-аватаром",
            description="Персонализированный ролик без водяного знака",
            amount=order.price_minor_units,
        )
        return {"ok": True}

    # ── PREVIEW_WAIT: user messaged while waiting ────────────────────────────
    if current_state == UserState.PREVIEW_WAIT:
        if order.preview_job_id:
            job = generation_service.get_job(order.preview_job_id)
            if job and job.status == "done":
                if order.preview_status == "done":
                    await send_message(chat_id, "Превью уже отправлено выше ☝️")
                    return {"ok": True}
                order.preview_url = job.result_url
                order.preview_status = "done"
                order.status = OrderStatus.PREVIEW_DONE.value
                set_user_state(db, user.id, UserState.ADJUST_TEXT, order.id)
                db.commit()
                preview_text = order.preview_text or ""
                if preview_text:
                    msg = (
                        "✅ Превью готово!\n\n"
                        "📝 Текст поздравления:\n\n"
                        f"{preview_text}\n\n"
                        "Нравится? Выберите действие:"
                    )
                else:
                    msg = "✅ Превью готово! Нравится?"
                await send_message(chat_id, msg, reply_markup=_kb_after_preview())
                return {"ok": True}
            if job and job.status == "failed":
                order.preview_status = "failed"
                order.status = OrderStatus.PREVIEW_FAILED.value
                db.commit()
                await send_message(
                    chat_id,
                    f"{PREVIEW_FAILED_USER_MESSAGE}\nОпишите получателя заново или напишите «повторить».",
                )
                set_user_state(db, user.id, UserState.DESCRIPTION, order.id)
                db.commit()
                return {"ok": True}
        await send_message(chat_id, "⏳ Ещё генерируется, обычно 1–3 минуты. Напишу сам как только готово!")
        return {"ok": True}

    # ── FULL_WAIT: user messaged while waiting ────────────────────────────────
    if current_state == UserState.FULL_WAIT and order.full_job_id:
        job = generation_service.get_job(order.full_job_id)
        if not job or job.status in ("queued", "processing"):
            await send_message(chat_id, "⏳ Финальное видео ещё рендерится — скоро пришлю ссылку!")
            return {"ok": True}
        if job.status == "failed":
            order.full_status = "failed"
            order.status = OrderStatus.FULL_FAILED.value
            db.commit()
            await send_message(
                chat_id,
                f"{FULL_FAILED_USER_MESSAGE}\nНапишите «повторить», когда будете готовы.",
            )
            return {"ok": True}
        order.full_status = "done"
        order.full_url = job.result_url
        order.status = OrderStatus.FULL_DONE.value
        set_user_state(db, user.id, UserState.END, order.id)
        db.commit()
        if job.result_url:
            await send_message(chat_id, f"🎉 Ваше видео готово!\n{job.result_url}")
        else:
            await send_message(chat_id, "🎉 Видео готово!")
        await send_message(chat_id, "Хотите ещё одно? Напишите /start")
        return {"ok": True}

    # ── Regular state machine ─────────────────────────────────────────────────
    next_state, reply = _transition_text_input(order, state_model, text)
    step_entries.labels(step=next_state.value).inc()
    if next_state == current_state:
        step_drops.labels(step=current_state.value).inc()

    if next_state == UserState.PREVIEW_WAIT and not order.preview_job_id:
        db.commit()
        await send_message(chat_id, reply)
        _launch_preview(order, user.id, chat_id, db)
        return {"ok": True}

    db.commit()
    set_user_state(db, user.id, next_state, order.id)
    logger.info("state_transition", extra={"order_id": order.id})
    kb = _kb_for_state(next_state.value)
    await send_message(chat_id, reply, reply_markup=kb)
    return {"ok": True}
