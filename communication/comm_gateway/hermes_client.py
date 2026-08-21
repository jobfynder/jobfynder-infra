import hashlib
import hmac
import json
import time
from typing import Any

import httpx

from comm_gateway.config import (
    HERMES_BASE_URL,
    HERMES_COMM_SHARED_SECRET,
)


def build_signature(timestamp: str, body: bytes) -> str:
    return hmac.new(
        HERMES_COMM_SHARED_SECRET.encode("utf-8"),
        timestamp.encode("utf-8") + b"." + body,
        hashlib.sha256,
    ).hexdigest()


async def send_to_hermes(payload: dict[str, Any]) -> dict[str, Any]:
    if not HERMES_COMM_SHARED_SECRET:
        return {
            "status": "blocked",
            "reason": "hermes_comm_shared_secret_missing",
        }

    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(time.time()))

    headers = {
        "Content-Type": "application/json",
        "X-Jobfynder-Timestamp": timestamp,
        "X-Jobfynder-Signature": build_signature(timestamp, body),
    }

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{HERMES_BASE_URL}/internal/comm/intake",
                content=body,
                headers=headers,
            )
    except httpx.TimeoutException:
        return {
            "status": "error",
            "reason": "hermes_request_timeout",
        }
    except httpx.RequestError as exc:
        return {
            "status": "error",
            "reason": "hermes_request_failed",
            "detail": str(exc),
        }

    try:
        response_body = response.json()
    except ValueError:
        response_body = {"raw": response.text}

    return {
        "status_code": response.status_code,
        "response": response_body,
    }
