from typing import Any

from fastapi import FastAPI, Header, HTTPException

from comm_gateway.config import (
    COMM_ENV,
    HERMES_BASE_URL,
    HERMES_COMM_SHARED_SECRET,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_WEBHOOK_SECRET,
)
from comm_gateway.hermes_client import send_to_hermes
from comm_gateway.ratelimit import RateLimitMiddleware
from comm_gateway.telegram_outbound import deliver_hermes_telegram_response
from comm_gateway.telegram import (
    normalize_telegram_update,
    send_telegram_message,
)


app = FastAPI(
    title="Jobfynder COMM Gateway",
    version="0.1.0",
)

# Per-IP, per-path sliding window. The Telegram webhook is the noisiest
# legitimate path (bursts during high message volume) so it gets a wider
# allowance than the read-only status endpoints, which have no legitimate
# reason to be called more than a handful of times a minute.
app.add_middleware(RateLimitMiddleware, limit=120, window_seconds=60)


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
    hermes_result = await send_to_hermes(normalized)

    message = payload.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")

    outbound_results: list[dict[str, Any]] = []

    if chat_id is not None:
        outbound_results = await deliver_hermes_telegram_response(
            chat_id=chat_id,
            hermes_result=hermes_result,
        )

    outbound_result = (
        outbound_results[0]
        if outbound_results
        else None
    )

    return {
        "status": "processed",
        "normalized": normalized,
        "hermes": hermes_result,
        "telegram_outbound": outbound_result,
        "telegram_outbound_messages": outbound_results,
    }
