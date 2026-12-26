"""
Telegram long-polling service for local development.

Instead of waiting for Telegram to POST a webhook (which requires a public URL),
this background task calls getUpdates in a loop, then processes each update
using the same logic as the webhook endpoint.
"""

import asyncio
import logging

import httpx

from app.config import settings
from app.db import SessionLocal
from app.services.telegram import register_bot_menu

logger = logging.getLogger(__name__)

_POLL_TIMEOUT = 30       # seconds Telegram holds connection open waiting for new messages
_POLL_RETRY_MIN = 5      # initial retry delay after error
_POLL_RETRY_MAX = 300    # cap: 5 minutes between retries when Telegram is unreachable

# In-memory dedup: remember the last N processed update_ids so that a quick
# restart doesn't cause the same message to be handled twice.
_SEEN_UPDATE_IDS: set[int] = set()
_SEEN_MAX = 2000  # keep at most this many IDs to bound memory usage


def _api(method: str) -> str:
    return f"{settings.telegram_api_base}/bot{settings.telegram_bot_token}/{method}"


async def _delete_webhook(client: httpx.AsyncClient) -> None:
    try:
        resp = await client.post(_api("deleteWebhook"), json={"drop_pending_updates": False})
        data = resp.json()
        logger.info("telegram_delete_webhook", extra={"result": data.get("result")})
    except Exception:
        logger.exception("telegram_delete_webhook_failed")


async def _process_update(update: dict) -> None:
    """Process a single Telegram update using the same handler as the webhook endpoint."""
    # Import here to avoid circular dependency at module load time.
    from app.api.telegram import telegram_webhook  # noqa: PLC0415

    db = SessionLocal()
    try:
        # Pass the configured secret so the webhook handler's auth check passes for internal calls.
        await telegram_webhook(
            update=update,
            db=db,
            x_telegram_bot_api_secret_token=settings.telegram_webhook_secret or None,
        )
    except Exception:
        logger.exception("telegram_poller_update_error", extra={"update_id": update.get("update_id")})
    finally:
        db.close()


async def run_poller() -> None:
    """Long-polling loop. Runs until the process exits."""
    if settings.telegram_stub_mode:
        logger.info("telegram_poller_skipped: stub_mode is enabled")
        return
    if not settings.telegram_bot_token or settings.telegram_bot_token == "replace_me":
        logger.info("telegram_poller_skipped: no bot token configured")
        return

    logger.info("telegram_poller_starting")
    offset = 0
    retry_delay = _POLL_RETRY_MIN

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=8.0, read=_POLL_TIMEOUT + 5, write=8.0, pool=5.0)
    ) as client:
        await _delete_webhook(client)
        await register_bot_menu()

        while True:
            try:
                resp = await client.get(
                    _api("getUpdates"),
                    params={"offset": offset, "timeout": _POLL_TIMEOUT, "allowed_updates": '["message","callback_query"]'},
                )
                if resp.status_code == 409:
                    logger.warning("telegram_poller_conflict_409: another webhook may be set; retrying in 30s")
                    await asyncio.sleep(30)
                    await _delete_webhook(client)
                    continue
                if resp.status_code >= 400:
                    logger.warning("telegram_poller_http_error", extra={"status": resp.status_code})
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, _POLL_RETRY_MAX)
                    continue

                # Successful response — reset backoff
                retry_delay = _POLL_RETRY_MIN

                data = resp.json()
                updates: list[dict] = data.get("result", [])
                for update in updates:
                    update_id: int = update.get("update_id", 0)
                    if update_id in _SEEN_UPDATE_IDS:
                        logger.debug("telegram_poller_skip_duplicate", extra={"update_id": update_id})
                        offset = update_id + 1
                        continue
                    await _process_update(update)
                    _SEEN_UPDATE_IDS.add(update_id)
                    if len(_SEEN_UPDATE_IDS) > _SEEN_MAX:
                        oldest = sorted(_SEEN_UPDATE_IDS)[: _SEEN_MAX // 4]
                        for oid in oldest:
                            _SEEN_UPDATE_IDS.discard(oid)
                    offset = update_id + 1

            except asyncio.CancelledError:
                logger.info("telegram_poller_stopped")
                return
            except Exception:
                logger.exception("telegram_poller_error")
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, _POLL_RETRY_MAX)
