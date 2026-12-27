from __future__ import annotations
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from . import events


@dataclass
class PendingConfirmation:
    id: str
    tool: str
    args: Dict[str, Any]
    summary: str
    created_at: float
    event: threading.Event = field(default_factory=threading.Event, repr=False)
    approved: Optional[bool] = None
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "args": self.args,
            "summary": self.summary,
            "created_at": self.created_at,
        }


class ConfirmationManager:
    """Blocks confirm-tier tool executions until the user approves or denies them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: Dict[str, PendingConfirmation] = {}

    def request(
        self,
        tool: str,
        args: Dict[str, Any],
        summary: str,
        timeout: float = 120.0,
    ) -> bool:
        cid = uuid.uuid4().hex[:10]
        req = PendingConfirmation(
            id=cid,
            tool=tool,
            args=args,
            summary=summary,
            created_at=time.time(),
        )
        with self._lock:
            self._pending[cid] = req

        events.publish("confirm_request", req.to_dict())
        finished = req.event.wait(timeout=timeout)

        with self._lock:
            self._pending.pop(cid, None)

        if not finished:
            events.publish("confirm_resolved", {"id": cid, "tool": tool, "approved": False, "timeout": True})
            return False

        events.publish(
            "confirm_resolved",
            {"id": cid, "tool": tool, "approved": bool(req.approved), "reason": req.reason},
        )
        return bool(req.approved)

    def resolve(self, cid: str, approved: bool, reason: str = "") -> Optional[Dict[str, Any]]:
        with self._lock:
            req = self._pending.get(cid)
            if not req:
                return None
            req.approved = bool(approved)
            req.reason = reason
            req.event.set()
            return req.to_dict()

    def list_pending(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [r.to_dict() for r in self._pending.values()]


confirmations = ConfirmationManager()
