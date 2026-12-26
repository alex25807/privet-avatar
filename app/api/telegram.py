import asyncio
import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, get_db
from app.models import User, UserStateModel, VideoOrder
from app.services.ai import ai_service
from app.services.demo_catalog import DEMO_AVATARS, DEMO_VOICES, is_custom_photo_avatar
from app.services.generation import JobResult, generation_service
from app.services.messages import FULL_FAILED_USER_MESSAGE, PREVIEW_FAILED_USER_MESSAGE
from app.services.moderation import apply_safe_constraints, has_forbidden_content
from app.services.orders import (
    ensure_user_state,
    get_active_or_create_order,
    get_latest_order,
    get_or_create_user,
    set_user_state,
)
from app.services.photo_upload import PhotoUploadError, save_order_photo
from app.services.speech_split import split_hook_and_continuation
from app.services.telegram import (
    TELEGRAM_VIDEO_CAPTION_LIMIT,
    answer_callback_query,
    answer_pre_checkout_query,
    download_telegram_file,
    extract_photo_file_id,
    send_invoice,
    send_message,
    send_video,
)
from app.services.metrics import payment_conversion, step_drops, step_entries
from app.services.video_providers import provider_generates_native_audio
from app.services.video_storage import resolve_local_video_path
from app.services.veo_delivery import (
    MOOD_CHOICES,
    PHOTO_CHOICES,
    default_veo_delivery,
    resolve_veo_delivery,
    resolve_veo_delivery_from_text,
)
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


def _kb_veo_photo_voice() -> dict:
    return _kb([
        [(PHOTO_CHOICES[0].label, "vv:male_warm"), (PHOTO_CHOICES[1].label, "vv:female_warm")],
        [(PHOTO_CHOICES[2].label, "vv:playful")],
        [(PHOTO_CHOICES[3].label, "vv:ceremonial"), (PHOTO_CHOICES[4].label, "vv:humor")],
    ])


def _kb_veo_character_mood() -> dict:
    return _kb([
        [(MOOD_CHOICES[0].label, "vm:warm"), (MOOD_CHOICES[1].label, "vm:playful")],
        [(MOOD_CHOICES[2].label, "vm:ceremonial"), (MOOD_CHOICES[3].label, "vm:humor")],
    ])


def voice_step_keyboard(order: VideoOrder | None = None) -> dict:
    if provider_generates_native_audio():
        if order and is_custom_photo_avatar(order.avatar):
            return _kb_veo_photo_voice()
        return _kb_veo_character_mood()
    return _kb_voice()


def voice_step_prompt(order: VideoOrder | None = None) -> str:
    if provider_generates_native_audio():
        if order and is_custom_photo_avatar(order.avatar):
            lines = [
                "Каким голосом оживить фото? Нажмите кнопку — это задаст тембр и настроение речи:",
            ]
            for i, item in enumerate(PHOTO_CHOICES, 1):
                lines.append(f"{i}. {item.label}")
            return "\n".join(lines)
        lines = [
            "Как персонаж должен произнести поздравление? Голос персонажа сохранится, выберите подачу:",
        ]
        for i, item in enumerate(MOOD_CHOICES, 1):
            lines.append(f"{i}. {item.label}")
        return "\n".join(lines)
    return _voice_menu()


def format_price_rub(minor_units: int | None) -> str:
    amount = max(int(minor_units or settings.order_price_minor_units), 0)
    return f"{amount // 100} ₽"


def _price_label(order: VideoOrder) -> str:
    return format_price_rub(order.price_minor_units)


def _kb_script_review(*, preview_available: bool, price_label: str) -> dict:
    if preview_available:
        rows = [
            [("🎬 Сделать видеопробу (4 сек)", "scr:preview")],
            [("✏️ Поправить текст", "scr:edit"), ("🔄 Другой вариант", "scr:regen")],
        ]
    else:
        rows = [
            [(f"💳 Оплатить полный ролик (16 сек) — {price_label}", "scr:pay")],
            [("✏️ Поправить текст", "scr:edit"), ("🔄 Другой вариант", "scr:regen")],
        ]
    return _kb(rows)


def _kb_after_preview(price_label: str) -> dict:
    return _kb([
        [(f"💳 Получить полный ролик (16 сек) — {price_label}", "adj:pay")],
        [("✏️ Изменить текст", "adj:redo")],
    ])


def voice_selection_required() -> bool:
    """True when the HeyGen/catalog voice picker should be shown (not Veo mood)."""
    return not provider_generates_native_audio()


def preview_available(user: User) -> bool:
    used = int(user.free_preview_count or 0)
    return used < max(int(settings.free_video_previews_per_user), 0)


def _kb_for_state(
    state: str,
    *,
    order: VideoOrder | None = None,
    preview_available_flag: bool = True,
    price_label: str | None = None,
) -> dict | None:
    label = price_label or format_price_rub(settings.order_price_minor_units)
    return {
        UserState.RECIPIENT.value: _kb_recipient(),
        UserState.OCCASION.value: _kb_occasion(),
        UserState.STYLE.value: _kb_style(),
        UserState.AVATAR.value: _kb_avatar(),
        UserState.PHOTO_WAIT.value: None,
        UserState.VOICE.value: voice_step_keyboard(order),
        UserState.SCRIPT_REVIEW.value: _kb_script_review(
            preview_available=preview_available_flag,
            price_label=label,
        ),
        UserState.ADJUST_TEXT.value: _kb_after_preview(label),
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

_SCRIPT_EDIT_PROMPT = (
    "Напишите новый полный текст поздравления или короткие правки — "
    "я обновлю сценарий. Видео пока не запускаю."
)

_HELP = (
    "Как работает бот — коротко:\n\n"
    "1. Выберите персонажа или загрузите фото\n"
    "2. Выберите настроение или голос\n"
    "3. Напишите имя и 2–3 факта о человеке\n"
    "4. Проверьте полный текст и посмотрите 4-секундную видеопробу\n"
    "5. Оплатите — полный 16-секундный ролик придёт в этот чат\n\n"
    "Ещё команды:\n"
    "/new — начать поздравление заново\n"
    "/status — статус последнего заказа\n"
    "/price — цена и что входит в ролик"
)

_NO_ORDERS_YET = (
    "Пока заказов нет — давайте сделаем первое видеопоздравление.\n"
    "Нажмите /start или кнопку ниже."
)


def _price_copy(price_label: str) -> str:
    return (
        f"Сейчас видеопоздравление стоит {price_label}.\n\n"
        "Что входит:\n"
        "• бесплатный полный сценарий на 16 секунд\n"
        "• 1 бесплатная 4-секундная видеопроба персонажа\n"
        "• финальный 16-секундный HD-ролик со звуком и персональным текстом\n"
        "• готово за 1–3 минуты\n\n"
        "Нажмите кнопку — начнём."
    )


def parse_bot_command(text: str) -> str | None:
    """Return the command name without `/` or `@BotUsername`, case-insensitive."""
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return None
    token = raw.split(None, 1)[0]
    name = token[1:]
    if "@" in name:
        name = name.split("@", 1)[0]
    name = name.lower()
    return name or None


def _kb_start_greeting() -> dict:
    return _kb([[("🎬 Создать видеопоздравление", "menu:start")]])


def _kb_start_new() -> dict:
    return _kb([[("🎬 Создать новое поздравление", "menu:new")]])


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


def _apply_default_voice(order: VideoOrder) -> None:
    if order.voice:
        return
    for av in DEMO_AVATARS:
        if av.id == order.avatar:
            order.voice = av.default_voice_id
            return


def apply_veo_delivery(order: VideoOrder, profile) -> None:
    order.voice = profile.id


def _after_character_ready(order: VideoOrder) -> tuple[UserState, str]:
    _apply_default_voice(order)
    return UserState.VOICE, voice_step_prompt(order)


def store_approved_script(order: VideoOrder, full_script: str) -> tuple[str, str]:
    cleaned = (full_script or "").strip()
    if has_forbidden_content(cleaned):
        cleaned = apply_safe_constraints(cleaned)
    hook, continuation = split_hook_and_continuation(cleaned)
    order.description_final = cleaned
    order.preview_text = hook
    return hook, continuation


def looks_like_full_script(text: str) -> bool:
    words = (text or "").split()
    return len(words) >= 15 and any(ch in (text or "") for ch in ".!?")


def script_review_copy(order: VideoOrder, *, preview_available_flag: bool) -> str:
    full = (order.description_final or "").strip()
    hook, continuation = split_hook_and_continuation(full)
    price = _price_label(order)
    lines = [
        "Готовый текст поздравления — пока бесплатно, видео ещё не генерирую:",
        "",
        full or "Текст готовится…",
        "",
        "Так он прозвучит в ролике:",
        f"✅ Зачин на 4 сек: {hook or 'короткое приветствие'}",
    ]
    if continuation:
        lines.append(f"🔒 Продолжение после оплаты: {continuation}")
    lines.append("")
    if preview_available_flag:
        lines.append(
            "Если текст нравится — сделаем короткую видеопробу персонажа (4 секунды): "
            "внешность, мимика и голос. Полный ролик 16 секунд откроется после оплаты."
        )
    else:
        lines.append(
            "Бесплатная видеопроба уже использована — текст можно править сколько угодно. "
            f"Полный ролик 16 секунд можно получить сразу после оплаты ({price})."
        )
    return "\n".join(lines)


def preview_sales_copy(order: VideoOrder) -> str:
    hook = (order.preview_text or "").strip()
    full = (order.description_final or "").strip()
    if hook and full.startswith(hook):
        continuation = full[len(hook):].lstrip(" \t.,;:—–-").strip()
    else:
        derived_hook, continuation = split_hook_and_continuation(full)
        hook = hook or derived_hook
    price = _price_label(order)
    return "\n".join([
        "Это 4-секундная видеопроба персонажа — так вы видите внешность, мимику и голос.",
        "",
        "✅ В превью:",
        hook or "короткое приветствие",
        "",
        "🔒 Откроется после оплаты:",
        continuation or "продолжение поздравления на 16 секунд",
        "",
        f"Полный ролик — 16 секунд живого поздравления, без водяного знака. Стоимость {price}.",
    ])


def _q(state: str, order: VideoOrder | None = None) -> str:
    return {
        UserState.RECIPIENT.value:   "Кому адресовано поздравление?",
        UserState.OCCASION.value:    "По какому поводу поздравляем?",
        UserState.STYLE.value:       "Какой стиль поздравления выбираем?",
        UserState.AVATAR.value:      _avatar_menu(),
        UserState.PHOTO_WAIT.value:  _photo_prompt(),
        UserState.VOICE.value:       voice_step_prompt(order),
        UserState.DESCRIPTION.value: (
            "Отлично! Теперь опишите получателя 🖊\n\n"
            "Напишите:\n"
            "1. Имя человека\n"
            "2. 2–3 факта или короткие истории про него\n\n"
            "Можно в свободной форме — я разберу и вставлю в поздравление."
        ),
        UserState.SCRIPT_REVIEW.value: (
            "Проверьте полный текст. Можно поправить, попросить другой вариант "
            "или сделать 4-секундную видеопробу."
        ),
        UserState.ADJUST_TEXT.value: (
            "Понравилась видеопроба? Можно оплатить полный ролик или поправить текст."
        ),
    }.get(state, "Продолжим оформление заказа.")


def _resume_keyboard(state: str, user: User, order: VideoOrder) -> dict | None:
    return _kb_for_state(
        state,
        order=order,
        preview_available_flag=preview_available(user),
        price_label=_price_label(order),
    )


def order_status_reply(order: VideoOrder, state: str | None = None) -> tuple[str, dict | None]:
    """Natural-language status of the latest order plus an optional next-step keyboard."""
    status = order.status
    price = _price_label(order)
    pay_kb = _kb([[(f"💳 Оплатить полный ролик (16 сек) — {price}", "adj:pay")]])

    if status == OrderStatus.FULL_DONE.value:
        return (
            "🎉 Последнее видеопоздравление уже готово и должно быть в этом чате.\n"
            "Хотите сделать ещё одно? Нажмите /new или кнопку ниже.",
            _kb_start_new(),
        )
    if status in {
        OrderStatus.FULL_QUEUED.value,
        OrderStatus.FULL_PROCESSING.value,
        OrderStatus.PAID.value,
    } or state == UserState.FULL_WAIT.value:
        return (
            "⏳ Полный 16-секундный ролик уже генерируется. Обычно 1–3 минуты — "
            "пришлю видео в чат, как будет готово.",
            None,
        )
    if status == OrderStatus.FULL_FAILED.value:
        return (
            "Не получилось собрать полный ролик. Оплата сохранена — "
            "напишите «повторить», и я запущу генерацию ещё раз.",
            None,
        )
    if status == OrderStatus.PAYMENT_WAIT.value or state == UserState.PAYMENT_WAIT.value:
        return (
            "Видеопроба готова, жду оплату, чтобы собрать полный 16-секундный ролик.",
            pay_kb,
        )
    if status == OrderStatus.PREVIEW_DONE.value or state == UserState.ADJUST_TEXT.value:
        return (
            "🎬 4-секундная видеопроба готова. Можно оплатить полный ролик или поправить текст.",
            _kb_after_preview(price),
        )
    if status in {OrderStatus.PREVIEW_QUEUED.value, OrderStatus.PREVIEW_PROCESSING.value} or (
        state == UserState.PREVIEW_WAIT.value
    ):
        return (
            "⏳ Готовлю 4-секундную видеопробу персонажа. Обычно 1–3 минуты — "
            "пришлю ролик в чат, как будет готово.",
            None,
        )
    if status == OrderStatus.PREVIEW_FAILED.value:
        return (
            "Видеопроба не собралась. Напишите «повторить» или поправьте текст — "
            "можно сразу перейти к оплате полного ролика.",
            None,
        )
    if status == OrderStatus.CANCELLED.value:
        return (
            "Последний заказ отменён. Нажмите /start, чтобы создать новое видеопоздравление.",
            _kb_start_greeting(),
        )
    if state == UserState.SCRIPT_REVIEW.value:
        return (
            "Текст поздравления уже готов — можно посмотреть 4-секундную видеопробу "
            "или поправить сценарий. Видео ещё не генерирую.",
            None,
        )
    return (
        "Черновик поздравления ещё собирается: выбираем персонажа, настроение и текст. "
        "Продолжите в чате или нажмите /new, чтобы начать заново.",
        None,
    )


async def _start_fresh_greeting(db: Session, user: User, chat_id: int, *, force_new: bool) -> None:
    order = get_active_or_create_order(db, user.id, chat_id, force_new=force_new)
    if not order.telegram_chat_id:
        order.telegram_chat_id = chat_id
    step_entries.labels(step=UserState.RECIPIENT.value).inc()
    set_user_state(db, user.id, UserState.RECIPIENT, order.id)
    db.commit()
    await send_message(chat_id, _WELCOME, reply_markup=_kb_recipient())


async def _resume_or_start_greeting(db: Session, user: User, chat_id: int, state_model: UserStateModel) -> None:
    current_state = UserState(state_model.state)
    if current_state not in (UserState.START, UserState.END, UserState.DONE, UserState.RECIPIENT):
        order = get_active_or_create_order(db, user.id, chat_id)
        if not order.telegram_chat_id:
            order.telegram_chat_id = chat_id
            db.commit()
        await send_message(
            chat_id,
            "У вас уже есть незавершённый заказ.\n\n"
            "Напишите «заново» или /new чтобы начать с нуля, или продолжите — "
            f"текущий шаг:\n{_q(current_state.value, order)}",
            reply_markup=_resume_keyboard(current_state.value, user, order),
        )
        return
    await _start_fresh_greeting(db, user, chat_id, force_new=False)


# ── Video delivery ────────────────────────────────────────────────────────────

async def deliver_generated_video(
    chat_id: int,
    job: JobResult | None,
    *,
    caption: str | None = None,
    reply_markup: dict | None = None,
) -> bool:
    path = None
    result_url = None
    job_id = None
    if job:
        job_id = job.job_id
        result_url = job.result_url
        path = resolve_local_video_path(job.job_id, job.local_path)
    logger.info(
        "telegram_deliver_video",
        extra={
            "chat_id": chat_id,
            "job_id": job_id,
            "has_local_file": bool(path),
            "result_url": (result_url or "")[:160],
            "caption_len": len(caption or ""),
        },
    )
    return await send_video(
        chat_id,
        video_path=path,
        video_url=result_url,
        caption=caption,
        reply_markup=reply_markup,
    )


# ── Background auto-notify ────────────────────────────────────────────────────

async def _handle_generation_ready(
    chat_id: int,
    order: VideoOrder,
    job: JobResult,
    user: User,
    db: Session,
    kind: str,
) -> None:
    if kind == "preview":
        order.preview_status = "done"
        order.preview_url = job.result_url
        order.status = OrderStatus.PREVIEW_DONE.value
        set_user_state(db, user.id, UserState.ADJUST_TEXT, order.id)
        db.commit()
        caption = "🎬 Видеопроба 4 сек — внешность, мимика и голос"
        if len(caption) > TELEGRAM_VIDEO_CAPTION_LIMIT:
            caption = caption[:TELEGRAM_VIDEO_CAPTION_LIMIT]
        sent = await deliver_generated_video(chat_id, job, caption=caption)
        if not sent:
            logger.warning(
                "preview_video_not_delivered",
                extra={"order_id": order.id, "job_id": job.job_id},
            )
        await send_message(
            chat_id,
            preview_sales_copy(order),
            reply_markup=_kb_after_preview(_price_label(order)),
        )
        return

    order.full_status = "done"
    order.full_url = job.result_url
    order.status = OrderStatus.FULL_DONE.value
    set_user_state(db, user.id, UserState.END, order.id)
    db.commit()
    sent = await deliver_generated_video(
        chat_id,
        job,
        caption="🎉 Ваше видеопоздравление готово!",
    )
    if not sent:
        logger.warning("full_video_not_delivered", extra={"order_id": order.id, "job_id": job.job_id})
    await send_message(chat_id, "Хотите сделать ещё одно поздравление? Напишите /start")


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
            user = db.get(User, user_id)
            if not order or not user:
                return

            if job.status == "done":
                await _handle_generation_ready(chat_id, order, job, user, db, kind)
                return

            if job.status == "failed":
                if kind == "preview":
                    if user.free_preview_count and user.free_preview_count > 0:
                        user.free_preview_count -= 1
                    order.preview_status = "failed"
                    order.status = OrderStatus.PREVIEW_FAILED.value
                    db.commit()
                    await send_message(
                        chat_id,
                        f"{PREVIEW_FAILED_USER_MESSAGE}\n"
                        "Можно нажать «Сделать видеопробу» ещё раз или написать «повторить».",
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


# ── Launch helpers ────────────────────────────────────────────────────────────

def _approved_full_script(order: VideoOrder) -> str:
    approved = (order.description_final or "").strip()
    if len(approved.split()) >= 12:
        return approved
    generated = ai_service.generate_script(order, is_preview=False)
    store_approved_script(order, generated)
    return (order.description_final or generated).strip()


def _launch_full(order: VideoOrder, user_id: int, chat_id: int, db: Session) -> None:
    """Start paid full-video generation without creating a new charge."""
    text_for_full = _approved_full_script(order)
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


def _launch_preview(order: VideoOrder, user: User, chat_id: int, db: Session) -> bool:
    """Start the free 4s video teaser if the user still has quota."""
    if not preview_available(user):
        return False
    if order.preview_job_id and order.preview_status in {"queued", "processing", "done"}:
        return False
    hook = (order.preview_text or "").strip()
    if not hook:
        store_approved_script(order, _approved_full_script(order))
        hook = (order.preview_text or order.description_final or "").strip()
    preview_job = generation_service.start_job(
        order.id, hook, kind="preview",
        avatar_id=order.avatar, voice_id=order.voice,
    )
    order.preview_job_id = preview_job.job_id
    order.preview_status = "queued"
    order.preview_attempts = int(order.preview_attempts or 0) + 1
    order.status = OrderStatus.PREVIEW_QUEUED.value
    user.free_preview_count = int(user.free_preview_count or 0) + 1
    db.commit()
    set_user_state(db, user.id, UserState.PREVIEW_WAIT, order.id)
    db.commit()
    _start_notify_task(chat_id, order.id, preview_job.job_id, user.id, "preview")
    return True


async def present_full_script(
    order: VideoOrder,
    user: User,
    chat_id: int,
    db: Session,
    *,
    regenerate: bool = False,
    extra_instruction: str = "",
    replacement: str | None = None,
) -> None:
    if replacement is not None:
        store_approved_script(order, replacement)
    elif regenerate or extra_instruction or not (order.description_final or "").strip():
        generated = ai_service.generate_script(
            order,
            is_preview=False,
            extra_user_instruction=extra_instruction,
        )
        store_approved_script(order, generated)
    else:
        store_approved_script(order, order.description_final or "")
    db.commit()
    set_user_state(db, user.id, UserState.SCRIPT_REVIEW, order.id)
    db.commit()
    available = preview_available(user)
    await send_message(
        chat_id,
        script_review_copy(order, preview_available_flag=available),
        reply_markup=_kb_script_review(preview_available=available, price_label=_price_label(order)),
    )


async def _start_payment(order: VideoOrder, user_id: int, chat_id: int, db: Session) -> None:
    order.status = OrderStatus.PAYMENT_WAIT.value
    order.telegram_invoice_payload = f"order:{order.id}"
    db.commit()
    set_user_state(db, user_id, UserState.PAYMENT_WAIT, order.id)
    db.commit()
    await send_invoice(
        chat_id=chat_id,
        payload=order.telegram_invoice_payload,
        title="Финальное видеопоздравление с AI-аватаром",
        description="Полный ролик 16 секунд без водяного знака, с утверждённым текстом",
        amount=order.price_minor_units,
    )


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
        return _after_character_ready(order)
    if current == UserState.PHOTO_WAIT:
        return current, _photo_prompt()
    if current == UserState.VOICE:
        skip_words = {"дальше", "пропустить", "ok", "ок", "далее", "продолжить", "любой"}
        if provider_generates_native_audio():
            photo = is_custom_photo_avatar(order.avatar)
            if text.strip().lower() in skip_words:
                apply_veo_delivery(order, default_veo_delivery(photo=photo))
                return UserState.DESCRIPTION, _q(UserState.DESCRIPTION.value)
            profile = resolve_veo_delivery_from_text(text, photo=photo)
            if not profile:
                return current, (
                    "Не распознал выбор. Нажмите кнопку или напишите номер:\n\n"
                    + voice_step_prompt(order)
                )
            apply_veo_delivery(order, profile)
            return UserState.DESCRIPTION, _q(UserState.DESCRIPTION.value)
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
        order.description_raw = safe_text
        order.description_final = safe_text
        return UserState.SCRIPT_REVIEW, "Готовлю полный текст поздравления — без генерации видео."
    if current in (UserState.SCRIPT_REVIEW, UserState.ADJUST_TEXT):
        return current, text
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

    await answer_callback_query(cb_id)

    user = get_or_create_user(
        db,
        telegram_user_id=tg_user["id"],
        username=tg_user.get("username"),
        first_name=tg_user.get("first_name"),
    )
    state_model = ensure_user_state(db, user.id)

    if data == "menu:start":
        await _resume_or_start_greeting(db, user, chat_id, state_model)
        return
    if data == "menu:new":
        await _start_fresh_greeting(db, user, chat_id, force_new=True)
        return

    order = get_active_or_create_order(db, user.id, chat_id)

    if not order.telegram_chat_id:
        order.telegram_chat_id = chat_id
    if not state_model.order_id:
        state_model.order_id = order.id
        db.commit()
        db.refresh(state_model)

    if data in _CB_ASK_TEXT:
        prompts = {
            "rec:custom": "Опишите кому адресовано поздравление (например: другу детства, тёте из Самары):",
            "occ:custom": "Опишите повод (например: защита диссертации, первый день на новой работе):",
        }
        await send_message(chat_id, prompts.get(data, "Введите свой вариант:"))
        return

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
                next_state, reply = _after_character_ready(order)
                set_user_state(db, user.id, next_state, order.id)
                db.commit()
                prefix = f"Аватар выбран: {av.name}\n\n"
                kb = _kb_for_state(next_state.value, order=order)
                await send_message(chat_id, prefix + reply, reply_markup=kb)
        return

    if data.startswith("vv:") or data.startswith("vm:"):
        profile = resolve_veo_delivery(data) or resolve_veo_delivery_from_text(
            data, photo=is_custom_photo_avatar(order.avatar)
        )
        if not profile:
            await send_message(chat_id, voice_step_prompt(order), reply_markup=voice_step_keyboard(order))
            return
        apply_veo_delivery(order, profile)
        db.commit()
        set_user_state(db, user.id, UserState.DESCRIPTION, order.id)
        db.commit()
        await send_message(
            chat_id,
            f"Подача выбрана: {profile.label}\n\n" + _q(UserState.DESCRIPTION.value),
        )
        return

    if data.startswith("vo:"):
        val = data[3:]
        if val == "skip":
            if provider_generates_native_audio():
                apply_veo_delivery(
                    order,
                    default_veo_delivery(photo=is_custom_photo_avatar(order.avatar)),
                )
                db.commit()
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

    if data == "scr:preview":
        if order.preview_status in {"queued", "processing"}:
            await send_message(chat_id, "⏳ Видеопроба уже готовится. Пришлю ролик сам, как будет готово.")
            return
        if not preview_available(user):
            await send_message(
                chat_id,
                "Бесплатная видеопроба уже использована. Текст можно править дальше — "
                f"полный ролик 16 секунд откроется после оплаты ({_price_label(order)}).",
                reply_markup=_kb_script_review(
                    preview_available=False,
                    price_label=_price_label(order),
                ),
            )
            return
        started = _launch_preview(order, user, chat_id, db)
        if started:
            await send_message(
                chat_id,
                "⏳ Делаю 4-секундную видеопробу персонажа — обычно 1–3 минуты.\n"
                "Я пришлю ролик сам, ждать здесь не нужно 👌",
            )
        else:
            await send_message(chat_id, "Видеопроба уже готовится или готова выше ☝️")
        return

    if data == "scr:edit":
        set_user_state(db, user.id, UserState.SCRIPT_REVIEW, order.id)
        db.commit()
        await send_message(chat_id, _SCRIPT_EDIT_PROMPT)
        return

    if data == "scr:regen":
        await present_full_script(order, user, chat_id, db, regenerate=True)
        return

    if data in {"scr:pay", "adj:pay"}:
        await _start_payment(order, user.id, chat_id, db)
        return

    if data == "adj:redo":
        set_user_state(db, user.id, UserState.SCRIPT_REVIEW, order.id)
        db.commit()
        note = ""
        if not preview_available(user):
            note = (
                "\n\nБесплатная видеопроба уже использована — после правок можно сразу "
                f"оплатить полный ролик ({_price_label(order)})."
            )
        await send_message(
            chat_id,
            _SCRIPT_EDIT_PROMPT + note,
            reply_markup=_kb_script_review(
                preview_available=preview_available(user),
                price_label=_price_label(order),
            ),
        )
        return

    if data in _CB_TEXT_MAP:
        mapped_text = _CB_TEXT_MAP[data]
        next_state, reply = _transition_text_input(order, state_model, mapped_text)
        step_entries.labels(step=next_state.value).inc()

        if next_state == UserState.SCRIPT_REVIEW:
            db.commit()
            await send_message(chat_id, reply)
            await present_full_script(order, user, chat_id, db, regenerate=True)
            return

        db.commit()
        set_user_state(db, user.id, next_state, order.id)
        db.commit()
        kb = _resume_keyboard(next_state.value, user, order)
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

    if message.get("successful_payment"):
        order = get_active_or_create_order(db, user.id, chat_id)
        if not order.telegram_chat_id:
            order.telegram_chat_id = chat_id
        if not state_model.order_id:
            state_model.order_id = order.id
            db.commit()
            db.refresh(state_model)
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
            "✅ Оплата подтверждена! Запускаю полный ролик 16 секунд — обычно 1–5 минут.\n"
            "Пришлю видео, как только будет готово 🎬",
        )
        _launch_full(order, user.id, chat_id, db)
        return {"ok": True}

    command = parse_bot_command(text)
    if command == "help":
        await send_message(chat_id, _HELP, reply_markup=_kb_start_greeting())
        return {"ok": True}
    if command == "price":
        price_label = format_price_rub(settings.order_price_minor_units)
        await send_message(chat_id, _price_copy(price_label), reply_markup=_kb_start_greeting())
        return {"ok": True}
    if command == "status":
        latest = get_latest_order(db, user.id)
        if not latest:
            await send_message(chat_id, _NO_ORDERS_YET, reply_markup=_kb_start_greeting())
            return {"ok": True}
        status_text, status_kb = order_status_reply(latest, state_model.state)
        await send_message(chat_id, status_text, reply_markup=status_kb)
        return {"ok": True}
    if command == "new":
        await _start_fresh_greeting(db, user, chat_id, force_new=True)
        return {"ok": True}
    if command == "start":
        await _resume_or_start_greeting(db, user, chat_id, state_model)
        return {"ok": True}

    order = get_active_or_create_order(db, user.id, chat_id)
    if not order.telegram_chat_id:
        order.telegram_chat_id = chat_id
    if not state_model.order_id:
        state_model.order_id = order.id
        db.commit()
        db.refresh(state_model)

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
            next_state, reply = _after_character_ready(order)
            set_user_state(db, user.id, next_state, order.id)
            db.commit()
            prefix = "Фото получено!\n\n"
            await send_message(
                chat_id,
                prefix + reply,
                reply_markup=_kb_for_state(next_state.value, order=order),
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
            if preview_available(user):
                await send_message(chat_id, "⏳ Запускаю видеопробу ещё раз.")
                _launch_preview(order, user, chat_id, db)
            else:
                await send_message(
                    chat_id,
                    "Бесплатная видеопроба уже использована. Можно оплатить полный ролик.",
                    reply_markup=_kb_script_review(
                        preview_available=False,
                        price_label=_price_label(order),
                    ),
                )
            return {"ok": True}

    if low in ("заново", "начать заново", "restart"):
        await _start_fresh_greeting(db, user, chat_id, force_new=True)
        return {"ok": True}

    if low == "оплатить":
        step_entries.labels(step=UserState.PAYMENT_WAIT.value).inc()
        await _start_payment(order, user.id, chat_id, db)
        return {"ok": True}

    if current_state in (UserState.SCRIPT_REVIEW, UserState.ADJUST_TEXT) and text:
        if looks_like_full_script(text):
            await present_full_script(order, user, chat_id, db, replacement=text)
        else:
            await present_full_script(order, user, chat_id, db, extra_instruction=text, regenerate=True)
        return {"ok": True}

    if current_state == UserState.PREVIEW_WAIT:
        if order.preview_job_id:
            job = generation_service.get_job(order.preview_job_id)
            if job and job.status == "done":
                if order.preview_status == "done":
                    await send_message(chat_id, "Превью уже отправлено выше ☝️")
                    return {"ok": True}
                await _handle_generation_ready(chat_id, order, job, user, db, "preview")
                return {"ok": True}
            if job and job.status == "failed":
                if user.free_preview_count and user.free_preview_count > 0:
                    user.free_preview_count -= 1
                order.preview_status = "failed"
                order.status = OrderStatus.PREVIEW_FAILED.value
                db.commit()
                await send_message(
                    chat_id,
                    f"{PREVIEW_FAILED_USER_MESSAGE}\nМожно написать «повторить» или поправить текст.",
                )
                set_user_state(db, user.id, UserState.SCRIPT_REVIEW, order.id)
                db.commit()
                return {"ok": True}
        await send_message(chat_id, "⏳ Ещё генерируется, обычно 1–3 минуты. Пришлю видео сам, как будет готово!")
        return {"ok": True}

    if current_state == UserState.FULL_WAIT and order.full_job_id:
        job = generation_service.get_job(order.full_job_id)
        if not job or job.status in ("queued", "processing"):
            await send_message(chat_id, "⏳ Финальное видео ещё рендерится — скоро пришлю ролик!")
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
        await _handle_generation_ready(chat_id, order, job, user, db, "full")
        return {"ok": True}

    next_state, reply = _transition_text_input(order, state_model, text)
    step_entries.labels(step=next_state.value).inc()
    if next_state == current_state:
        step_drops.labels(step=current_state.value).inc()

    if next_state == UserState.SCRIPT_REVIEW and current_state == UserState.DESCRIPTION:
        db.commit()
        await send_message(chat_id, reply)
        await present_full_script(order, user, chat_id, db, regenerate=True)
        return {"ok": True}

    db.commit()
    set_user_state(db, user.id, next_state, order.id)
    logger.info("state_transition", extra={"order_id": order.id})
    kb = _resume_keyboard(next_state.value, user, order)
    await send_message(chat_id, reply, reply_markup=kb)
    return {"ok": True}
