from __future__ import annotations
import datetime
import time
from typing import Any, Dict, List, Optional
from pymongo import MongoClient, ReturnDocument, ASCENDING, DESCENDING
from .. import config


def _now() -> float:
    return time.time()


def _iso(ts: Optional[float] = None) -> str:
    return datetime.datetime.fromtimestamp(ts if ts is not None else time.time()).isoformat(timespec="seconds")


def _clean(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not doc:
        return None
    d = dict(doc)
    d.pop("_id", None)
    return d


class MongoBackend:
    """Local MongoDB storage backend designed to look clean & readable in MongoDB Compass."""

    name = "mongodb"

    def __init__(self, uri: Optional[str] = None, db_name: Optional[str] = None) -> None:
        self.uri = uri or config.MONGODB_URI
        self.db_name = db_name or config.MONGODB_DB
        self._client: Optional[MongoClient] = None
        self._db: Any = None

    def _get_db(self) -> Any:
        if self._db is None:
            client = MongoClient(self.uri, serverSelectionTimeoutMS=2500)
            # Fail fast if MongoDB is unreachable so fallback logic kicks in immediately
            client.admin.command("ping")
            db = client[self.db_name]
            db.sessions.create_index([("session_id", ASCENDING)], unique=True)
            db.messages.create_index([("session_id", ASCENDING), ("id", ASCENDING)])
            db.tasks.create_index([("id", ASCENDING)], unique=True)
            db.tasks.create_index([("status", ASCENDING)])
            db.automations.create_index([("id", ASCENDING)], unique=True)
            db.activity.create_index([("id", DESCENDING)])
            db.settings.create_index([("key", ASCENDING)], unique=True)
            self._client = client
            self._db = db
        return self._db

    def _next_id(self, name: str) -> int:
        doc = self._get_db().counters.find_one_and_update(
            {"_id": name},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return int(doc["seq"])

    def init(self) -> None:
        self._get_db()

    def info(self) -> Dict[str, Any]:
        try:
            d = self._get_db()
            counts = {}
            for col in ("sessions", "messages", "tasks", "automations", "activity", "settings"):
                counts[col] = d[col].count_documents({})
            return {
                "backend": "mongodb",
                "connected": True,
                "uri": self.uri,
                "database": self.db_name,
                "counts": counts,
            }
        except Exception as e:
            return {
                "backend": "mongodb",
                "connected": False,
                "uri": self.uri,
                "database": self.db_name,
                "error": str(e),
                "counts": {},
            }

    # --- sessions ---
    def ensure_session(self, session_id: str, title: Optional[str] = None) -> Dict[str, Any]:
        d = self._get_db()
        existing = d.sessions.find_one({"session_id": session_id})
        if existing:
            return _clean(existing)  # type: ignore[return-value]
        t = _now()
        default_title = title or ("Main Session" if session_id == "main" else f"Session {session_id[-6:]}")
        doc = {
            "session_id": session_id,
            "title": default_title,
            "pinned": 0,
            "message_count": 0,
            "last_user": None,
            "last_at": t,
            "created_at": t,
            "updated_at": t,
            "created_iso": _iso(t),
            "updated_iso": _iso(t),
        }
        d.sessions.insert_one(doc)
        return _clean(doc)  # type: ignore[return-value]

    def list_sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        cur = (
            self._get_db()
            .sessions.find({}, {"_id": 0})
            .sort([("pinned", DESCENDING), ("last_at", DESCENDING)])
            .limit(limit)
        )
        return list(cur)

    def rename_session(self, session_id: str, title: str) -> Optional[Dict[str, Any]]:
        self.ensure_session(session_id)
        t = _now()
        doc = self._get_db().sessions.find_one_and_update(
            {"session_id": session_id},
            {"$set": {"title": title.strip(), "updated_at": t, "updated_iso": _iso(t)}},
            return_document=ReturnDocument.AFTER,
        )
        return _clean(doc)

    def delete_session(self, session_id: str) -> bool:
        d = self._get_db()
        r1 = d.messages.delete_many({"session_id": session_id})
        r2 = d.sessions.delete_one({"session_id": session_id})
        return (r1.deleted_count + r2.deleted_count) > 0

    # --- messages ---
    def add_message(self, session_id: str, role: str, content: str, meta: Optional[Dict[str, Any]] = None) -> int:
        d = self._get_db()
        sess = self.ensure_session(session_id)
        mid = self._next_id("messages")
        t = _now()
        d.messages.insert_one(
            {
                "id": mid,
                "session_id": session_id,
                "role": role,
                "content": content,
                "meta": meta or {},
                "created_at": t,
                "created_iso": _iso(t),
            }
        )
        updates: Dict[str, Any] = {
            "last_at": t,
            "updated_at": t,
            "updated_iso": _iso(t),
        }
        if role == "user":
            updates["last_user"] = content
            cur_title = str(sess.get("title") or "")
            if cur_title.startswith("Session ") or cur_title == "New Session":
                short = content.strip().replace("\n", " ")[:48]
                if short:
                    updates["title"] = short
        d.sessions.update_one(
            {"session_id": session_id},
            {"$set": updates, "$inc": {"message_count": 1}},
        )
        return mid

    def get_messages(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        cur = (
            self._get_db()
            .messages.find({"session_id": session_id}, {"_id": 0})
            .sort([("id", DESCENDING)])
            .limit(limit)
        )
        rows = list(cur)
        rows.reverse()
        for r in rows:
            if not isinstance(r.get("meta"), dict):
                r["meta"] = {}
        return rows

    # --- tasks ---
    def create_task(self, title: str, notes: str = "", due_at: Optional[float] = None) -> Dict[str, Any]:
        tid = self._next_id("tasks")
        t = _now()
        doc = {
            "id": tid,
            "title": title,
            "notes": notes,
            "status": "open",
            "due_at": due_at,
            "created_at": t,
            "updated_at": t,
            "created_iso": _iso(t),
            "updated_iso": _iso(t),
        }
        self._get_db().tasks.insert_one(doc)
        self.log_activity("task", f"Task created: {title}", {"task_id": tid})
        return _clean(doc)  # type: ignore[return-value]

    def list_tasks(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        q: Dict[str, Any] = {"status": status} if status else {}
        rows = list(self._get_db().tasks.find(q, {"_id": 0}).sort([("created_at", DESCENDING)]))
        if not status:
            rows.sort(key=lambda r: (0 if r.get("status") == "open" else 1, -(r.get("created_at") or 0)))
        return rows

    def get_task(self, task_id: int) -> Optional[Dict[str, Any]]:
        return _clean(self._get_db().tasks.find_one({"id": int(task_id)}))

    def set_task_status(self, task_id: int, status: str) -> Optional[Dict[str, Any]]:
        t = _now()
        doc = self._get_db().tasks.find_one_and_update(
            {"id": int(task_id)},
            {"$set": {"status": status, "updated_at": t, "updated_iso": _iso(t)}},
            return_document=ReturnDocument.AFTER,
        )
        task = _clean(doc)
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
        aid = self._next_id("automations")
        t = _now()
        doc = {
            "id": aid,
            "name": name,
            "description": description,
            "trigger": trigger,
            "schedule": schedule,
            "action": action,
            "action_payload": action_payload,
            "enabled": 1 if enabled else 0,
            "last_run_at": None,
            "next_run_at": next_run_at,
            "last_result": None,
            "created_at": t,
            "updated_at": t,
            "created_iso": _iso(t),
            "updated_iso": _iso(t),
        }
        self._get_db().automations.insert_one(doc)
        self.log_activity("automation", f"Automation created: {name}", {"automation_id": aid})
        return _clean(doc)  # type: ignore[return-value]

    def list_automations(self) -> List[Dict[str, Any]]:
        return list(self._get_db().automations.find({}, {"_id": 0}).sort([("created_at", DESCENDING)]))

    def get_automation(self, auto_id: int) -> Optional[Dict[str, Any]]:
        return _clean(self._get_db().automations.find_one({"id": int(auto_id)}))

    def update_automation(self, auto_id: int, **fields: Any) -> Optional[Dict[str, Any]]:
        if not fields:
            return self.get_automation(auto_id)
        t = _now()
        fields["updated_at"] = t
        fields["updated_iso"] = _iso(t)
        doc = self._get_db().automations.find_one_and_update(
            {"id": int(auto_id)},
            {"$set": fields},
            return_document=ReturnDocument.AFTER,
        )
        return _clean(doc)

    def delete_automation(self, auto_id: int) -> bool:
        r = self._get_db().automations.delete_one({"id": int(auto_id)})
        return r.deleted_count > 0

    # --- activity ---
    def log_activity(self, kind: str, message: str, data: Optional[Dict[str, Any]] = None) -> None:
        aid = self._next_id("activity")
        t = _now()
        self._get_db().activity.insert_one(
            {
                "id": aid,
                "kind": kind,
                "message": message,
                "data": data or {},
                "created_at": t,
                "created_iso": _iso(t),
            }
        )

    def list_activity(self, limit: int = 100) -> List[Dict[str, Any]]:
        return list(
            self._get_db()
            .activity.find({}, {"_id": 0})
            .sort([("id", DESCENDING)])
            .limit(limit)
        )

    # --- settings ---
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        doc = self._get_db().settings.find_one({"key": key})
        return str(doc["value"]) if doc and "value" in doc else default

    def set_setting(self, key: str, value: str) -> None:
        t = _now()
        self._get_db().settings.update_one(
            {"key": key},
            {"$set": {"key": key, "value": value, "updated_at": t, "updated_iso": _iso(t)}},
            upsert=True,
        )
