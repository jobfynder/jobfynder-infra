from typing import Any

from .telegram import send_telegram_message


TELEGRAM_SAFE_TEXT_LIMIT = 3800


def split_telegram_text(
    text: str,
    limit: int = TELEGRAM_SAFE_TEXT_LIMIT,
) -> list[str]:
    """Split text into Telegram-safe messages without losing content."""
    normalized = text.strip()

    if not normalized:
        return []

    if len(normalized) <= limit:
        return [normalized]

    chunks: list[str] = []
    remaining = normalized

    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break

        split_at = remaining.rfind("\n\n", 0, limit + 1)

        if split_at < limit // 2:
            split_at = remaining.rfind("\n", 0, limit + 1)

        if split_at < limit // 2:
            split_at = remaining.rfind(" ", 0, limit + 1)

        if split_at < limit // 2:
            split_at = limit

        chunk = remaining[:split_at].strip()

        if not chunk:
            chunk = remaining[:limit]
            split_at = limit

        chunks.append(chunk)
        remaining = remaining[split_at:].lstrip()

    return chunks


def _generic_success_message(response: dict[str, Any]) -> str:
    document_kind = response.get("document_kind")
    draft_type = response.get("draft_object_type")

    text = f"Jobfynder received your {document_kind or 'submission'}."

    if draft_type:
        text += f"\nDraft created: {draft_type}"

    return text


async def _send_safe_telegram_text(
    chat_id: str | int,
    text: str,
    reply_markup: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    # Reserve space for the "Part X/Y" prefix added to multipart
    # Telegram messages. This prevents the prefix from trimming content.
    chunks = split_telegram_text(
        text,
        limit=TELEGRAM_SAFE_TEXT_LIMIT - 100,
    )

    if not chunks:
        return []

    results: list[dict[str, Any]] = []
    total = len(chunks)

    for index, chunk in enumerate(chunks, start=1):
        message_text = chunk

        if total > 1:
            prefix = f"Part {index}/{total}\n\n"
            available = TELEGRAM_SAFE_TEXT_LIMIT - len(prefix)

            if len(message_text) > available:
                message_text = message_text[:available]

            message_text = prefix + message_text

        # Attach buttons only to the final part so old buttons do not appear
        # repeatedly on every chunk.
        chunk_reply_markup = (
            reply_markup
            if index == total
            else None
        )

        result = await send_telegram_message(
            chat_id=chat_id,
            text=message_text,
            reply_markup=chunk_reply_markup,
        )
        results.append(result)

    return results


async def deliver_hermes_telegram_response(
    chat_id: str | int,
    hermes_result: dict[str, Any],
) -> list[dict[str, Any]]:
    status_code = hermes_result.get("status_code")
    response = hermes_result.get("response") or {}

    if not isinstance(response, dict):
        response = {}

    if status_code != 200:
        return await _send_safe_telegram_text(
            chat_id=chat_id,
            text="Jobfynder could not process this message. Please try again.",
        )

    outbound_messages = response.get("outbound_messages")

    if isinstance(outbound_messages, list) and outbound_messages:
        results: list[dict[str, Any]] = []

        for outbound in outbound_messages:
            if not isinstance(outbound, dict):
                continue

            text = outbound.get("text")

            if not isinstance(text, str) or not text.strip():
                continue

            reply_markup = outbound.get("reply_markup")

            if not isinstance(reply_markup, dict):
                reply_markup = None

            # The current webhook chat is always authoritative. COMM does not
            # allow a downstream response to redirect to another chat.
            outbound_results = await _send_safe_telegram_text(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
            )
            results.extend(outbound_results)

        if results:
            return results

    return await _send_safe_telegram_text(
        chat_id=chat_id,
        text=_generic_success_message(response),
    )
