from typing import Any

from fastapi.testclient import TestClient

import comm_gateway.main as main_module
import comm_gateway.telegram_outbound as outbound_module


def telegram_payload(message_id: int, text: str) -> dict[str, Any]:
    return {
        "update_id": 900000 + message_id,
        "message": {
            "message_id": message_id,
            "date": 1700000000,
            "chat": {
                "id": 123456789,
                "type": "private",
            },
            "from": {
                "id": 987654321,
                "is_bot": False,
                "first_name": "Route",
                "last_name": "Tester",
                "username": "route_tester",
            },
            "text": text,
        },
    }


def main() -> None:
    telegram_calls: list[dict[str, Any]] = []
    hermes_requests: list[dict[str, Any]] = []
    mode = {"value": "onboarding"}

    async def fake_send_to_hermes(
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        hermes_requests.append(payload)

        if mode["value"] == "onboarding":
            return {
                "status_code": 200,
                "response": {
                    "channel": "telegram",
                    "source_message_id": payload["source_message_id"],
                    "intake_status": "parsed",
                    "document_kind": "plain_message",
                    "duplicate_key": (
                        f"telegram:{payload['source_message_id']}"
                    ),
                    "outbound_messages": [
                        {
                            "channel": "telegram",
                            "conversation_id": "123456789",
                            "text": "Welcome to Jobfynder.",
                            "reply_markup": {
                                "keyboard": [
                                    [{"text": "Onboarding: Start"}],
                                ],
                                "resize_keyboard": True,
                            },
                            "metadata": {
                                "workflow": "telegram_onboarding",
                                "status": "menu_shown",
                            },
                        },
                    ],
                },
            }

        return {
            "status_code": 200,
            "response": {
                "channel": "telegram",
                "source_message_id": payload["source_message_id"],
                "intake_status": "parsed",
                "document_kind": "job_description",
                "draft_object_type": "draft_job_requirement",
                "duplicate_key": (
                    f"telegram:{payload['source_message_id']}"
                ),
                "outbound_messages": [],
            },
        }

    async def fake_send_telegram_message(
        chat_id: str | int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = {
            "chat_id": chat_id,
            "text": text,
            "reply_markup": reply_markup,
        }
        telegram_calls.append(record)

        return {
            "status_code": 200,
            "response": {
                "ok": True,
                "result": record,
            },
        }

    main_module.send_to_hermes = fake_send_to_hermes
    outbound_module.send_telegram_message = fake_send_telegram_message
    main_module.TELEGRAM_WEBHOOK_SECRET = "route-test-secret"

    client = TestClient(main_module.app)

    rejected = client.post(
        "/providers/telegram/webhook",
        json=telegram_payload(101, "/start"),
        headers={
            "X-Telegram-Bot-Api-Secret-Token": "wrong-secret",
        },
    )

    assert rejected.status_code == 403, rejected.text
    assert telegram_calls == []
    assert hermes_requests == []

    accepted = client.post(
        "/providers/telegram/webhook",
        json=telegram_payload(102, "/start"),
        headers={
            "X-Telegram-Bot-Api-Secret-Token": "route-test-secret",
        },
    )

    assert accepted.status_code == 200, accepted.text

    accepted_body = accepted.json()

    assert accepted_body["status"] == "processed"
    assert len(hermes_requests) == 1
    assert hermes_requests[0]["channel"] == "telegram"
    assert hermes_requests[0]["source_message_id"] == "102"
    assert hermes_requests[0]["sender"]["sender_id"] == "987654321"
    assert hermes_requests[0]["conversation_id"] == "123456789"
    assert hermes_requests[0]["text"] == "/start"

    assert len(telegram_calls) == 1
    assert telegram_calls[0]["chat_id"] == 123456789
    assert telegram_calls[0]["text"] == "Welcome to Jobfynder."
    assert (
        telegram_calls[0]["reply_markup"]["keyboard"][0][0]["text"]
        == "Onboarding: Start"
    )

    assert (
        accepted_body["telegram_outbound_messages"][0]["status_code"]
        == 200
    )

    mode["value"] = "legacy"
    telegram_calls.clear()

    fallback = client.post(
        "/providers/telegram/webhook",
        json=telegram_payload(
            103,
            "Senior Java Developer with Spring Boot and AWS",
        ),
        headers={
            "X-Telegram-Bot-Api-Secret-Token": "route-test-secret",
        },
    )

    assert fallback.status_code == 200, fallback.text
    assert len(telegram_calls) == 1
    assert telegram_calls[0]["text"] == (
        "Jobfynder received your job_description.\n"
        "Draft created: draft_job_requirement"
    )
    assert telegram_calls[0]["reply_markup"] is None

    print("COMM_TELEGRAM_ONBOARDING_ROUTE_CHECK_PASSED")


if __name__ == "__main__":
    main()
