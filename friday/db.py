from __future__ import annotations
import threading
import time
from typing import Any, Dict, List, Optional
from . import config
from .storage.sqlite_backend import SQLiteBackend

_lock = threading.Lock()
_backend: Any = None
_fallback_reason: str = ""


def _create_backend() -> Any:
    global _fallback_reason
    wanted = (config.DB_BACKEND or "sqlite").lower()
    if wanted == "mongodb":
        try:
            from .storage.mongo_backend import MongoBackend
            mb = MongoBackend(config.MONGODB_URI, config.MONGODB_DB)
            mb.init()
            _fallback_reason = ""
            return mb
        except Exception as e:
            _fallback_reason = f"MongoDB unavailable ({e}); fell back to SQLite."
            print(f"[friday] WARNING: {_fallback_reason}")
    sb = SQLiteBackend()
    sb.init()
    return sb


def backend() -> Any:
    global _backend
    if _backend is None:
        with _lock:
            if _backend is None:
                _backend = _create_backend()
    return _backend


def db() -> Any:
    """Initialize and return the active storage backend."""
    return backend()


def db_info() -> Dict[str, Any]:
    info = backend().info()
    if _fallback_reason:
        info["fallback_reason"] = _fallback_reason
    info["configured_backend"] = config.DB_BACKEND
    return info


def now() -> float:
    return time.time()


# --- sessions ---
def ensure_session(session_id: str, title: Optional[str] = None) -> Dict[str, Any]:
    return backend().ensure_session(session_id, title=title)


def list_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    return backend().list_sessions(limit=limit)


def rename_session(session_id: str, title: str) -> Optional[Dict[str, Any]]:
    return backend().rename_session(session_id, title)


def delete_session(session_id: str) -> bool:
    return backend().delete_session(session_id)


# --- messages ---
def add_message(session_id: str, role: str, content: str, meta: Optional[Dict[str, Any]] = None) -> int:
    return backend().add_message(session_id, role, content, meta=meta)


def get_messages(session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    return backend().get_messages(session_id, limit=limit)


# --- tasks ---
def create_task(title: str, notes: str = "", due_at: Optional[float] = None) -> Dict[str, Any]:
    return backend().create_task(title, notes=notes, due_at=due_at)


def list_tasks(status: Optional[str] = None) -> List[Dict[str, Any]]:
    return backend().list_tasks(status=status)


def get_task(task_id: int) -> Optional[Dict[str, Any]]:
    return backend().get_task(task_id)


def set_task_status(task_id: int, status: str) -> Optional[Dict[str, Any]]:
    return backend().set_task_status(task_id, status)


# --- automations ---
def create_automation(
    name: str,
    trigger: str,
    schedule: str,
    action: str,
    action_payload: Dict[str, Any],
    description: str = "",
    enabled: bool = True,
    next_run_at: Optional[float] = None,
) -> Dict[str, Any]:
    return backend().create_automation(
        name=name,
        trigger=trigger,
        schedule=schedule,
        action=action,
        action_payload=action_payload,
        description=description,
        enabled=enabled,
        next_run_at=next_run_at,
    )


def list_automations() -> List[Dict[str, Any]]:
    return backend().list_automations()


def get_automation(auto_id: int) -> Optional[Dict[str, Any]]:
    return backend().get_automation(auto_id)


def update_automation(auto_id: int, **fields: Any) -> Optional[Dict[str, Any]]:
    return backend().update_automation(auto_id, **fields)


def delete_automation(auto_id: int) -> bool:
    return backend().delete_automation(auto_id)


# --- activity / logs ---
def log_activity(kind: str, message: str, data: Optional[Dict[str, Any]] = None) -> None:
    backend().log_activity(kind, message, data=data)


def list_activity(limit: int = 100) -> List[Dict[str, Any]]:
    return backend().list_activity(limit=limit)


# --- settings ---
def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    return backend().get_setting(key, default=default)


def set_setting(key: str, value: str) -> None:
    backend().set_setting(key, value)
