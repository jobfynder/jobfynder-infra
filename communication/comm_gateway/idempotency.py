"""Redis-backed idempotency guard for inbound channel messages.

Telegram redelivers a webhook if it doesn't get a fast-enough response.
Before this existed, a redelivered webhook was silently re-normalized and
re-forwarded to Hermes as if it were a new message. The dedup key is
`channel + source_message_id`, exactly the key HERMES-450 already
documents as the intended dedup key on the Hermes side -- this closes the
same gap one hop earlier, before the message is even queued.
"""

import redis.asyncio as redis

from comm_gateway.config import DEDUP_TTL_SECONDS, REDIS_URL

_client: redis.Redis | None = None


def _get_client() -> redis.Redis:
    global _client

    if _client is None:
        _client = redis.from_url(REDIS_URL, decode_responses=True)

    return _client


def dedup_key(channel: str, source_message_id: str) -> str:
    return f"comm:dedup:{channel}:{source_message_id}"


async def claim_message(channel: str, source_message_id: str) -> bool:
    """Atomically claims a (channel, source_message_id) pair.

    Returns True if this is the first time this message has been seen
    (the caller should process it), False if it's a duplicate (the
    caller should skip processing and just acknowledge the webhook).
    """
    client = _get_client()
    key = dedup_key(channel, source_message_id)

    # SET ... NX EX is atomic -- no race between the check and the set.
    claimed = await client.set(key, "1", nx=True, ex=DEDUP_TTL_SECONDS)

    return bool(claimed)
