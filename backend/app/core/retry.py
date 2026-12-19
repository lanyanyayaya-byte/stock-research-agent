from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")


async def run_with_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    timeout_seconds: float = 15.0,
    max_attempts: int = 2,
    base_delay: float = 0.6,
) -> T:
    """Run an async callable with per-attempt timeout and exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            return await asyncio.wait_for(fn(), timeout=timeout_seconds)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < max_attempts - 1:
                await asyncio.sleep(base_delay * (2**attempt))
    assert last_exc is not None
    raise last_exc


def make_idempotency_key(session_id: str, tool_name: str, args: dict[str, Any]) -> str:
    payload = json.dumps({"s": session_id, "t": tool_name, "a": args}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
