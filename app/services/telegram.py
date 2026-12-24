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
