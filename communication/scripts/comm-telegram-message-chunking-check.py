import asyncio
from unittest.mock import AsyncMock, patch

from comm_gateway.telegram_outbound import (
    TELEGRAM_SAFE_TEXT_LIMIT,
    deliver_hermes_telegram_response,
    split_telegram_text,
)


def check_splitter() -> None:
    short = "Short response"
    assert split_telegram_text(short) == [short]

    long_text = "\n\n".join(
        f"Section {index}: " + ("x" * 500)
        for index in range(20)
    )

    chunks = split_telegram_text(long_text)

    assert len(chunks) > 1
    assert all(chunks)
    assert all(
        len(chunk) <= TELEGRAM_SAFE_TEXT_LIMIT
        for chunk in chunks
    )

    rebuilt = "".join(chunks).replace(" ", "").replace("\n", "")
    original = long_text.replace(" ", "").replace("\n", "")
    assert rebuilt == original


async def check_delivery() -> None:
    long_text = "Paragraph\n\n" + ("content " * 1500)
    markup = {
        "inline_keyboard": [
            [{"text": "Continue", "callback_data": "continue"}]
        ]
    }

    mock_send = AsyncMock(
        return_value={
            "status_code": 200,
            "response": {"ok": True},
        }
    )

    with patch(
        "comm_gateway.telegram_outbound.send_telegram_message",
        mock_send,
    ):
        results = await deliver_hermes_telegram_response(
            chat_id="123",
            hermes_result={
                "status_code": 200,
                "response": {
                    "outbound_messages": [
                        {
                            "text": long_text,
                            "reply_markup": markup,
                        }
                    ]
                },
            },
        )

    assert len(results) > 1
    assert mock_send.await_count == len(results)

    calls = mock_send.await_args_list

    for call in calls:
        sent_text = call.kwargs["text"]
        assert len(sent_text) <= TELEGRAM_SAFE_TEXT_LIMIT

    for call in calls[:-1]:
        assert call.kwargs["reply_markup"] is None

    assert calls[-1].kwargs["reply_markup"] == markup


def main() -> None:
    check_splitter()
    asyncio.run(check_delivery())
    print("RESULT=COMM_TELEGRAM_MESSAGE_CHUNKING_CHECK_PASSED")


if __name__ == "__main__":
    main()
