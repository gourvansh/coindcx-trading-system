"""SSE event hub for dashboard real-time updates (Phase 10)."""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class EventHub:
    """Fan-out pub/sub for SSE clients. Thread-safe publish from sync backends."""

    _subscribers: dict[int, asyncio.Queue[dict[str, Any]]] = field(
        default_factory=dict, repr=False
    )
    _next_id: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _loop: asyncio.AbstractEventLoop | None = None
    last_event_at: str | None = None
    sequence: int = 0

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self._loop = loop or asyncio.get_event_loop()

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        with self._lock:
            self.sequence += 1
            self.last_event_at = _utc_now_iso()
            msg = {
                "type": event_type,
                "sequence": self.sequence,
                "timestamp": self.last_event_at,
                "payload": payload or {},
            }
            targets = list(self._subscribers.values())
        for q in targets:
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass

    def subscribe(self) -> tuple[int, asyncio.Queue[dict[str, Any]]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        with self._lock:
            self._next_id += 1
            sid = self._next_id
            self._subscribers[sid] = q
        return sid, q

    def unsubscribe(self, sid: int) -> None:
        with self._lock:
            self._subscribers.pop(sid, None)

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    async def stream(self, *, heartbeat_sec: float = 15.0) -> AsyncIterator[str]:
        sid, q = self.subscribe()
        try:
            # Initial hello so clients know channel is live
            hello = {
                "type": "connected",
                "sequence": self.sequence,
                "timestamp": _utc_now_iso(),
                "payload": {"subscriber_id": sid},
            }
            yield f"event: connected\ndata: {json.dumps(hello)}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=heartbeat_sec)
                    et = str(msg.get("type") or "update")
                    yield f"event: {et}\ndata: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    ping = {
                        "type": "heartbeat",
                        "sequence": self.sequence,
                        "timestamp": _utc_now_iso(),
                        "payload": {"last_event_at": self.last_event_at},
                    }
                    yield f"event: heartbeat\ndata: {json.dumps(ping)}\n\n"
        finally:
            self.unsubscribe(sid)


__all__ = ["EventHub"]
