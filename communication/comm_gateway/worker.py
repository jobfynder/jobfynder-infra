"""COMM intake worker -- consumes normalized channel messages from
RabbitMQ, calls Hermes, delivers the reply, and handles retry/dead-letter.

Runs as a separate process from the FastAPI app (same image, different
entrypoint -- see docker-compose.yml's comm-worker service). Added
2026-08-21 to close the queueing/retry/dead-letter gaps that existed as
long as this service has: RabbitMQ was running unused since the first
deployment.
"""

import asyncio
import json
import logging

import aio_pika

from comm_gateway.config import COMM_MAX_RETRIES, INTAKE_QUEUE, RETRY_BACKOFF_MS
from comm_gateway.hermes_client import send_to_hermes
from comm_gateway.queue import get_channel, publish_dead_letter, publish_retry
from comm_gateway.telegram_outbound import deliver_hermes_telegram_response

logging.basicConfig(level=logging.INFO)
# httpx logs the full request URL at INFO level, and the Telegram Bot API
# embeds the bot token directly in the URL path (https://api.telegram.org/
# bot<TOKEN>/sendMessage) -- setting the root logger to INFO above would
# otherwise leak the live bot token into every outbound Telegram call's
# log line. Silencing httpx specifically, not the root logger, keeps this
# module's own operational logging intact.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("comm_worker")

# Status codes where retrying the identical payload will never produce a
# different outcome -- the request itself is invalid, not the gateway
# temporarily unavailable. Everything else (5xx, or no status_code at
# all, meaning a timeout/connection error from hermes_client.py) is
# treated as transient and retried.
NON_RETRYABLE_STATUS_CODES = {401, 403, 404, 422}


async def handle_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
    async with message.process(ignore_processed=True):
        try:
            payload = json.loads(message.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.error("Dropping unparseable message from queue: %r", message.body[:200])
            return

        normalized = payload["normalized"]
        chat_id = payload["chat_id"]
        retry_count = payload.get("retry_count", 0)

        logger.info(
            "Processing intake message_id=%s attempt=%d",
            normalized.get("source_message_id"),
            retry_count + 1,
        )

        hermes_result = await send_to_hermes(normalized)
        status_code = hermes_result.get("status_code")

        if status_code == 200:
            await deliver_hermes_telegram_response(chat_id=chat_id, hermes_result=hermes_result)
            return

        if status_code in NON_RETRYABLE_STATUS_CODES:
            logger.warning(
                "Non-retryable Hermes response (status_code=%s) for message_id=%s -- notifying user, not retrying",
                status_code,
                normalized.get("source_message_id"),
            )
            await publish_dead_letter(
                payload, reason=f"non_retryable_status_code_{status_code}"
            )
            await deliver_hermes_telegram_response(chat_id=chat_id, hermes_result=hermes_result)
            return

        # Transient failure (5xx, or hermes_client.py's own
        # status/error/blocked shape from a timeout, connection error, or
        # missing shared secret).
        if retry_count < COMM_MAX_RETRIES:
            delay_ms = RETRY_BACKOFF_MS[retry_count]
            logger.warning(
                "Transient Hermes failure for message_id=%s, scheduling retry %d/%d in %dms: %s",
                normalized.get("source_message_id"),
                retry_count + 1,
                COMM_MAX_RETRIES,
                delay_ms,
                hermes_result,
            )
            payload["retry_count"] = retry_count + 1
            await publish_retry(payload, delay_ms)
            return

        logger.error(
            "Exhausted %d retries for message_id=%s, dead-lettering: %s",
            COMM_MAX_RETRIES,
            normalized.get("source_message_id"),
            hermes_result,
        )
        await publish_dead_letter(
            payload, reason=f"exhausted_retries_last_result={hermes_result}"
        )
        # The user still deserves a reply, even if it's the generic
        # failure message -- deliver_hermes_telegram_response already
        # handles a non-200 hermes_result this way.
        await deliver_hermes_telegram_response(chat_id=chat_id, hermes_result=hermes_result)


async def main() -> None:
    channel = await get_channel()
    queue = await channel.get_queue(INTAKE_QUEUE)

    logger.info("comm-worker started, consuming from %s", INTAKE_QUEUE)

    await queue.consume(handle_message)

    # Run forever -- this process has no other job.
    await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
