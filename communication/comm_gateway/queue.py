"""RabbitMQ topology and publish helpers for COMM's Telegram intake queue.

Retry/dead-letter pattern (no delayed-message plugin required):

    comm.intake (exchange, direct)
      -> comm.intake.telegram (queue) -- the API process publishes here,
         the worker consumes here.

    comm.intake.retry (exchange, direct)
      -> comm.intake.telegram.retry (queue) -- messages land here on a
         retryable failure, each with a per-message `expiration` set to
         the backoff delay for its attempt number. This queue has no
         consumer; RabbitMQ dead-letters a message here back to
         comm.intake/telegram automatically once its expiration elapses,
         which re-delivers it to the main queue for another attempt.

    comm.intake.dead (exchange, direct)
      -> comm.intake.telegram.dead (queue) -- messages land here once
         COMM_MAX_RETRIES is exhausted. No automatic consumer; this is
         for manual inspection.
"""

import json
from typing import Any

import aio_pika
from aio_pika import ExchangeType

from comm_gateway.config import (
    DEAD_LETTER_EXCHANGE,
    DEAD_LETTER_QUEUE,
    DEAD_LETTER_ROUTING_KEY,
    INTAKE_EXCHANGE,
    INTAKE_QUEUE,
    INTAKE_ROUTING_KEY,
    RABBITMQ_URL,
    RETRY_EXCHANGE,
    RETRY_QUEUE,
    RETRY_ROUTING_KEY,
)

_connection: aio_pika.RobustConnection | None = None
_channel: aio_pika.abc.AbstractChannel | None = None


async def get_channel() -> aio_pika.abc.AbstractChannel:
    """Returns a shared channel, connecting and declaring topology on
    first use. Safe to call from both the API process and the worker --
    declarations are idempotent as long as arguments match."""
    global _connection, _channel

    if _channel is not None and not _channel.is_closed:
        return _channel

    _connection = await aio_pika.connect_robust(RABBITMQ_URL)
    _channel = await _connection.channel()
    await _channel.set_qos(prefetch_count=10)

    await declare_topology(_channel)

    return _channel


async def declare_topology(channel: aio_pika.abc.AbstractChannel) -> None:
    intake_exchange = await channel.declare_exchange(
        INTAKE_EXCHANGE, ExchangeType.DIRECT, durable=True
    )
    retry_exchange = await channel.declare_exchange(
        RETRY_EXCHANGE, ExchangeType.DIRECT, durable=True
    )
    dead_exchange = await channel.declare_exchange(
        DEAD_LETTER_EXCHANGE, ExchangeType.DIRECT, durable=True
    )

    intake_queue = await channel.declare_queue(
        INTAKE_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": RETRY_EXCHANGE,
            "x-dead-letter-routing-key": RETRY_ROUTING_KEY,
        },
    )
    await intake_queue.bind(intake_exchange, routing_key=INTAKE_ROUTING_KEY)

    retry_queue = await channel.declare_queue(
        RETRY_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": INTAKE_EXCHANGE,
            "x-dead-letter-routing-key": INTAKE_ROUTING_KEY,
        },
    )
    await retry_queue.bind(retry_exchange, routing_key=RETRY_ROUTING_KEY)

    dead_queue = await channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
    await dead_queue.bind(dead_exchange, routing_key=DEAD_LETTER_ROUTING_KEY)


async def publish_intake(payload: dict[str, Any]) -> None:
    """Publishes a normalized intake envelope to the main queue for the
    worker to process. `payload` must already include `retry_count`."""
    channel = await get_channel()
    exchange = await channel.get_exchange(INTAKE_EXCHANGE)

    await exchange.publish(
        aio_pika.Message(
            body=json.dumps(payload).encode("utf-8"),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
        ),
        routing_key=INTAKE_ROUTING_KEY,
    )


async def publish_retry(payload: dict[str, Any], delay_ms: int) -> None:
    """Publishes to the retry queue with a per-message expiration -- the
    message sits here until `delay_ms` elapses, then RabbitMQ
    dead-letters it back to the main intake queue automatically."""
    channel = await get_channel()
    exchange = await channel.get_exchange(RETRY_EXCHANGE)

    await exchange.publish(
        aio_pika.Message(
            body=json.dumps(payload).encode("utf-8"),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
            expiration=delay_ms,
        ),
        routing_key=RETRY_ROUTING_KEY,
    )


async def publish_dead_letter(payload: dict[str, Any], reason: str) -> None:
    channel = await get_channel()
    exchange = await channel.get_exchange(DEAD_LETTER_EXCHANGE)

    envelope = {**payload, "dead_letter_reason": reason}

    await exchange.publish(
        aio_pika.Message(
            body=json.dumps(envelope).encode("utf-8"),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
        ),
        routing_key=DEAD_LETTER_ROUTING_KEY,
    )
