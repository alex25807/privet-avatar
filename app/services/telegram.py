import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def _api_url(method: str) -> str:
    return f"{settings.telegram_api_base}/bot{settings.telegram_bot_token}/{method}"


def _telegram_stub_enabled() -> bool:
    return settings.telegram_stub_mode or settings.telegram_bot_token == "replace_me"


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
