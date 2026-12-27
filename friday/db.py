from __future__ import annotations
import json
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional
from .config import DB_PATH, ensure_dirs

_lock = threading.Lock()

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    meta TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open', -- open|done|cancelled
    due_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS automations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    trigger TEXT NOT NULL,          -- cron|interval|once
    schedule TEXT NOT NULL,         -- cron expr | seconds | ISO datetime
    action TEXT NOT NULL,           -- prompt|tool
    action_payload TEXT NOT NULL,   -- JSON
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at REAL,
    next_run_at REAL,
    last_result TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    data TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

def _conn() -> sqlite3.Connection:
    ensure_dirs()
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c

_conn_instance: Optional[sqlite3.Connection] = None

def db() -> sqlite3.Connection:
    global _conn_instance
    if _conn_instance is None:
        _conn_instance = _conn()
        with _lock:
            _conn_instance.executescript(SCHEMA)
            _conn_instance.commit()
    return _conn_instance

def now() -> float:
    return time.time()

# --- messages ---
def add_message(session_id: str, role: str, content: str, meta: Optional[Dict[str, Any]] = None) -> int:
    with _lock:
        cur = db().execute(
            "INSERT INTO messages(session_id, role, content, meta, created_at) VALUES (?,?,?,?,?)",
            (session_id, role, content, json.dumps(meta or {}), now()),
        )
        db().commit()
        return int(cur.lastrowid)

def get_messages(session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    cur = db().execute(
        "SELECT id, role, content, meta, created_at FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    )
    rows = [dict(r) for r in cur.fetchall()]
    rows.reverse()
    for r in rows:
        try:
            r["meta"] = json.loads(r["meta"] or "{}")
        except Exception:
            r["meta"] = {}
    return rows

def list_sessions(limit: int = 20) -> List[Dict[str, Any]]:
    cur = db().execute(
        """
        SELECT session_id, MAX(created_at) as last_at, 
               (SELECT content FROM messages m2 WHERE m2.session_id=m.session_id AND m2.role='user' ORDER BY id DESC LIMIT 1) as last_user
        FROM messages m GROUP BY session_id ORDER BY last_at DESC LIMIT ?
        """,
        (limit,),
    )
    return [dict(r) for r in cur.fetchall()]

# --- tasks ---
def create_task(title: str, notes: str = "", due_at: Optional[float] = None) -> Dict[str, Any]:
    t = now()
    with _lock:
        cur = db().execute(
            "INSERT INTO tasks(title, notes, status, due_at, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (title, notes, "open", due_at, t, t),
        )
        db().commit()
        tid = int(cur.lastrowid)
    log_activity("task", f"Task created: {title}", {"task_id": tid})
    return get_task(tid)  # type: ignore

def list_tasks(status: Optional[str] = None) -> List[Dict[str, Any]]:
    if status:
        cur = db().execute("SELECT * FROM tasks WHERE status=? ORDER BY created_at DESC", (status,))
    else:
        cur = db().execute("SELECT * FROM tasks ORDER BY status='open' DESC, created_at DESC")
    return [dict(r) for r in cur.fetchall()]

def get_task(task_id: int) -> Optional[Dict[str, Any]]:
    cur = db().execute("SELECT * FROM tasks WHERE id=?", (task_id,))
    row = cur.fetchone()
    return dict(row) if row else None

def set_task_status(task_id: int, status: str) -> Optional[Dict[str, Any]]:
    with _lock:
        db().execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, now(), task_id))
        db().commit()
    task = get_task(task_id)
    if task:
        log_activity("task", f"Task {status}: {task['title']}", {"task_id": task_id, "status": status})
    return task

# --- automations ---
def create_automation(name: str, trigger: str, schedule: str, action: str, action_payload: Dict[str, Any], description: str = "", enabled: bool = True, next_run_at: Optional[float] = None) -> Dict[str, Any]:
    t = now()
    with _lock:
        cur = db().execute(
            """INSERT INTO automations(name, description, trigger, schedule, action, action_payload, enabled, next_run_at, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (name, description, trigger, schedule, action, json.dumps(action_payload), 1 if enabled else 0, next_run_at, t, t),
        )
        db().commit()
        aid = int(cur.lastrowid)
    log_activity("automation", f"Automation created: {name}", {"automation_id": aid})
    return get_automation(aid)  # type: ignore

def list_automations() -> List[Dict[str, Any]]:
    cur = db().execute("SELECT * FROM automations ORDER BY created_at DESC")
    rows = []
    for r in cur.fetchall():
        d = dict(r)
        try:
            d["action_payload"] = json.loads(d["action_payload"] or "{}")
        except Exception:
            d["action_payload"] = {}
        rows.append(d)
    return rows

def get_automation(auto_id: int) -> Optional[Dict[str, Any]]:
    cur = db().execute("SELECT * FROM automations WHERE id=?", (auto_id,))
    row = cur.fetchone()
    if not row:
        return None
    d = dict(row)
    try:
        d["action_payload"] = json.loads(d["action_payload"] or "{}")
    except Exception:
        d["action_payload"] = {}
    return d

def update_automation(auto_id: int, **fields: Any) -> Optional[Dict[str, Any]]:
    if not fields:
        return get_automation(auto_id)
    if "action_payload" in fields and not isinstance(fields["action_payload"], str):
        fields["action_payload"] = json.dumps(fields["action_payload"])
    fields["updated_at"] = now()
    cols = ", ".join([f"{k}=?" for k in fields.keys()])
    vals = list(fields.values()) + [auto_id]
    with _lock:
        db().execute(f"UPDATE automations SET {cols} WHERE id=?", vals)
        db().commit()
    return get_automation(auto_id)

def delete_automation(auto_id: int) -> bool:
    with _lock:
        cur = db().execute("DELETE FROM automations WHERE id=?", (auto_id,))
        db().commit()
        return cur.rowcount > 0

# --- activity / logs ---
def log_activity(kind: str, message: str, data: Optional[Dict[str, Any]] = None) -> None:
    with _lock:
        db().execute(
            "INSERT INTO activity(kind, message, data, created_at) VALUES (?,?,?,?)",
            (kind, message, json.dumps(data or {}), now()),
        )
        db().commit()

def list_activity(limit: int = 100) -> List[Dict[str, Any]]:
    cur = db().execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,))
    out = []
    for r in cur.fetchall():
        d = dict(r)
        try:
            d["data"] = json.loads(d["data"] or "{}")
        except Exception:
            d["data"] = {}
        out.append(d)
    return out

# --- settings ---
def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    cur = db().execute("SELECT value FROM settings WHERE key=?", (key,))
    row = cur.fetchone()
    return row["value"] if row else default

def set_setting(key: str, value: str) -> None:
    with _lock:
        db().execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        db().commit()
