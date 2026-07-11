from typing import Any

import httpx

from comm_gateway.config import (
    TELEGRAM_BOT_TOKEN,
)


def telegram_api_url(method: str) -> str:
    return f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"


def normalize_telegram_update(payload: dict[str, Any]) -> dict[str, Any]:
    message = payload.get("message") or {}
    sender = message.get("from") or {}
    chat = message.get("chat") or {}

    text = message.get("text") or message.get("caption") or ""

    attachments: list[dict[str, Any]] = []

    document = message.get("document")
    if document:
        attachments.append(
            {
                "type": "document",
                "file_id": document.get("file_id"),
                "file_name": document.get("file_name"),
                "mime_type": document.get("mime_type"),
                "file_size": document.get("file_size"),
            }
        )

    return {
        "channel": "telegram",
        "source_message_id": str(
            message.get("message_id")
            or payload.get("update_id")
            or "unknown"
        ),
        "sender": {
            "sender_id": str(sender.get("id") or "unknown"),
            "sender_name": " ".join(
                part
                for part in [
                    sender.get("first_name"),
                    sender.get("last_name"),
                ]
                if part
            ) or sender.get("username"),
            "username": sender.get("username"),
        },
        "conversation_id": str(chat.get("id") or "unknown"),
        "content_type": "mixed" if attachments and text else (
            "file" if attachments else "text"
        ),
        "text": text,
        "attachments": attachments,
        "metadata": {
            "telegram_update_id": payload.get("update_id"),
            "telegram_chat_type": chat.get("type"),
            "telegram_chat_id": chat.get("id"),
        },
    }


async def send_telegram_message(
    chat_id: str | int,
    text: str,
    reply_markup: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not TELEGRAM_BOT_TOKEN:
        return {
            "status": "blocked",
            "reason": "telegram_bot_token_missing",
        }

    request_payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
    }

    if reply_markup is not None:
        request_payload["reply_markup"] = reply_markup

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            telegram_api_url("sendMessage"),
            json=request_payload,
        )

    try:
        body = response.json()
    except ValueError:
        body = {"raw": response.text}

    return {
        "status_code": response.status_code,
        "response": body,
    }
