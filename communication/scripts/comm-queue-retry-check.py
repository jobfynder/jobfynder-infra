"""Verifies the RabbitMQ/Redis wiring added 2026-08-21: queue topology
declares cleanly, idempotency actually dedups, and the worker's
retry-vs-dead-letter classification matches the documented policy
(422/401/403/404 = non-retryable, everything else = retryable)."""
import asyncio
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, "/app")

from comm_gateway import idempotency, queue, worker


async def check_topology_declares_cleanly() -> None:
    channel = await queue.get_channel()
    # Calling again must not raise -- declarations are idempotent.
    channel2 = await queue.get_channel()
    assert channel is channel2, "get_channel should reuse the existing channel"
    print("topology check: OK")


async def check_idempotency_dedups() -> None:
    unique_id = f"check-{int(time.time() * 1000)}"

    first = await idempotency.claim_message("telegram", unique_id)
    assert first is True, "first claim should succeed"

    second = await idempotency.claim_message("telegram", unique_id)
    assert second is False, "second claim of the same message should be rejected as a duplicate"

    print("idempotency check: OK")


async def check_retry_classification() -> None:
    # Non-retryable: user gets notified, message dead-lettered, no retry scheduled.
    with patch.object(worker, "send_to_hermes", new=AsyncMock(return_value={"status_code": 422, "response": {}})):
        with patch.object(worker, "publish_dead_letter", new=AsyncMock()) as dead_letter, \
             patch.object(worker, "publish_retry", new=AsyncMock()) as retry, \
             patch.object(worker, "deliver_hermes_telegram_response", new=AsyncMock(return_value=[])):

            message = _fake_message({"normalized": {"source_message_id": "1", "channel": "telegram"}, "chat_id": 1, "retry_count": 0})
            await worker.handle_message(message)

            assert dead_letter.await_count == 1, "422 should dead-letter immediately"
            assert retry.await_count == 0, "422 should not be retried"

    # Retryable: no dead-letter yet, a retry is scheduled instead.
    with patch.object(worker, "send_to_hermes", new=AsyncMock(return_value={"status": "error", "reason": "hermes_request_timeout"})):
        with patch.object(worker, "publish_dead_letter", new=AsyncMock()) as dead_letter, \
             patch.object(worker, "publish_retry", new=AsyncMock()) as retry, \
             patch.object(worker, "deliver_hermes_telegram_response", new=AsyncMock(return_value=[])):

            message = _fake_message({"normalized": {"source_message_id": "2", "channel": "telegram"}, "chat_id": 1, "retry_count": 0})
            await worker.handle_message(message)

            assert retry.await_count == 1, "a timeout should be retried"
            assert dead_letter.await_count == 0, "a timeout should not dead-letter on the first attempt"

    # Exhausted retries: dead-lettered, not retried again.
    with patch.object(worker, "send_to_hermes", new=AsyncMock(return_value={"status": "error", "reason": "hermes_request_timeout"})):
        with patch.object(worker, "publish_dead_letter", new=AsyncMock()) as dead_letter, \
             patch.object(worker, "publish_retry", new=AsyncMock()) as retry, \
             patch.object(worker, "deliver_hermes_telegram_response", new=AsyncMock(return_value=[])):

            from comm_gateway.config import COMM_MAX_RETRIES
            message = _fake_message({"normalized": {"source_message_id": "3", "channel": "telegram"}, "chat_id": 1, "retry_count": COMM_MAX_RETRIES})
            await worker.handle_message(message)

            assert dead_letter.await_count == 1, "exhausted retries should dead-letter"
            assert retry.await_count == 0, "exhausted retries should not schedule another retry"

    print("retry classification check: OK")


class _FakeMessage:
    def __init__(self, body: bytes):
        self.body = body

    def process(self, ignore_processed: bool = True):
        return _FakeProcessCtx()


class _FakeProcessCtx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _fake_message(payload: dict):
    import json
    return _FakeMessage(json.dumps(payload).encode("utf-8"))


async def main() -> None:
    await check_topology_declares_cleanly()
    await check_idempotency_dedups()
    await check_retry_classification()
    print("comm-queue-retry-check passed")


if __name__ == "__main__":
    asyncio.run(main())
