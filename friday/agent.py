from __future__ import annotations
import json
import re
import time
from typing import Any, Dict, List, Optional
from . import config, db
from .llm import chat, LLMError
from .tools import TOOLS_BY_NAME, run_tool, tool_specs_for_prompt

SYSTEM_PROMPT = """You are {assistant_name}, a personal AI assistant for {user_name}. 
You are helpful, proactive, concise, and a bit witty - like a capable chief-of-staff.
You run locally on the user's machine and can take actions using tools.

Current local time: {now}
Workspace: {workspace}

You have access to tools. To use a tool, respond with a JSON object ONLY (no extra text) in this exact format:
{{"tool": "tool_name", "args": {{"arg": "value"}}}}

When you have the final answer for the user (or no tool is needed), respond with:
{{"final": "your message to the user"}}

Rules:
- Use tools when they help (tasks, files, time, web fetch, notes, automations, notifications).
- You may call multiple tools in sequence (one per turn). After a tool result you will be asked to continue.
- Keep answers clear and actionable. Use markdown when helpful.
- If the user asks to remember something, save it as a note or task.
- If the user asks to automate/remind/schedule, use create_automation.
- Never invent tool results. Only report what tools actually returned.
- Be honest about limitations.
- For dangerous/destructive actions, confirm in your message unless clearly requested.

Available tools:
{tool_specs}
"""

def _build_messages(session_id: str, user_text: str, extra_system: str = "") -> List[Dict[str, str]]:
    history = db.get_messages(session_id, limit=30)
    msgs: List[Dict[str, str]] = []
    system = SYSTEM_PROMPT.format(
        assistant_name=config.ASSISTANT_NAME,
        user_name=config.USER_NAME,
        now=time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime()),
        workspace=str(config.WORKSPACE_DIR),
        tool_specs=tool_specs_for_prompt(),
    )
    if extra_system:
        system += "\n\n" + extra_system
    msgs.append({"role": "system", "content": system})
    for m in history:
        role = m["role"]
        if role not in ("user", "assistant"):
            continue
        msgs.append({"role": role, "content": m.get("content") or ""})
    if not msgs or msgs[-1].get("content") != user_text or msgs[-1].get("role") != "user":
        msgs.append({"role": "user", "content": user_text})
    return msgs

def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    text = text.strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            return json.loads(text)
        except Exception:
            pass
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, re.I)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    m = re.search(r"(\{[\s\S]*\})", text)
    if m:
        candidate = m.group(1)
        try:
            return json.loads(candidate)
        except Exception:
            depth = 0
            end = 0
            for i, ch in enumerate(candidate):
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
            if end:
                try:
                    return json.loads(candidate[:end])
                except Exception:
                    return None
    return None

def _is_tool_call(obj: Dict[str, Any]) -> bool:
    return isinstance(obj, dict) and isinstance(obj.get("tool"), str) and "args" in obj

def _is_final(obj: Dict[str, Any]) -> bool:
    return isinstance(obj, dict) and isinstance(obj.get("final"), str)

def run_agent(session_id: str, user_text: str, max_steps: int = 6) -> Dict[str, Any]:
    db.add_message(session_id, "user", user_text)
    messages = _build_messages(session_id, user_text)
    steps: List[Dict[str, Any]] = []
    tool_calls: List[Dict[str, Any]] = []

    for step in range(max_steps):
        try:
            raw = chat(messages, temperature=0.3)
        except LLMError as e:
            err = str(e)
            reply = (
                f"I couldn't reach the language model ({config.LLM_PROVIDER}).\n\n"
                f"**Error:** {err}\n\n"
                "Tips:\n"
                "- For a free local setup: install Ollama and run `ollama pull llama3.2`, then set `FRIDAY_LLM_PROVIDER=ollama`.\n"
                "- Or set a free Hugging Face token (`HUGGINGFACE_API_KEY`) / Gemini key (`GEMINI_API_KEY`) in `.env`.\n"
                "- Or set `FRIDAY_LLM_PROVIDER=demo` for an offline demo.\n\n"
                "I can still handle basic commands directly: try `tasks`, `add task <title>`, `note <text>`, `time`, or `help`."
            )
            maybe = _builtin_command(user_text)
            if maybe:
                reply = maybe
            db.add_message(session_id, "assistant", reply, {"error": err, "fallback": True})
            return {"reply": reply, "steps": steps, "tool_calls": tool_calls, "error": err}

        steps.append({"step": step + 1, "raw": raw})
        obj = _extract_json(raw)

        if obj and _is_tool_call(obj):
            name = obj["tool"]
            args = obj.get("args") or {}
            if not isinstance(args, dict):
                args = {"value": args}
            result = run_tool(name, args)
            tool_calls.append({"tool": name, "args": args, "ok": result.ok, "output": result.output})
            messages.append({"role": "assistant", "content": json.dumps(obj)})
            messages.append({"role": "user", "content": f"TOOL_RESULT ({name}): {'OK' if result.ok else 'ERROR'}\n{result.output}\n\nNow continue. If you are done, reply with {{\"final\": \"...\"}}."})
            continue

        if obj and _is_final(obj):
            reply = obj["final"]
            db.add_message(session_id, "assistant", reply, {"tool_calls": tool_calls})
            return {"reply": reply, "steps": steps, "tool_calls": tool_calls}

        if step == 0 and re.search(r"\b(tool|args)\b", raw) and "{" in raw:
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": "Please respond ONLY with a JSON object: either a tool call {\"tool\":...,\"args\":{...}} or {\"final\":\"...\"}."})
            continue

        reply = raw.strip() or "(No response)"
        db.add_message(session_id, "assistant", reply, {"tool_calls": tool_calls, "unstructured": True})
        return {"reply": reply, "steps": steps, "tool_calls": tool_calls}

    reply = "I took several actions but hit my step limit. Here's what I did:\n" + "\n".join([f"- {t['tool']}: {'ok' if t['ok'] else 'error'}" for t in tool_calls])
    db.add_message(session_id, "assistant", reply, {"tool_calls": tool_calls, "limit": True})
    return {"reply": reply, "steps": steps, "tool_calls": tool_calls}


def _builtin_command(text: str) -> Optional[str]:
    t = text.strip()
    low = t.lower()
    if low in ("help", "/help"):
        return ("I can help with:\n- `tasks` / `add task <title>` / `done <id>`\n- `note <text>` (saves to workspace/notes.md)\n- `time`\n- `files` (lists workspace)\n- `automations`\n\nConfigure an LLM in `.env` for full natural-language assistance.")
    if low in ("time", "/time"):
        return f"Current time: {time.strftime('%Y-%m-%d %H:%M:%S %Z', time.localtime())}"
    if low in ("tasks", "/tasks"):
        return run_tool("list_tasks", {}).output
    m = re.match(r"^(?:add task|task)\s*[:\-]\s*(.+)$", t, re.I)
    if m:
        return run_tool("create_task", {"title": m.group(1).strip()}).output
    m = re.match(r"^(?:done|complete)\s+#?(\d+)$", t, re.I)
    if m:
        return run_tool("complete_task", {"id": int(m.group(1))}).output
    m = re.match(r"^(?:note|remember)\s*[:\-]\s*(.+)$", t, re.I)
    if m:
        return run_tool("append_note", {"text": m.group(1).strip()}).output
    if low in ("files", "ls", "/files"):
        return run_tool("list_files", {}).output
    if low in ("automations", "/automations"):
        return run_tool("list_automations", {}).output
    return None

def run_agent_prompt_only(prompt: str) -> str:
    session_id = f"auto-{int(time.time())}"
    res = run_agent(session_id, prompt, max_steps=6)
    return res.get("reply", "")
