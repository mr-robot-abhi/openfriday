from __future__ import annotations
import threading
import time
from typing import Optional
from . import db, events
from .scheduler import compute_next_run
from .agent import run_agent_prompt_only
from .tools import run_tool
from . import config

class AutomationRunner:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="friday-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        db.log_activity("system", "Scheduler started")
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as e:
                db.log_activity("error", f"Scheduler tick error: {e}")
            self._stop.wait(15)

    def _tick(self) -> None:
        now = time.time()
        autos = db.list_automations()
        for a in autos:
            if not a.get("enabled"):
                continue
            next_run = a.get("next_run_at")
            if next_run is None:
                # compute and persist
                nr = compute_next_run(a["trigger"], a["schedule"], None)
                if nr:
                    db.update_automation(a["id"], next_run_at=nr)
                continue
            if next_run > now:
                continue
            self._run_one(a)

    def _run_one(self, a: dict) -> None:
        aid = a["id"]
        name = a.get("name", f"automation-{aid}")
        db.log_activity("automation", f"Running automation: {name}", {"automation_id": aid})
        events.publish("automation_event", {"phase": "start", "id": aid, "name": name})
        result_text = ""
        try:
            if a.get("action") == "prompt":
                prompt = (a.get("action_payload") or {}).get("prompt") or a.get("description") or "Do the scheduled task."
                # prefix so the agent knows context
                prompt = f"[Scheduled automation '{name}' fired at {time.strftime('%Y-%m-%d %H:%M:%S')}] {prompt}"
                result_text = run_agent_prompt_only(prompt)
            else:
                # generic tool action
                payload = a.get("action_payload") or {}
                tool = payload.get("tool")
                args = payload.get("args") or {}
                res = run_tool(tool, args)
                result_text = res.output
        except Exception as e:
            result_text = f"Error: {e}"
            db.log_activity("error", f"Automation '{name}' failed: {e}", {"automation_id": aid})

        # notify if configured
        if config.NTFY_TOPIC:
            try:
                msg = f"{name}: {result_text[:300]}"
                run_tool("notify", {"title": f"{config.ASSISTANT_NAME}: {name}", "message": msg})
            except Exception:
                pass

        # schedule next
        updates = {"last_run_at": time.time(), "last_result": (result_text or "")[:4000]}
        if a.get("trigger") == "once":
            updates["enabled"] = 0
            updates["next_run_at"] = None
        else:
            nr = compute_next_run(a["trigger"], a["schedule"], time.time())
            updates["next_run_at"] = nr
        db.update_automation(aid, **updates)
        db.log_activity("automation", f"Automation finished: {name}", {"automation_id": aid, "result_preview": (result_text or "")[:300]})
        events.publish("automation_event", {"phase": "done", "id": aid, "name": name, "preview": (result_text or "")[:240]})

_runner: Optional[AutomationRunner] = None

def start_scheduler() -> AutomationRunner:
    global _runner
    if _runner is None:
        _runner = AutomationRunner()
        _runner.start()
    return _runner
