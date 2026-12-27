from __future__ import annotations
import queue
import threading
import time
from typing import Any, Dict, List


class EventBus:
    """Thread-safe in-memory pub/sub bus for real-time HUD Server-Sent Events."""

    def __init__(self, max_queue: int = 100) -> None:
        self._lock = threading.Lock()
        self._subscribers: List[queue.Queue[Dict[str, Any]]] = []
        self._max_queue = max_queue

    def subscribe(self) -> queue.Queue[Dict[str, Any]]:
        q: queue.Queue[Dict[str, Any]] = queue.Queue(maxsize=self._max_queue)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[Dict[str, Any]]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def publish(self, event_type: str, data: Dict[str, Any] | None = None) -> None:
        evt = {
            "type": event_type,
            "data": data or {},
            "ts": time.time(),
        }
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(evt)
            except queue.Full:
                # Drop oldest event so slow clients never block the agent loop.
                try:
                    q.get_nowait()
                    q.put_nowait(evt)
                except Exception:
                    pass


bus = EventBus()


def publish(event_type: str, data: Dict[str, Any] | None = None) -> None:
    bus.publish(event_type, data)
