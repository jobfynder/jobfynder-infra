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
from comm_gateway.telegram import (
    normalize_telegram_update,
    send_telegram_message,
)


app = FastAPI(
    title="Jobfynder COMM Gateway",
    version="0.1.0",
)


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

    outbound_result = None

    if chat_id is not None:
        status_code = hermes_result.get("status_code")
        response = hermes_result.get("response") or {}

        if status_code == 200:
            draft_type = response.get("draft_object_type")
            document_kind = response.get("document_kind")

            reply_text = (
                f"Jobfynder received your {document_kind or 'submission'}."
            )

            if draft_type:
                reply_text += f"\nDraft created: {draft_type}"

            outbound_result = await send_telegram_message(
                chat_id=chat_id,
                text=reply_text,
            )
        else:
            outbound_result = await send_telegram_message(
                chat_id=chat_id,
                text="Jobfynder could not process this message. Please try again.",
            )

    return {
        "status": "processed",
        "normalized": normalized,
        "hermes": hermes_result,
        "telegram_outbound": outbound_result,
    }
