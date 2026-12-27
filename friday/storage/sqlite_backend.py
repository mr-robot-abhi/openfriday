from __future__ import annotations
import json
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional
from ..config import DB_PATH, ensure_dirs

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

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
    status TEXT NOT NULL DEFAULT 'open',
    due_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS automations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    trigger TEXT NOT NULL,
    schedule TEXT NOT NULL,
    action TEXT NOT NULL,
    action_payload TEXT NOT NULL,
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


def _now() -> float:
    return time.time()


class SQLiteBackend:
    name = "sqlite"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._conn_instance: Optional[sqlite3.Connection] = None

    def _conn(self) -> sqlite3.Connection:
        if self._conn_instance is None:
            ensure_dirs()
            c = sqlite3.connect(DB_PATH, check_same_thread=False)
            c.row_factory = sqlite3.Row
            with self._lock:
                c.executescript(SCHEMA)
                c.commit()
            self._conn_instance = c
        return self._conn_instance

    def init(self) -> None:
        self._conn()

    def info(self) -> Dict[str, Any]:
        c = self._conn()
        counts = {}
        for tbl in ("sessions", "messages", "tasks", "automations", "activity", "settings"):
            try:
                counts[tbl] = c.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            except Exception:
                counts[tbl] = 0
        return {
            "backend": "sqlite",
            "connected": True,
            "path": str(DB_PATH),
            "counts": counts,
        }

    # --- sessions ---
    def ensure_session(self, session_id: str, title: Optional[str] = None) -> Dict[str, Any]:
        t = _now()
        with self._lock:
            row = self._conn().execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            if not row:
                default_title = title or ("Main Session" if session_id == "main" else f"Session {session_id[-6:]}")
                self._conn().execute(
                    "INSERT INTO sessions(session_id, title, pinned, created_at, updated_at) VALUES (?,?,?,?,?)",
                    (session_id, default_title, 0, t, t),
                )
                self._conn().commit()
                row = self._conn().execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        return dict(row)  # type: ignore[arg-type]

    def list_sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        cur = self._conn().execute(
            """
            SELECT s.session_id, s.title, s.pinned, s.created_at, s.updated_at,
                   COALESCE((SELECT COUNT(*) FROM messages m WHERE m.session_id=s.session_id), 0) AS message_count,
                   (SELECT content FROM messages m2 WHERE m2.session_id=s.session_id AND m2.role='user' ORDER BY id DESC LIMIT 1) AS last_user,
                   (SELECT MAX(created_at) FROM messages m3 WHERE m3.session_id=s.session_id) AS last_at
            FROM sessions s
            ORDER BY s.pinned DESC, COALESCE(last_at, s.updated_at) DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = [dict(r) for r in cur.fetchall()]
        # Also include legacy sessions that existed only in messages table
        known = {r["session_id"] for r in rows}
        leg = self._conn().execute(
            """
            SELECT session_id, MAX(created_at) AS last_at, COUNT(*) AS message_count,
                   (SELECT content FROM messages m2 WHERE m2.session_id=m.session_id AND m2.role='user' ORDER BY id DESC LIMIT 1) AS last_user
            FROM messages m GROUP BY session_id ORDER BY last_at DESC LIMIT ?
            """,
            (limit,),
        )
        for r in leg.fetchall():
            d = dict(r)
            if d["session_id"] not in known:
                d["title"] = "Main Session" if d["session_id"] == "main" else f"Session {d['session_id'][-6:]}"
                d["pinned"] = 0
                d["created_at"] = d["last_at"]
                d["updated_at"] = d["last_at"]
                rows.append(d)
        return rows[:limit]

    def rename_session(self, session_id: str, title: str) -> Optional[Dict[str, Any]]:
        self.ensure_session(session_id)
        with self._lock:
            self._conn().execute(
                "UPDATE sessions SET title=?, updated_at=? WHERE session_id=?",
                (title.strip(), _now(), session_id),
            )
            self._conn().commit()
        row = self._conn().execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        return dict(row) if row else None

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            c1 = self._conn().execute("DELETE FROM messages WHERE session_id=?", (session_id,))
            c2 = self._conn().execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
            self._conn().commit()
            return (c1.rowcount + c2.rowcount) > 0

    # --- messages ---
    def add_message(self, session_id: str, role: str, content: str, meta: Optional[Dict[str, Any]] = None) -> int:
        self.ensure_session(session_id)
        t = _now()
        with self._lock:
            cur = self._conn().execute(
                "INSERT INTO messages(session_id, role, content, meta, created_at) VALUES (?,?,?,?,?)",
                (session_id, role, content, json.dumps(meta or {}), t),
            )
            # Auto-title new non-main sessions from the first user message
            if role == "user":
                s = self._conn().execute("SELECT title FROM sessions WHERE session_id=?", (session_id,)).fetchone()
                if s and (s["title"].startswith("Session ") or s["title"] == "New Session"):
                    short = content.strip().replace("\n", " ")[:48]
                    if short:
                        self._conn().execute("UPDATE sessions SET title=?, updated_at=? WHERE session_id=?", (short, t, session_id))
                    else:
                        self._conn().execute("UPDATE sessions SET updated_at=? WHERE session_id=?", (t, session_id))
                else:
                    self._conn().execute("UPDATE sessions SET updated_at=? WHERE session_id=?", (t, session_id))
            else:
                self._conn().execute("UPDATE sessions SET updated_at=? WHERE session_id=?", (t, session_id))
            self._conn().commit()
            return int(cur.lastrowid)

    def get_messages(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        cur = self._conn().execute(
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

    # --- tasks ---
    def create_task(self, title: str, notes: str = "", due_at: Optional[float] = None) -> Dict[str, Any]:
        t = _now()
        with self._lock:
            cur = self._conn().execute(
                "INSERT INTO tasks(title, notes, status, due_at, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (title, notes, "open", due_at, t, t),
            )
            self._conn().commit()
            tid = int(cur.lastrowid)
        self.log_activity("task", f"Task created: {title}", {"task_id": tid})
        return self.get_task(tid)  # type: ignore[return-value]

    def list_tasks(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        if status:
            cur = self._conn().execute("SELECT * FROM tasks WHERE status=? ORDER BY created_at DESC", (status,))
        else:
            cur = self._conn().execute("SELECT * FROM tasks ORDER BY status='open' DESC, created_at DESC")
        return [dict(r) for r in cur.fetchall()]

    def get_task(self, task_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None

    def set_task_status(self, task_id: int, status: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            self._conn().execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, _now(), task_id))
            self._conn().commit()
        task = self.get_task(task_id)
        if task:
            self.log_activity("task", f"Task {status}: {task['title']}", {"task_id": task_id, "status": status})
        return task

    # --- automations ---
    def create_automation(
        self,
        name: str,
        trigger: str,
        schedule: str,
        action: str,
        action_payload: Dict[str, Any],
        description: str = "",
        enabled: bool = True,
        next_run_at: Optional[float] = None,
    ) -> Dict[str, Any]:
        t = _now()
        with self._lock:
            cur = self._conn().execute(
                """INSERT INTO automations(name, description, trigger, schedule, action, action_payload, enabled, next_run_at, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (name, description, trigger, schedule, action, json.dumps(action_payload), 1 if enabled else 0, next_run_at, t, t),
            )
            self._conn().commit()
            aid = int(cur.lastrowid)
        self.log_activity("automation", f"Automation created: {name}", {"automation_id": aid})
        return self.get_automation(aid)  # type: ignore[return-value]

    def list_automations(self) -> List[Dict[str, Any]]:
        cur = self._conn().execute("SELECT * FROM automations ORDER BY created_at DESC")
        rows = []
        for r in cur.fetchall():
            d = dict(r)
            try:
                d["action_payload"] = json.loads(d["action_payload"] or "{}")
            except Exception:
                d["action_payload"] = {}
            rows.append(d)
        return rows

    def get_automation(self, auto_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM automations WHERE id=?", (auto_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["action_payload"] = json.loads(d["action_payload"] or "{}")
        except Exception:
            d["action_payload"] = {}
        return d

    def update_automation(self, auto_id: int, **fields: Any) -> Optional[Dict[str, Any]]:
        if not fields:
            return self.get_automation(auto_id)
        if "action_payload" in fields and not isinstance(fields["action_payload"], str):
            fields["action_payload"] = json.dumps(fields["action_payload"])
        fields["updated_at"] = _now()
        cols = ", ".join([f"{k}=?" for k in fields.keys()])
        vals = list(fields.values()) + [auto_id]
        with self._lock:
            self._conn().execute(f"UPDATE automations SET {cols} WHERE id=?", vals)
            self._conn().commit()
        return self.get_automation(auto_id)

    def delete_automation(self, auto_id: int) -> bool:
        with self._lock:
            cur = self._conn().execute("DELETE FROM automations WHERE id=?", (auto_id,))
            self._conn().commit()
            return cur.rowcount > 0

    # --- activity ---
    def log_activity(self, kind: str, message: str, data: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO activity(kind, message, data, created_at) VALUES (?,?,?,?)",
                (kind, message, json.dumps(data or {}), _now()),
            )
            self._conn().commit()

    def list_activity(self, limit: int = 100) -> List[Dict[str, Any]]:
        cur = self._conn().execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,))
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
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self._conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self._conn().commit()
