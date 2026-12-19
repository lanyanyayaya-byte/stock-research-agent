from __future__ import annotations

import asyncio
import time
from typing import Any

from app.core.exceptions import ResearchCancelledError


class SessionEventBus:
    """In-memory async event bus & cooperative cancellation registry for active SSE research streams."""

    def __init__(self) -> None:
        self._queues: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
        self._cancelled: set[str] = set()

    def subscribe(self, session_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._queues.setdefault(session_id, []).append(q)
        return q

    def unsubscribe(self, session_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        qs = self._queues.get(session_id, [])
        if q in qs:
            qs.remove(q)
        if not qs:
            self._queues.pop(session_id, None)

    async def publish(self, session_id: str, event_type: str, payload: dict[str, Any]) -> None:
        evt = {
            "event": event_type,
            "session_id": session_id,
            "ts": round(time.time(), 3),
            "data": payload,
        }
        for q in list(self._queues.get(session_id, [])):
            await q.put(evt)

    def cancel(self, session_id: str) -> None:
        self._cancelled.add(session_id)

    def clear_cancel(self, session_id: str) -> None:
        self._cancelled.discard(session_id)

    def check_cancelled(self, session_id: str) -> None:
        if session_id in self._cancelled:
            raise ResearchCancelledError("研究任务已被用户手动停止")


event_bus = SessionEventBus()
