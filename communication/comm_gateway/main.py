from typing import Any

from fastapi import FastAPI, Header, HTTPException

from comm_gateway.config import (
    COMM_ENV,
    HERMES_BASE_URL,
    HERMES_COMM_SHARED_SECRET,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_WEBHOOK_SECRET,
)
from comm_gateway.idempotency import claim_message
from comm_gateway.queue import get_channel, publish_intake
from comm_gateway.ratelimit import RateLimitMiddleware
from comm_gateway.telegram import normalize_telegram_update


app = FastAPI(
    title="Jobfynder COMM Gateway",
    version="0.1.0",
)

# Per-IP, per-path sliding window. The Telegram webhook is the noisiest
# legitimate path (bursts during high message volume) so it gets a wider
# allowance than the read-only status endpoints, which have no legitimate
# reason to be called more than a handful of times a minute.
app.add_middleware(RateLimitMiddleware, limit=120, window_seconds=60)


@app.on_event("startup")
async def declare_queue_topology() -> None:
    # Declares the intake/retry/dead-letter exchanges and queues so they
    # exist before the first webhook arrives, even if the worker process
    # hasn't started yet (declarations are idempotent -- the worker
    # declares the same topology on its own startup too).
    await get_channel()


@app.get("/health")
def health() -> dict:
    return {
        "status": "healthy",
        "service": "jobfynder-comm-gateway",
        "environment": COMM_ENV,
    }


@app.get("/providers/telegram/status")
def telegram_status() -> dict:
    return {
        "provider": "telegram",
        "configured": bool(
            TELEGRAM_BOT_TOKEN
            and TELEGRAM_WEBHOOK_SECRET
            and HERMES_COMM_SHARED_SECRET
        ),
        "has_bot_token": bool(TELEGRAM_BOT_TOKEN),
        "has_webhook_secret": bool(TELEGRAM_WEBHOOK_SECRET),
        "has_hermes_secret": bool(HERMES_COMM_SHARED_SECRET),
        "hermes_base_url": HERMES_BASE_URL,
    }


@app.post("/providers/telegram/webhook")
async def telegram_webhook(
    payload: dict[str, Any],
    x_telegram_bot_api_secret_token: str | None = Header(None),
) -> dict[str, Any]:
    if not TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=503,
            detail="telegram_webhook_secret_not_configured",
        )

    if x_telegram_bot_api_secret_token != TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=403,
            detail="invalid_telegram_webhook_secret",
        )

    normalized = normalize_telegram_update(payload)

    # Added 2026-08-21. Telegram retries a webhook delivery on timeout;
    # this claim is atomic (Redis SETNX+EX) so a retried delivery is
    # acknowledged without being processed (or queued) a second time.
    is_new = await claim_message(
        channel=normalized["channel"],
        source_message_id=normalized["source_message_id"],
    )

    if not is_new:
        return {
            "status": "duplicate",
            "normalized": normalized,
        }

    message = payload.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    if chat_id is None:
        # No chat to reply to -- nothing useful to queue.
        return {
            "status": "ignored",
            "reason": "no_chat_id",
            "normalized": normalized,
        }

    # Added 2026-08-21. Processing (the call to Hermes and the reply
    # delivery) now happens in a separate worker process consuming this
    # queue -- see comm_gateway/worker.py. This request acknowledges
    # Telegram immediately rather than waiting on the full round-trip,
    # and a transient Hermes failure is retried by the worker instead of
    # silently failing this one request.
    await publish_intake(
        {
            "normalized": normalized,
            "chat_id": chat_id,
            "retry_count": 0,
        }
    )

    return {
        "status": "queued",
        "normalized": normalized,
    }
