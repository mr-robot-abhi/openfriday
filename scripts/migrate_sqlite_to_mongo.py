"""One-time helper to copy existing SQLite data (data/friday.db) into local MongoDB."""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from friday import config  # noqa: E402
from friday.storage.sqlite_backend import SQLiteBackend  # noqa: E402
from friday.storage.mongo_backend import MongoBackend  # noqa: E402


def main() -> None:
    if not config.DB_PATH.exists():
        print(f"No SQLite database found at {config.DB_PATH}. Nothing to migrate.")
        return

    src = SQLiteBackend()
    src.init()
    dst = MongoBackend(config.MONGODB_URI, config.MONGODB_DB)
    dst.init()

    mdb = dst._get_db()
    # Copy tasks
    tasks = src.list_tasks()
    copied_tasks = 0
    for t in reversed(tasks):
        if mdb.tasks.find_one({"id": t["id"]}):
            continue
        mdb.tasks.insert_one({**t})
        copied_tasks += 1
    if tasks:
        max_tid = max(t["id"] for t in tasks)
        mdb.counters.update_one({"_id": "tasks"}, {"$max": {"seq": max_tid}}, upsert=True)

    # Copy automations
    autos = src.list_automations()
    copied_autos = 0
    for a in reversed(autos):
        if mdb.automations.find_one({"id": a["id"]}):
            continue
        mdb.automations.insert_one({**a})
        copied_autos += 1
    if autos:
        max_aid = max(a["id"] for a in autos)
        mdb.counters.update_one({"_id": "automations"}, {"$max": {"seq": max_aid}}, upsert=True)

    # Copy sessions & messages
    sessions = src.list_sessions(limit=500)
    copied_msgs = 0
    for s in sessions:
        sid = s["session_id"]
        dst.ensure_session(sid, title=s.get("title"))
        msgs = src.get_messages(sid, limit=10000)
        for m in msgs:
            if mdb.messages.find_one({"id": m["id"]}):
                continue
            mdb.messages.insert_one({"session_id": sid, **m})
            copied_msgs += 1
    if copied_msgs:
        max_mid = mdb.messages.find_one(sort=[("id", -1)])["id"]
        mdb.counters.update_one({"_id": "messages"}, {"$max": {"seq": max_mid}}, upsert=True)

    # Copy activity
    acts = src.list_activity(limit=500)
    copied_acts = 0
    for a in reversed(acts):
        if mdb.activity.find_one({"id": a["id"]}):
            continue
        mdb.activity.insert_one({**a})
        copied_acts += 1
    if acts:
        max_act = max(a["id"] for a in acts)
        mdb.counters.update_one({"_id": "activity"}, {"$max": {"seq": max_act}}, upsert=True)

    print(
        f"Migrated to MongoDB ({config.MONGODB_URI}/{config.MONGODB_DB}): "
        f"{len(sessions)} sessions, {copied_msgs} messages, {copied_tasks} tasks, "
        f"{copied_autos} automations, {copied_acts} activity entries."
    )


if __name__ == "__main__":
    main()
