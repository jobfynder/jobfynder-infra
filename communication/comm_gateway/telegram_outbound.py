from typing import Any

from .telegram import send_telegram_message


def _generic_success_message(response: dict[str, Any]) -> str:
    document_kind = response.get("document_kind")
    draft_type = response.get("draft_object_type")

    text = f"Jobfynder received your {document_kind or 'submission'}."

    if draft_type:
        text += f"\nDraft created: {draft_type}"

    return text


async def deliver_hermes_telegram_response(
    chat_id: str | int,
    hermes_result: dict[str, Any],
) -> list[dict[str, Any]]:
    status_code = hermes_result.get("status_code")
    response = hermes_result.get("response") or {}

    if not isinstance(response, dict):
        response = {}

    if status_code != 200:
        result = await send_telegram_message(
            chat_id=chat_id,
            text="Jobfynder could not process this message. Please try again.",
        )
        return [result]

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
            # allow a downstream response to redirect a message to another chat.
            result = await send_telegram_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
            )
            results.append(result)

        if results:
            return results

    fallback = await send_telegram_message(
        chat_id=chat_id,
        text=_generic_success_message(response),
    )

    return [fallback]
