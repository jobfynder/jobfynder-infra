"""Verifies send_to_hermes() never raises -- it must return a structured
error dict on timeout or connection failure, so the Telegram webhook
handler can always reply to the user instead of silently dying."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from comm_gateway import hermes_client


async def check_timeout_is_caught() -> None:
    hermes_client.HERMES_COMM_SHARED_SECRET_PATCHED = True
    with patch.object(hermes_client, "HERMES_COMM_SHARED_SECRET", "test-secret"):
        with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.TimeoutException("boom"))):
            result = await hermes_client.send_to_hermes({"channel": "telegram"})
    assert result["status"] == "error", result
    assert result["reason"] == "hermes_request_timeout", result


async def check_connection_error_is_caught() -> None:
    with patch.object(hermes_client, "HERMES_COMM_SHARED_SECRET", "test-secret"):
        with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ConnectError("refused"))):
            result = await hermes_client.send_to_hermes({"channel": "telegram"})
    assert result["status"] == "error", result
    assert result["reason"] == "hermes_request_failed", result


async def check_missing_secret_still_blocks() -> None:
    with patch.object(hermes_client, "HERMES_COMM_SHARED_SECRET", ""):
        result = await hermes_client.send_to_hermes({"channel": "telegram"})
    assert result["status"] == "blocked", result
    assert result["reason"] == "hermes_comm_shared_secret_missing", result


async def main() -> None:
    await check_timeout_is_caught()
    await check_connection_error_is_caught()
    await check_missing_secret_still_blocks()
    print("comm-hermes-client-resilience-check passed")


if __name__ == "__main__":
    asyncio.run(main())
