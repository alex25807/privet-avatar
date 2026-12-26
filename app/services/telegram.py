import json
import logging
from pathlib import Path

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

TELEGRAM_VIDEO_CAPTION_LIMIT = 1024

BOT_COMMANDS = [
    {"command": "start", "description": "Создать видеопоздравление"},
    {"command": "new", "description": "Начать поздравление заново"},
    {"command": "status", "description": "Статус последнего заказа"},
    {"command": "price", "description": "Цена и что входит в ролик"},
    {"command": "help", "description": "Как работает бот"},
]


def _api_url(method: str) -> str:
    return f"{settings.telegram_api_base}/bot{settings.telegram_bot_token}/{method}"


def _telegram_stub_enabled() -> bool:
    return settings.telegram_stub_mode or settings.telegram_bot_token == "replace_me"


def bot_menu_registration_enabled() -> bool:
    token = (settings.telegram_bot_token or "").strip()
    return (not settings.telegram_stub_mode) and bool(token) and token != "replace_me"


async def _post_telegram_method(method: str, body: dict) -> bool:
    """POST a Bot API method. Returns False on HTTP/API failure; never raises."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(_api_url(method), json=body)
        if response.status_code >= 400:
            logger.warning(
                "telegram_api_call_failed",
                extra={
                    "method": method,
                    "status_code": response.status_code,
                    "body": response.text[:200],
                },
            )
            return False
        data = response.json()
        if isinstance(data, dict) and data.get("ok") is False:
            logger.warning(
                "telegram_api_call_rejected",
                extra={"method": method, "description": str(data.get("description", ""))[:200]},
            )
            return False
        return True
    except Exception:
        logger.warning("telegram_api_call_error", extra={"method": method}, exc_info=True)
        return False


async def set_my_commands(commands: list[dict] | None = None) -> bool:
    return await _post_telegram_method("setMyCommands", {"commands": commands or BOT_COMMANDS})


async def set_chat_menu_button() -> bool:
    return await _post_telegram_method("setChatMenuButton", {"menu_button": {"type": "commands"}})


async def register_bot_menu() -> None:
    """Populate the Telegram ≡ Меню button. Logs a warning on failure; never raises."""
    if not bot_menu_registration_enabled():
        logger.info("telegram_register_bot_menu_skipped")
        return
    commands_ok = False
    menu_ok = False
    try:
        commands_ok = await set_my_commands()
        if not commands_ok:
            logger.warning("telegram_set_my_commands_failed")
    except Exception:
        logger.warning("telegram_set_my_commands_failed", exc_info=True)
    try:
        menu_ok = await set_chat_menu_button()
        if not menu_ok:
            logger.warning("telegram_set_chat_menu_button_failed")
    except Exception:
        logger.warning("telegram_set_chat_menu_button_failed", exc_info=True)
    if commands_ok and menu_ok:
        logger.info("telegram_bot_menu_registered")


async def send_message(
    chat_id: int,
    text: str,
    reply_markup: dict | None = None,
    parse_mode: str | None = None,
) -> None:
    if _telegram_stub_enabled():
        logger.info("telegram_stub_send_message", extra={"chat_id": chat_id})
        return
    body: dict = {"chat_id": chat_id, "text": text}
    if reply_markup:
        body["reply_markup"] = reply_markup
    if parse_mode:
        body["parse_mode"] = parse_mode
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(_api_url("sendMessage"), json=body)
        if response.status_code >= 400:
            logger.warning(
                "telegram_send_message_failed",
                extra={"status_code": response.status_code, "body": response.text[:200]},
            )


async def answer_callback_query(callback_query_id: str, text: str | None = None) -> None:
    if _telegram_stub_enabled():
        return
    body: dict = {"callback_query_id": callback_query_id}
    if text:
        body["text"] = text
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(_api_url("answerCallbackQuery"), json=body)
        if response.status_code >= 400:
            logger.warning(
                "telegram_answer_callback_failed",
                extra={"status_code": response.status_code},
            )


def _public_https_video_url(url: str | None) -> str | None:
    """Telegram can fetch remote files only from a public https URL."""
    if not url:
        return None
    candidate = url.strip()
    lower = candidate.lower()
    if not lower.startswith("https://"):
        return None
    if "localhost" in lower or "127.0.0.1" in lower or "0.0.0.0" in lower:
        return None
    if "/api/videos/" in lower and "localhost" in lower:
        return None
    return candidate


async def _post_send_video_multipart(
    chat_id: int,
    path: Path,
    caption: str | None,
    reply_markup: dict | None,
) -> bool:
    data: dict[str, str] = {"chat_id": str(chat_id), "supports_streaming": "true"}
    if caption:
        data["caption"] = caption[:TELEGRAM_VIDEO_CAPTION_LIMIT]
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            with path.open("rb") as handle:
                files = {"video": (path.name, handle, "video/mp4")}
                response = await client.post(_api_url("sendVideo"), data=data, files=files)
        if response.status_code >= 400:
            logger.warning(
                "telegram_send_video_failed",
                extra={
                    "status_code": response.status_code,
                    "body": response.text[:300],
                    "mode": "multipart",
                    "path": str(path),
                },
            )
            return False
        logger.info(
            "telegram_send_video_ok",
            extra={"chat_id": chat_id, "mode": "multipart", "path": str(path)},
        )
        return True
    except Exception:
        logger.exception("telegram_send_video_multipart_error", extra={"path": str(path), "chat_id": chat_id})
        return False


async def _post_send_video_url(
    chat_id: int,
    video_url: str,
    caption: str | None,
    reply_markup: dict | None,
) -> bool:
    body: dict = {"chat_id": chat_id, "video": video_url, "supports_streaming": True}
    if caption:
        body["caption"] = caption[:TELEGRAM_VIDEO_CAPTION_LIMIT]
    if reply_markup:
        body["reply_markup"] = reply_markup
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(_api_url("sendVideo"), json=body)
        if response.status_code >= 400:
            logger.warning(
                "telegram_send_video_failed",
                extra={
                    "status_code": response.status_code,
                    "body": response.text[:300],
                    "mode": "url",
                    "url": video_url[:200],
                },
            )
            return False
        logger.info("telegram_send_video_ok", extra={"chat_id": chat_id, "mode": "url"})
        return True
    except Exception:
        logger.exception("telegram_send_video_url_error", extra={"url": video_url[:200], "chat_id": chat_id})
        return False


async def send_video(
    chat_id: int,
    *,
    video_path: str | Path | None = None,
    video_url: str | None = None,
    caption: str | None = None,
    reply_markup: dict | None = None,
) -> bool:
    """Send an MP4 to Telegram.

    Local files are uploaded as multipart ``sendVideo``. Public https URLs are a
    fallback. Captions longer than 1024 characters go out as a follow-up message
    so the video still delivers.
    """
    caption_text = (caption or "").strip()
    overflow: str | None = None
    video_caption = caption_text or None
    markup_on_video = reply_markup
    if len(caption_text) > TELEGRAM_VIDEO_CAPTION_LIMIT:
        video_caption = None
        overflow = caption_text
        markup_on_video = None

    path = Path(video_path) if video_path else None
    if path is not None and not path.is_file():
        logger.warning("telegram_send_video_missing_file", extra={"path": str(path), "chat_id": chat_id})
        path = None

    if _telegram_stub_enabled():
        logger.info(
            "telegram_stub_send_video",
            extra={
                "chat_id": chat_id,
                "path": str(path) if path else None,
                "url": video_url,
                "has_file": bool(path),
            },
        )
        if overflow:
            await send_message(chat_id, overflow, reply_markup=reply_markup)
        return bool(path or video_url)

    uploaded = False
    if path is not None:
        uploaded = await _post_send_video_multipart(chat_id, path, video_caption, markup_on_video)
        if not uploaded:
            logger.warning(
                "telegram_send_video_multipart_rejected",
                extra={"chat_id": chat_id, "path": str(path)},
            )

    public_url = _public_https_video_url(video_url)
    if not uploaded and public_url:
        uploaded = await _post_send_video_url(chat_id, public_url, video_caption, markup_on_video)
        if not uploaded:
            logger.warning(
                "telegram_send_video_url_rejected",
                extra={"chat_id": chat_id, "url": public_url[:200]},
            )

    if overflow:
        await send_message(chat_id, overflow, reply_markup=reply_markup)
        return uploaded

    if uploaded:
        return True

    fallback = "Видео готово, но Telegram не принял файл. Мы уже разбираемся."
    if video_url:
        fallback = f"{fallback}\n{video_url}"
    await send_message(chat_id, fallback, reply_markup=reply_markup)
    return False


async def send_invoice(chat_id: int, payload: str, title: str, description: str, amount: int) -> None:
    if _telegram_stub_enabled() or settings.telegram_provider_token == "replace_me":
        logger.info("telegram_stub_send_invoice", extra={"chat_id": chat_id, "amount": amount})
        return
    body = {
        "chat_id": chat_id,
        "title": title,
        "description": description,
        "payload": payload,
        "provider_token": settings.telegram_provider_token,
        "currency": "RUB",
        "prices": [{"label": "Avatar video", "amount": amount}],
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(_api_url("sendInvoice"), json=body)
        if response.status_code >= 400:
            logger.warning("telegram_send_invoice_failed", extra={"status_code": response.status_code})


def extract_photo_file_id(message: dict) -> str | None:
    """Pick the largest Telegram photo (or an image document) from a message."""
    photos = message.get("photo") or []
    if isinstance(photos, list) and photos:
        best = max(photos, key=lambda item: int(item.get("file_size") or item.get("width") or 0))
        file_id = best.get("file_id")
        if isinstance(file_id, str) and file_id:
            return file_id
    document = message.get("document") or {}
    mime = str(document.get("mime_type") or "")
    file_id = document.get("file_id")
    if mime.startswith("image/") and isinstance(file_id, str) and file_id:
        return file_id
    return None


async def download_telegram_file(file_id: str) -> tuple[bytes, str | None]:
    """Download a Telegram file by file_id. Returns (bytes, mime_hint)."""
    if _telegram_stub_enabled():
        raise RuntimeError("telegram file download is unavailable in stub mode")
    async with httpx.AsyncClient(timeout=30.0) as client:
        meta = await client.get(_api_url("getFile"), params={"file_id": file_id})
        if meta.status_code >= 400:
            raise RuntimeError(f"telegram getFile failed: {meta.status_code}")
        body = meta.json()
        result = body.get("result") if isinstance(body, dict) else None
        file_path = result.get("file_path") if isinstance(result, dict) else None
        if not file_path:
            raise RuntimeError("telegram getFile returned no file_path")
        file_url = f"{settings.telegram_api_base}/file/bot{settings.telegram_bot_token}/{file_path}"
        response = await client.get(file_url)
        if response.status_code >= 400 or not response.content:
            raise RuntimeError(f"telegram file download failed: {response.status_code}")
        mime = None
        lower = str(file_path).lower()
        if lower.endswith((".jpg", ".jpeg")):
            mime = "image/jpeg"
        elif lower.endswith(".png"):
            mime = "image/png"
        elif lower.endswith(".webp"):
            mime = "image/webp"
        return response.content, mime


async def answer_pre_checkout_query(pre_checkout_query_id: str, ok: bool, error_message: str | None = None) -> None:
    if _telegram_stub_enabled():
        logger.info("telegram_stub_pre_checkout", extra={"ok": ok})
        return
    body = {"pre_checkout_query_id": pre_checkout_query_id, "ok": ok}
    if error_message:
        body["error_message"] = error_message
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(_api_url("answerPreCheckoutQuery"), json=body)
        if response.status_code >= 400:
            logger.warning("telegram_pre_checkout_failed", extra={"status_code": response.status_code})
