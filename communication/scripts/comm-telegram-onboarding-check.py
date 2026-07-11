import asyncio
from typing import Any

import comm_gateway.telegram_outbound as outbound


def run(coroutine):
    return asyncio.run(coroutine)


def main() -> None:
    calls: list[dict[str, Any]] = []

    async def fake_send(
        chat_id: str | int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        call = {
            "chat_id": chat_id,
            "text": text,
            "reply_markup": reply_markup,
        }
        calls.append(call)

        return {
            "status_code": 200,
            "response": {
                "ok": True,
                "result": call,
            },
        }

    outbound.send_telegram_message = fake_send

    onboarding = run(
        outbound.deliver_hermes_telegram_response(
            chat_id="telegram-chat-123",
            hermes_result={
                "status_code": 200,
                "response": {
                    "document_kind": "plain_message",
                    "outbound_messages": [
                        {
                            "conversation_id": "untrusted-other-chat",
                            "text": "Welcome to Jobfynder.",
                            "reply_markup": {
                                "keyboard": [
                                    [{"text": "Onboarding: Start"}],
                                ],
                                "resize_keyboard": True,
                            },
                            "metadata": {
                                "status": "menu_shown",
                            },
                        },
                    ],
                },
            },
        )
    )

    assert len(onboarding) == 1
    assert len(calls) == 1
    assert calls[0]["chat_id"] == "telegram-chat-123"
    assert calls[0]["text"] == "Welcome to Jobfynder."
    assert calls[0]["reply_markup"]["keyboard"][0][0]["text"] == (
        "Onboarding: Start"
    )

    calls.clear()

    multiple = run(
        outbound.deliver_hermes_telegram_response(
            chat_id=456,
            hermes_result={
                "status_code": 200,
                "response": {
                    "outbound_messages": [
                        {
                            "text": "First onboarding message.",
                            "reply_markup": None,
                        },
                        {
                            "text": "Second onboarding message.",
                            "reply_markup": {
                                "remove_keyboard": True,
                            },
                        },
                    ],
                },
            },
        )
    )

    assert len(multiple) == 2
    assert [call["text"] for call in calls] == [
        "First onboarding message.",
        "Second onboarding message.",
    ]

    calls.clear()

    legacy = run(
        outbound.deliver_hermes_telegram_response(
            chat_id=789,
            hermes_result={
                "status_code": 200,
                "response": {
                    "document_kind": "job_description",
                    "draft_object_type": "draft_job_requirement",
                },
            },
        )
    )

    assert len(legacy) == 1
    assert calls[0]["text"] == (
        "Jobfynder received your job_description.\n"
        "Draft created: draft_job_requirement"
    )
    assert calls[0]["reply_markup"] is None

    calls.clear()

    failed = run(
        outbound.deliver_hermes_telegram_response(
            chat_id=999,
            hermes_result={
                "status_code": 503,
                "response": {
                    "detail": "Hermes unavailable",
                },
            },
        )
    )

    assert len(failed) == 1
    assert calls[0]["text"] == (
        "Jobfynder could not process this message. Please try again."
    )

    print("COMM_TELEGRAM_ONBOARDING_OUTBOUND_CHECK_PASSED")


if __name__ == "__main__":
    main()
