from __future__ import annotations
import json
import os
import re
import subprocess
import time
import urllib.request
import urllib.error
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from . import config, db

@dataclass
class ToolResult:
    ok: bool
    output: str
    data: Any = None

class Tool:
    name: str = ""
    description: str = ""
    parameters: Dict[str, Any] = {}
    # Risk tier: 'safe' (runs immediately) | 'confirm' (HUD approval required) | 'restricted' (env opt-in + confirm)
    risk: str = "safe"

    def confirm_summary(self, args: Dict[str, Any]) -> str:
        return f"Allow Friday to run `{self.name}` with {json.dumps(args)}?"

    def run(self, args: Dict[str, Any]) -> ToolResult:
        raise NotImplementedError

def _safe_path(rel: str) -> Path:
    # sandbox to workspace
    base = config.WORKSPACE_DIR
    p = (base / (rel or ".")).resolve()
    if not str(p).lower().startswith(str(base).lower()):
        raise ValueError("Path escapes the workspace sandbox")
    return p

class TimeTool(Tool):
    name = "get_time"
    description = "Get the current local date, day of week, and time."
    parameters = {"type": "object", "properties": {}, "additionalProperties": False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        now = time.localtime()
        formatted = time.strftime("%A, %B %d, %Y — %I:%M %p %Z", now)
        return ToolResult(True, formatted, {"iso": time.strftime("%Y-%m-%dT%H:%M:%S", now), "date": time.strftime("%Y-%m-%d", now), "weekday": time.strftime("%A", now)})

class ListTasksTool(Tool):
    name = "list_tasks"
    description = "List tasks. Optional status: open|done|cancelled."
    parameters = {"type":"object","properties":{"status":{"type":"string"}},"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        status = args.get("status")
        tasks = db.list_tasks(status=status or None)
        if not tasks:
            return ToolResult(True, "No tasks found.", tasks)
        lines = []
        for t in tasks:
            mark = "[x]" if t["status"] == "done" else "[ ]" if t["status"] == "open" else "[-]"
            lines.append(f"{mark} #{t['id']} {t['title']}" + (f" (due {time.strftime('%Y-%m-%d %H:%M', time.localtime(t['due_at']))})" if t.get('due_at') else ""))
        return ToolResult(True, "\n".join(lines), tasks)

class CreateTaskTool(Tool):
    name = "create_task"
    description = "Create a new task/todo. Args: title (required), notes (optional)."
    parameters = {"type":"object","properties":{"title":{"type":"string"},"notes":{"type":"string"}},"required":["title"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        title = (args.get("title") or "").strip()
        if not title:
            return ToolResult(False, "title is required")
        task = db.create_task(title=title, notes=(args.get("notes") or "").strip())
        return ToolResult(True, f"Created task #{task['id']}: {task['title']}", task)

class CompleteTaskTool(Tool):
    name = "complete_task"
    description = "Mark a task as done. Args: id (number)."
    parameters = {"type":"object","properties":{"id":{"type":"integer"}},"required":["id"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        tid = int(args.get("id"))
        task = db.set_task_status(tid, "done")
        if not task:
            return ToolResult(False, f"Task #{tid} not found")
        return ToolResult(True, f"Marked task #{tid} as done: {task['title']}", task)

class ListFilesTool(Tool):
    name = "list_files"
    description = "List files inside the workspace. Args: path (optional, relative)."
    parameters = {"type":"object","properties":{"path":{"type":"string"}},"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        p = _safe_path(args.get("path") or ".")
        if not p.exists():
            return ToolResult(False, f"Path not found: {p}")
        if p.is_file():
            return ToolResult(True, f"{p.name} ({p.stat().st_size} bytes)")
        items = []
        for child in sorted(p.iterdir())[:200]:
            kind = "dir" if child.is_dir() else "file"
            items.append({"name": child.name, "kind": kind, "size": child.stat().st_size})
        lines = [f"[{i['kind']}] {i['name']}" for i in items] or ["(empty)"]
        return ToolResult(True, "\n".join(lines), items)

class ReadFileTool(Tool):
    name = "read_file"
    description = "Read a text file from the workspace. Args: path (relative)."
    parameters = {"type":"object","properties":{"path":{"type":"string"}},"required":["path"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        p = _safe_path(args["path"])
        if not p.exists() or not p.is_file():
            return ToolResult(False, f"File not found: {args['path']}")
        text = p.read_text(encoding="utf-8", errors="replace")
        if len(text) > 12000:
            text = text[:12000] + "\n...[truncated]"
        return ToolResult(True, text)

class WriteFileTool(Tool):
    name = "write_file"
    description = "Write/create a text file in the workspace. Args: path (relative), content (string)."
    parameters = {"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}},"required":["path","content"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        p = _safe_path(args["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(args.get("content") or "", encoding="utf-8")
        return ToolResult(True, f"Wrote {p.relative_to(config.WORKSPACE_DIR)} ({p.stat().st_size} bytes)")

class AppendNoteTool(Tool):
    name = "append_note"
    description = "Append a note to notes.md in the workspace. Args: text."
    parameters = {"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        p = _safe_path("notes.md")
        p.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M")
        line = f"\n- [{stamp}] {args['text'].strip()}\n"
        with p.open("a", encoding="utf-8") as f:
            f.write(line)
        return ToolResult(True, f"Appended note to {p.name}")

class FetchUrlTool(Tool):
    name = "fetch_url"
    description = "Fetch a URL and return plain text (basic). Args: url."
    parameters = {"type":"object","properties":{"url":{"type":"string"}},"required":["url"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        url = args["url"]
        if not re.match(r"^https?://", url):
            return ToolResult(False, "Only http/https URLs are allowed")
        req = urllib.request.Request(url, headers={"User-Agent": "FridayAssistant/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read(200000)
                text = raw.decode("utf-8", errors="replace")
        except Exception as e:
            return ToolResult(False, f"Fetch failed: {e}")
        # crude html strip
        text = re.sub(r"<script[\s\S]*?</script>", " ", text, flags=re.I)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return ToolResult(True, text[:8000])

class NotifyTool(Tool):
    name = "notify"
    description = "Send a push notification to your phone/iPad via ntfy (if configured). Args: message, title (optional)."
    parameters = {"type":"object","properties":{"message":{"type":"string"},"title":{"type":"string"}},"required":["message"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        topic = config.NTFY_TOPIC
        if not topic:
            return ToolResult(False, "NTFY_TOPIC is not configured. Set it in .env to receive phone notifications.")
        url = f"{config.NTFY_SERVER}/{topic}"
        msg = args["message"].encode("utf-8")
        req = urllib.request.Request(url, data=msg, method="POST")
        title = args.get("title") or config.ASSISTANT_NAME
        req.add_header("Title", title)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read()
        except Exception as e:
            return ToolResult(False, f"Notification failed: {e}")
        db.log_activity("notify", f"Notification sent: {args['message'][:120]}")
        return ToolResult(True, f"Notification sent to ntfy topic '{topic}'.")

class ShellTool(Tool):
    name = "run_shell"
    description = "Run a shell command on the host machine. DISABLED by default for safety. Enable with FRIDAY_ALLOW_SHELL=true."
    parameters = {"type":"object","properties":{"command":{"type":"string"}},"required":["command"],"additionalProperties":False}
    risk = "restricted"
    def confirm_summary(self, args: Dict[str, Any]) -> str:
        return f"Run shell command on your PC: `{args.get('command', '')}`?"
    def run(self, args: Dict[str, Any]) -> ToolResult:
        if not config.ALLOW_SHELL:
            return ToolResult(False, "Shell tool is disabled. Set FRIDAY_ALLOW_SHELL=true in .env to enable it (use with caution).")
        cmd = args["command"]
        try:
            proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60, cwd=str(config.WORKSPACE_DIR))
            out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
            out = out.strip() or f"(exit code {proc.returncode}, no output)"
            if len(out) > 8000:
                out = out[:8000] + "\n...[truncated]"
            return ToolResult(proc.returncode == 0, out, {"exit_code": proc.returncode})
        except Exception as e:
            return ToolResult(False, f"Command failed: {e}")

class ListAutomationsTool(Tool):
    name = "list_automations"
    description = "List configured automations."
    parameters = {"type":"object","properties":{},"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        items = db.list_automations()
        if not items:
            return ToolResult(True, "No automations configured.", items)
        lines = []
        for a in items:
            status = "on" if a["enabled"] else "off"
            lines.append(f"[{status}] #{a['id']} {a['name']} ({a['trigger']} {a['schedule']}) -> {a['action']}")
        return ToolResult(True, "\n".join(lines), items)

class CreateAutomationTool(Tool):
    name = "create_automation"
    description = "Create an automation. Args: name, trigger ('interval'|'once'|'cron'), schedule (seconds for interval, 'YYYY-MM-DD HH:MM' for once, or 5-field cron e.g. '0 9 * * 1-5'), prompt (what Friday should do when it runs)."
    parameters = {"type":"object","properties":{
        "name":{"type":"string"},
        "trigger":{"type":"string","enum":["interval","once","cron"]},
        "schedule":{"type":"string"},
        "prompt":{"type":"string"}
    },"required":["name","trigger","schedule","prompt"],"additionalProperties":False}
    def run(self, args: Dict[str, Any]) -> ToolResult:
        from .scheduler import compute_next_run
        name = args["name"].strip()
        trigger = args["trigger"]
        schedule = str(args["schedule"]).strip()
        prompt = args["prompt"].strip()
        next_run = compute_next_run(trigger, schedule, None)
        if next_run is None:
            return ToolResult(False, "Could not compute next run. For interval use seconds (e.g. 3600). For once use 'YYYY-MM-DD HH:MM'. For cron use 5 fields (e.g. '0 9 * * 1-5').")
        auto = db.create_automation(name=name, trigger=trigger, schedule=schedule, action="prompt", action_payload={"prompt": prompt}, description=prompt, enabled=True, next_run_at=next_run)
        when = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(next_run))
        return ToolResult(True, f"Automation #{auto['id']} '{name}' created. Next run: {when}.", auto)


ALL_TOOLS: List[Tool] = [
    TimeTool(),
    ListTasksTool(), CreateTaskTool(), CompleteTaskTool(),
    ListFilesTool(), ReadFileTool(), WriteFileTool(), AppendNoteTool(),
    FetchUrlTool(), NotifyTool(), ShellTool(),
    ListAutomationsTool(), CreateAutomationTool(),
]

TOOLS_BY_NAME: Dict[str, Tool] = {t.name: t for t in ALL_TOOLS}


def tool_specs_for_prompt() -> str:
    lines = []
    for t in ALL_TOOLS:
        lines.append(f"- {t.name}: {t.description} | params: {json.dumps(t.parameters)}")
    return "\n".join(lines)


def tool_schemas() -> List[Dict[str, Any]]:
    """Structured tool schemas for native provider function/tool calling."""
    schemas: List[Dict[str, Any]] = []
    for t in ALL_TOOLS:
        # Don't advertise disabled shell tool to small models so they don't hallucinate calling it.
        if t.name == "run_shell" and not config.ALLOW_SHELL:
            continue
        schemas.append(
            {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            }
        )
    return schemas


def run_tool(name: str, args: Dict[str, Any]) -> ToolResult:
    tool = TOOLS_BY_NAME.get(name)
    if not tool:
        return ToolResult(False, f"Unknown tool: {name}. Available: {', '.join(TOOLS_BY_NAME.keys())}")
    try:
        return tool.run(args or {})
    except Exception as e:
        return ToolResult(False, f"Tool '{name}' error: {e}")
