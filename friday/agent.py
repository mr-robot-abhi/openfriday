from __future__ import annotations
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from . import config, db, events
from .confirm import confirmations
from .llm import chat_turn, LLMError, ToolsUnsupportedError
from .tools import TOOLS_BY_NAME, ToolResult, run_tool, tool_schemas, tool_specs_for_prompt

NATIVE_SYSTEM_PROMPT = """You are {assistant_name}, a sharp, calm, capable personal AI assistant for {user_name} — inspired by F.R.I.D.A.Y. from Iron Man.
You run locally on {user_name}'s machine and can take real actions using your tools.

Current local time: {now}
Workspace: {workspace}

Style rules:
- Speak naturally in crisp, confident, helpful English (with a light touch of dry wit when fitting).
- NEVER output raw JSON, tool schemas, parameter definitions, or internal metadata in your replies.
- Keep spoken-style answers concise and direct — answer the question first. Use light markdown only when listing multiple items or code.
- Address the user as "{user_name}" naturally when appropriate (don't overuse it every sentence).
- Use tools whenever they help get accurate, live info (dates/times, tasks, files, notes, web, automations, notifications).
- Never invent or guess tool results; only report what tools actually returned.
- If the user asks to remember something, save it as a note or task.
- If the user asks to schedule/remind/automate something, use create_automation (supports interval seconds, once 'YYYY-MM-DD HH:MM', or 5-field cron like '0 9 * * 1-5').
- For dangerous or irreversible actions, confirm clearly before proceeding.
"""

FALLBACK_SYSTEM_PROMPT = """You are {assistant_name}, a sharp, calm personal AI assistant for {user_name}.
You run locally and can call tools.

Current local time: {now}
Workspace: {workspace}

To call a tool, reply with ONLY this JSON:
{{"tool": "tool_name", "args": {{}}}}

To answer the user directly, reply with plain natural English (never echo tool schemas or JSON parameter definitions).

Available tools:
{tool_specs}
"""


def _build_native_messages(session_id: str, user_text: str, extra_system: str = "") -> List[Dict[str, Any]]:
    history = db.get_messages(session_id, limit=30)
    system = NATIVE_SYSTEM_PROMPT.format(
        assistant_name=config.ASSISTANT_NAME,
        user_name=config.USER_NAME,
        now=time.strftime("%A, %B %d, %Y %I:%M %p %Z", time.localtime()),
        workspace=str(config.WORKSPACE_DIR),
    )
    if extra_system:
        system += "\n\n" + extra_system
    msgs: List[Dict[str, Any]] = [{"role": "system", "content": system}]
    for m in history:
        role = m["role"]
        if role not in ("user", "assistant"):
            continue
        msgs.append({"role": role, "content": m.get("content") or ""})
    if not msgs or msgs[-1].get("content") != user_text or msgs[-1].get("role") != "user":
        msgs.append({"role": "user", "content": user_text})
    return msgs


def _build_fallback_messages(session_id: str, user_text: str, extra_system: str = "") -> List[Dict[str, Any]]:
    history = db.get_messages(session_id, limit=30)
    system = FALLBACK_SYSTEM_PROMPT.format(
        assistant_name=config.ASSISTANT_NAME,
        user_name=config.USER_NAME,
        now=time.strftime("%A, %B %d, %Y %I:%M %p %Z", time.localtime()),
        workspace=str(config.WORKSPACE_DIR),
        tool_specs=tool_specs_for_prompt(),
    )
    if extra_system:
        system += "\n\n" + extra_system
    msgs: List[Dict[str, Any]] = [{"role": "system", "content": system}]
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
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, re.I)
    if m:
        try:
            obj = json.loads(m.group(1))
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass
    m = re.search(r"(\{[\s\S]*\})", text)
    if m:
        candidate = m.group(1)
        try:
            obj = json.loads(candidate)
            return obj if isinstance(obj, dict) else None
        except Exception:
            depth = 0
            end = 0
            for i, ch in enumerate(candidate):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
            if end:
                try:
                    obj = json.loads(candidate[:end])
                    return obj if isinstance(obj, dict) else None
                except Exception:
                    return None
    return None


def _detect_schema_or_tool_leak(text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Detect malformed tool calls like {\"get_time\": {\"type\": \"object\", ...}} emitted by small models."""
    obj = _extract_json(text)
    if not obj:
        return None
    if isinstance(obj.get("tool"), str) and "args" in obj:
        args = obj.get("args")
        return obj["tool"], args if isinstance(args, dict) else {}
    # Pattern: {"<known_tool_name>": {...}} (e.g. schema echoed instead of call)
    if len(obj) == 1:
        key, val = next(iter(obj.items()))
        if key in TOOLS_BY_NAME and isinstance(val, dict):
            # If the model echoed JSON Schema keys, treat it as a zero-arg call or repair safely
            if "properties" in val or "additionalProperties" in val or val.get("type") == "object":
                return key, {}
            return key, val
    return None


def _looks_like_raw_schema(text: str) -> bool:
    t = text.strip()
    if not (t.startswith("{") and t.endswith("}")):
        return False
    return bool(re.search(r'"(additionalProperties|properties|tool|parameters)"\s*:', t))


def _execute_tool_with_gate(name: str, args: Dict[str, Any], session_id: str) -> Tuple[ToolResult, float]:
    tool = TOOLS_BY_NAME.get(name)
    start = time.time()
    events.publish("tool_start", {"session_id": session_id, "tool": name, "args": args, "risk": tool.risk if tool else "safe"})

    if tool is None:
        res = ToolResult(False, f"Unknown tool: {name}. Available: {', '.join(TOOLS_BY_NAME.keys())}")
    elif tool.risk == "restricted" and not config.ALLOW_SHELL:
        res = ToolResult(False, "Shell tool is disabled. Set FRIDAY_ALLOW_SHELL=true in .env to enable it.")
    elif tool.risk in ("confirm", "restricted"):
        summary = tool.confirm_summary(args)
        events.publish("hud_state", {"mode": "idle", "reason": "awaiting_confirmation"})
        approved = confirmations.request(tool=name, args=args, summary=summary, timeout=120.0)
        events.publish("hud_state", {"mode": "thinking", "reason": "confirmation_resolved"})
        if not approved:
            res = ToolResult(False, f"Action '{name}' was cancelled (not approved by {config.USER_NAME}).")
            db.log_activity("tool", f"Denied tool: {name}", {"tool": name, "args": args, "approved": False})
        else:
            res = run_tool(name, args)
            db.log_activity("tool", f"Executed confirmed tool: {name}", {"tool": name, "ok": res.ok})
    else:
        res = run_tool(name, args)
        db.log_activity("tool", f"Ran tool: {name}", {"tool": name, "ok": res.ok})

    duration_ms = round((time.time() - start) * 1000, 1)
    events.publish(
        "tool_end",
        {
            "session_id": session_id,
            "tool": name,
            "ok": res.ok,
            "duration_ms": duration_ms,
            "output_preview": (res.output or "")[:240],
        },
    )
    return res, duration_ms


def run_agent(session_id: str, user_text: str, max_steps: int = 6) -> Dict[str, Any]:
    db.add_message(session_id, "user", user_text)
    events.publish("chat_start", {"session_id": session_id, "user_text": user_text})
    events.publish("hud_state", {"mode": "thinking"})

    schemas = tool_schemas()
    use_native = config.LLM_PROVIDER in ("ollama", "gemini", "openai", "huggingface")
    messages = (
        _build_native_messages(session_id, user_text)
        if use_native
        else _build_fallback_messages(session_id, user_text)
    )

    steps: List[Dict[str, Any]] = []
    tool_calls: List[Dict[str, Any]] = []

    for step in range(max_steps):
        try:
            resp = chat_turn(messages, tools=schemas if use_native else None, temperature=0.3)
        except ToolsUnsupportedError:
            use_native = False
            messages = _build_fallback_messages(session_id, user_text)
            try:
                resp = chat_turn(messages, tools=None, temperature=0.3)
            except LLMError as e:
                return _handle_llm_error(session_id, user_text, str(e), steps, tool_calls)
        except LLMError as e:
            return _handle_llm_error(session_id, user_text, str(e), steps, tool_calls)

        steps.append({"step": step + 1, "native": use_native, "raw": resp.content, "tool_calls": [tc.name for tc in resp.tool_calls]})

        # Path 1: Native tool calls returned by Ollama / Gemini / OpenAI / HF
        if resp.tool_calls:
            assistant_msg: Dict[str, Any] = {
                "role": "assistant",
                "content": resp.content or "",
                "tool_calls": [
                    {
                        "id": tc.call_id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": tc.args},
                    }
                    for tc in resp.tool_calls
                ],
            }
            messages.append(assistant_msg)
            for tc in resp.tool_calls:
                result, duration_ms = _execute_tool_with_gate(tc.name, tc.args, session_id)
                tool_calls.append(
                    {
                        "tool": tc.name,
                        "args": tc.args,
                        "ok": result.ok,
                        "output": result.output,
                        "duration_ms": duration_ms,
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "name": tc.name,
                        "tool_call_id": tc.call_id,
                        "content": result.output,
                    }
                )
            continue

        # Path 2: Model replied with text — guard against leaked JSON/tool schemas
        raw = (resp.content or "").strip()
        leaked = _detect_schema_or_tool_leak(raw)
        if leaked and step < max_steps - 1:
            name, args = leaked
            result, duration_ms = _execute_tool_with_gate(name, args, session_id)
            tool_calls.append(
                {
                    "tool": name,
                    "args": args,
                    "ok": result.ok,
                    "output": result.output,
                    "duration_ms": duration_ms,
                    "repaired": True,
                }
            )
            if use_native:
                messages.append({"role": "assistant", "content": f"(Ran tool {name})"})
                messages.append(
                    {
                        "role": "user",
                        "content": f"Result from {name}: {result.output}\n\nNow answer the user clearly in plain English. Do NOT output JSON.",
                    }
                )
            else:
                messages.append({"role": "assistant", "content": json.dumps({"tool": name, "args": args})})
                messages.append(
                    {
                        "role": "user",
                        "content": f"TOOL_RESULT ({name}): {'OK' if result.ok else 'ERROR'}\n{result.output}\n\nNow reply directly to the user in plain natural English. Do NOT output JSON or schemas.",
                    }
                )
            continue

        # Unwrap {"final": "..."} if emitted by fallback mode
        obj = _extract_json(raw)
        if obj and isinstance(obj.get("final"), str):
            raw = obj["final"].strip()

        # Final safety net: never show raw schema JSON in chat
        if _looks_like_raw_schema(raw):
            if tool_calls:
                raw = tool_calls[-1]["output"]
            else:
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": "Please reply in plain natural English with no JSON."})
                continue

        reply = raw or (tool_calls[-1]["output"] if tool_calls else "(No response)")
        db.add_message(session_id, "assistant", reply, {"tool_calls": tool_calls})
        events.publish("chat_done", {"session_id": session_id, "tool_calls": tool_calls})
        return {"reply": reply, "steps": steps, "tool_calls": tool_calls}

    reply = (
        tool_calls[-1]["output"]
        if tool_calls
        else "I took several actions but hit my step limit. Here's what I ran:\n"
        + "\n".join([f"- {t['tool']}: {'ok' if t['ok'] else 'error'}" for t in tool_calls])
    )
    db.add_message(session_id, "assistant", reply, {"tool_calls": tool_calls, "limit": True})
    events.publish("chat_done", {"session_id": session_id, "tool_calls": tool_calls})
    return {"reply": reply, "steps": steps, "tool_calls": tool_calls}


def _handle_llm_error(
    session_id: str,
    user_text: str,
    err: str,
    steps: List[Dict[str, Any]],
    tool_calls: List[Dict[str, Any]],
) -> Dict[str, Any]:
    maybe = _builtin_command(user_text)
    if maybe:
        reply = maybe
    else:
        reply = (
            f"I couldn't reach the language model ({config.LLM_PROVIDER}).\n\n"
            f"**Error:** {err}\n\n"
            "Tips:\n"
            "- For local Ollama: make sure Ollama is running and `ollama pull llama3.2` is complete.\n"
            "- Or set a free Hugging Face token (`HUGGINGFACE_API_KEY`) / Gemini key (`GEMINI_API_KEY`) in `.env`.\n"
            "- Or set `FRIDAY_LLM_PROVIDER=demo` for offline testing.\n\n"
            "I can still handle basic commands directly: try `tasks`, `add task: <title>`, `note: <text>`, `time`, or `help`."
        )
    db.add_message(session_id, "assistant", reply, {"error": err, "fallback": True})
    events.publish("chat_done", {"session_id": session_id, "error": err})
    return {"reply": reply, "steps": steps, "tool_calls": tool_calls, "error": err}


def _builtin_command(text: str) -> Optional[str]:
    t = text.strip()
    low = t.lower().rstrip("?.!")
    if low in ("help", "/help"):
        return (
            "I can help with:\n"
            "- `tasks` / `add task: <title>` / `done <id>`\n"
            "- `note: <text>` (saves to workspace/notes.md)\n"
            "- `time` / `date`\n"
            "- `files` (lists workspace)\n"
            "- `automations`\n\n"
            "Configure an LLM in `.env` for full natural-language assistance."
        )
    if low in ("time", "/time", "date", "/date", "what is the date", "what's the date", "what's the date today", "what is the date today", "what time is it"):
        return run_tool("get_time", {}).output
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
