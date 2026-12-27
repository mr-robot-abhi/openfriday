from __future__ import annotations
import json
import mimetypes
import os
import queue
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from typing import Any, Dict, Optional

from . import auth, config, db, events, voice
from .agent import run_agent
from .confirm import confirmations
from .tools import run_tool, TOOLS_BY_NAME, tool_specs_for_prompt
from .scheduler_runner import start_scheduler

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, X-Friday-Key, X-Friday-Token")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
    handler.end_headers()
    handler.wfile.write(body)


def _bytes_response(handler: BaseHTTPRequestHandler, status: int, content_type: str, data: bytes) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, X-Friday-Key, X-Friday-Token")
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(data)


def _read_json(handler: BaseHTTPRequestHandler) -> Dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0") or 0)
    raw = handler.rfile.read(length) if length else b""
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


def _check_auth(handler: BaseHTTPRequestHandler) -> bool:
    if not config.API_KEY:
        return True
    key = handler.headers.get("X-Friday-Key") or ""
    if not key:
        qs = parse_qs(urlparse(handler.path).query)
        key = (qs.get("key") or [""])[0]
    return key == config.API_KEY


def _extract_unlock_token(handler: BaseHTTPRequestHandler) -> str:
    tok = handler.headers.get("X-Friday-Token") or ""
    if not tok:
        qs = parse_qs(urlparse(handler.path).query)
        tok = (qs.get("token") or [""])[0]
    return tok


_PUBLIC_AUTH_PATHS = {"/api/auth/status", "/api/auth/unlock", "/api/status"}


def _check_unlocked(handler: BaseHTTPRequestHandler, path: str) -> bool:
    if path in _PUBLIC_AUTH_PATHS:
        return True
    return auth.validate_token(_extract_unlock_token(handler))


class FridayHandler(BaseHTTPRequestHandler):
    server_version = "Friday/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # quieter console; log important stuff via db
        msg = fmt % args
        if " 200 " in msg or " 304 " in msg:
            return
        print(f"[friday] {self.address_string()} - {msg}")

    def _serve_static(self, path: str) -> bool:
        # map / -> index.html
        if path == "/":
            path = "/index.html"
        # prevent traversal
        rel = path.lstrip("/")
        target = (STATIC_DIR / rel).resolve()
        if not str(target).lower().startswith(str(STATIC_DIR.resolve()).lower()):
            self.send_error(403)
            return True
        if not target.exists() or not target.is_file():
            return False
        ctype, _ = mimetypes.guess_type(str(target))
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        # no-cache for dev
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
        return True

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Friday-Key, X-Friday-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/"):
            if not _check_auth(self):
                return _json_response(self, 401, {"error": "Unauthorized. Provide X-Friday-Key."})
            if not _check_unlocked(self, path):
                return _json_response(self, 423, {"error": "HUD is locked. Please unlock with your passcode."})
            return self._handle_api_get(path, parse_qs(parsed.query))

        # static
        if self._serve_static(path):
            return
        # SPA fallback
        if self._serve_static("/index.html"):
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            if not _check_auth(self):
                return _json_response(self, 401, {"error": "Unauthorized. Provide X-Friday-Key."})
            if not _check_unlocked(self, path):
                return _json_response(self, 423, {"error": "HUD is locked. Please unlock with your passcode."})
            return self._handle_api_post(path, _read_json(self))
        self.send_error(404)

    def do_PATCH(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            if not _check_auth(self):
                return _json_response(self, 401, {"error": "Unauthorized. Provide X-Friday-Key."})
            if not _check_unlocked(self, path):
                return _json_response(self, 423, {"error": "HUD is locked. Please unlock with your passcode."})
            return self._handle_api_patch(path, _read_json(self))
        self.send_error(404)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            if not _check_auth(self):
                return _json_response(self, 401, {"error": "Unauthorized. Provide X-Friday-Key."})
            if not _check_unlocked(self, path):
                return _json_response(self, 423, {"error": "HUD is locked. Please unlock with your passcode."})
            return self._handle_api_delete(path)
        self.send_error(404)

    # --- API ---
    def _handle_api_get(self, path: str, qs: Dict[str, Any]) -> None:
        if path == "/api/auth/status":
            tok = _extract_unlock_token(self)
            locked = auth.is_lock_enabled() and not auth.validate_token(tok)
            return _json_response(self, 200, {
                "lock_enabled": auth.is_lock_enabled(),
                "locked": locked,
                "user": config.USER_NAME,
                "name": config.ASSISTANT_NAME,
            })
        if path == "/api/events":
            return self._serve_sse()
        if path == "/api/confirm":
            return _json_response(self, 200, {"pending": confirmations.list_pending()})
        if path == "/api/welcome":
            return _json_response(self, 200, voice.build_welcome_message())
        if path == "/api/voice/config":
            return _json_response(self, 200, {
                **voice.get_voice_config(),
                "voices": voice.FEMALE_VOICES,
            })
        if path == "/api/db/info":
            return _json_response(self, 200, db.db_info())
        if path == "/api/status":
            dbi = db.db_info()
            return _json_response(self, 200, {
                "name": config.ASSISTANT_NAME,
                "user": config.USER_NAME,
                "provider": config.LLM_PROVIDER,
                "model": _model_name(),
                "workspace": str(config.WORKSPACE_DIR),
                "time": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime()),
                "ntfy_configured": bool(config.NTFY_TOPIC),
                "shell_enabled": config.ALLOW_SHELL,
                "db_backend": dbi.get("backend"),
                "db_connected": dbi.get("connected"),
                "lock_enabled": auth.is_lock_enabled(),
                "tts": voice.get_voice_config(),
                "version": "0.2.0",
            })
        if path == "/api/messages":
            session_id = (qs.get("session_id") or ["main"])[0]
            limit = int((qs.get("limit") or ["200"])[0])
            return _json_response(self, 200, {"session_id": session_id, "messages": db.get_messages(session_id, limit=limit)})
        if path == "/api/sessions":
            return _json_response(self, 200, {"sessions": db.list_sessions()})
        if path == "/api/tasks":
            status = (qs.get("status") or [None])[0]
            return _json_response(self, 200, {"tasks": db.list_tasks(status=status)})
        if path == "/api/automations":
            return _json_response(self, 200, {"automations": db.list_automations()})
        if path == "/api/activity":
            limit = int((qs.get("limit") or ["100"])[0])
            return _json_response(self, 200, {"activity": db.list_activity(limit=limit)})
        if path == "/api/tools":
            tools = []
            for name, t in TOOLS_BY_NAME.items():
                tools.append({"name": name, "description": t.description, "parameters": t.parameters, "risk": t.risk})
            return _json_response(self, 200, {"tools": tools})
        return _json_response(self, 404, {"error": "Not found"})

    def _serve_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        q = events.bus.subscribe()
        try:
            hello = json.dumps({"type": "connected", "data": {"name": config.ASSISTANT_NAME, "pending_confirms": confirmations.list_pending()}, "ts": time.time()})
            self.wfile.write(f"data: {hello}\n\n".encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    evt = q.get(timeout=15)
                    line = f"data: {json.dumps(evt)}\n\n".encode("utf-8")
                    self.wfile.write(line)
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            events.bus.unsubscribe(q)

    def _handle_api_post(self, path: str, body: Dict[str, Any]) -> None:
        if path == "/api/auth/unlock":
            passcode = str(body.get("passcode") or "")
            source = "voice" if body.get("source") == "voice" else "text"
            ok, tok = auth.attempt_unlock(passcode, source=source)
            if not ok:
                return _json_response(self, 403, {"ok": False, "error": "Invalid passcode. Please try again."})
            return _json_response(self, 200, {"ok": True, "token": tok, "welcome": voice.build_welcome_message()})
        if path == "/api/auth/lock":
            auth.revoke_token(_extract_unlock_token(self))
            return _json_response(self, 200, {"ok": True})
        if path == "/api/auth/passcode":
            current = str(body.get("current_passcode") or "")
            new_code = str(body.get("new_passcode") or "").strip()
            if not new_code or len(new_code) < 2:
                return _json_response(self, 400, {"error": "New passcode must be at least 2 characters."})
            if auth.is_lock_enabled() and not auth.verify_passcode(current, source="text"):
                return _json_response(self, 403, {"error": "Current passcode is incorrect."})
            auth.set_passcode(new_code)
            return _json_response(self, 200, {"ok": True, "message": "Passcode updated."})
        if path == "/api/voice/config":
            cfg = voice.set_voice_config(
                engine=body.get("engine"),
                voice=body.get("voice"),
                rate=body.get("rate"),
            )
            return _json_response(self, 200, {**cfg, "voices": voice.FEMALE_VOICES})
        if path == "/api/voice/speak":
            text = str(body.get("text") or "").strip()
            if not text:
                return _json_response(self, 400, {"error": "text is required"})
            try:
                audio = voice.synthesize_mp3(text, voice=body.get("voice"), rate=body.get("rate"))
                return _bytes_response(self, 200, "audio/mpeg", audio)
            except Exception as e:
                return _json_response(self, 502, {"error": f"TTS failed: {e}"})
        if path == "/api/sessions":
            sid = (body.get("session_id") or f"main-{uuid.uuid4().hex[:6]}").strip()
            title = (body.get("title") or "New Session").strip()
            sess = db.ensure_session(sid, title=title)
            return _json_response(self, 201, {"session": sess})
        if path.startswith("/api/confirm/"):
            cid = path.split("/api/confirm/", 1)[1].strip("/")
            if "approved" not in body:
                return _json_response(self, 400, {"error": "approved (boolean) is required"})
            res = confirmations.resolve(cid, bool(body["approved"]), str(body.get("reason") or ""))
            if not res:
                return _json_response(self, 404, {"error": "Confirmation request not found or expired"})
            return _json_response(self, 200, {"ok": True, "confirmation": res})
        if path == "/api/chat":
            text = (body.get("message") or "").strip()
            session_id = (body.get("session_id") or "main").strip() or "main"
            if not text:
                return _json_response(self, 400, {"error": "message is required"})
            result = run_agent(session_id, text)
            return _json_response(self, 200, {"session_id": session_id, **result})
        if path == "/api/tasks":
            title = (body.get("title") or "").strip()
            if not title:
                return _json_response(self, 400, {"error": "title is required"})
            task = db.create_task(title=title, notes=(body.get("notes") or "").strip())
            return _json_response(self, 201, {"task": task})
        if path == "/api/automations":
            name = (body.get("name") or "").strip()
            trigger = (body.get("trigger") or "interval").strip()
            schedule = str(body.get("schedule") or "").strip()
            prompt = (body.get("prompt") or "").strip()
            if not (name and schedule and prompt):
                return _json_response(self, 400, {"error": "name, schedule, prompt are required"})
            from .scheduler import compute_next_run
            nr = compute_next_run(trigger, schedule, None)
            if nr is None:
                return _json_response(self, 400, {"error": "Invalid schedule. interval=seconds, once='YYYY-MM-DD HH:MM', cron='0 9 * * 1-5'"})
            auto = db.create_automation(name=name, trigger=trigger, schedule=schedule, action="prompt", action_payload={"prompt": prompt}, description=prompt, enabled=bool(body.get("enabled", True)), next_run_at=nr)
            return _json_response(self, 201, {"automation": auto})
        if path == "/api/notify":
            message = (body.get("message") or "").strip()
            if not message:
                return _json_response(self, 400, {"error": "message is required"})
            res = run_tool("notify", {"message": message, "title": body.get("title") or config.ASSISTANT_NAME})
            return _json_response(self, 200 if res.ok else 400, {"ok": res.ok, "output": res.output})
        if path == "/api/command":
            # direct tool call (power-user)
            name = (body.get("tool") or "").strip()
            args = body.get("args") or {}
            if name not in TOOLS_BY_NAME:
                return _json_response(self, 400, {"error": f"Unknown tool: {name}"})
            res = run_tool(name, args)
            return _json_response(self, 200, {"ok": res.ok, "output": res.output, "data": res.data})
        return _json_response(self, 404, {"error": "Not found"})

    def _handle_api_patch(self, path: str, body: Dict[str, Any]) -> None:
        parts = path.strip("/").split("/")
        # /api/sessions/<id>
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "sessions":
            sid = parts[2]
            title = str(body.get("title") or "").strip()
            if not title:
                return _json_response(self, 400, {"error": "title is required"})
            sess = db.rename_session(sid, title)
            if not sess:
                return _json_response(self, 404, {"error": "not found"})
            return _json_response(self, 200, {"session": sess})
        # /api/tasks/<id>
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "tasks":
            try:
                tid = int(parts[2])
            except Exception:
                return _json_response(self, 400, {"error": "invalid task id"})
            status = body.get("status")
            if status not in ("open", "done", "cancelled"):
                return _json_response(self, 400, {"error": "status must be open|done|cancelled"})
            task = db.set_task_status(tid, status)
            if not task:
                return _json_response(self, 404, {"error": "not found"})
            return _json_response(self, 200, {"task": task})
        # /api/automations/<id>
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "automations":
            try:
                aid = int(parts[2])
            except Exception:
                return _json_response(self, 400, {"error": "invalid automation id"})
            fields = {}
            if "enabled" in body:
                fields["enabled"] = 1 if body["enabled"] else 0
            if "name" in body:
                fields["name"] = str(body["name"]).strip()
            if "schedule" in body:
                fields["schedule"] = str(body["schedule"]).strip()
            if "trigger" in body:
                fields["trigger"] = str(body["trigger"]).strip()
            if "prompt" in body:
                fields["action_payload"] = {"prompt": str(body["prompt"])}
                fields["description"] = str(body["prompt"])
            if "schedule" in fields or "trigger" in fields:
                # recompute next run
                auto = db.get_automation(aid) or {}
                trig = fields.get("trigger", auto.get("trigger", "interval"))
                sched = fields.get("schedule", auto.get("schedule", "3600"))
                from .scheduler import compute_next_run
                fields["next_run_at"] = compute_next_run(trig, sched, None)
            auto = db.update_automation(aid, **fields)
            if not auto:
                return _json_response(self, 404, {"error": "not found"})
            return _json_response(self, 200, {"automation": auto})
        return _json_response(self, 404, {"error": "Not found"})

    def _handle_api_delete(self, path: str) -> None:
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "sessions":
            sid = parts[2]
            ok = db.delete_session(sid)
            return _json_response(self, 200 if ok else 404, {"ok": ok})
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "automations":
            try:
                aid = int(parts[2])
            except Exception:
                return _json_response(self, 400, {"error": "invalid automation id"})
            ok = db.delete_automation(aid)
            return _json_response(self, 200 if ok else 404, {"ok": ok})
        return _json_response(self, 404, {"error": "Not found"})


def _model_name() -> str:
    p = config.LLM_PROVIDER
    if p == "ollama":
        return config.OLLAMA_MODEL
    if p == "huggingface":
        return config.HUGGINGFACE_MODEL
    if p == "gemini":
        return config.GEMINI_MODEL
    if p == "openai":
        return config.OPENAI_MODEL
    return "demo"


def run() -> None:
    config.ensure_dirs()
    db.db()  # init
    db.log_activity("system", f"{config.ASSISTANT_NAME} starting up")
    start_scheduler()
    server = ThreadingHTTPServer((config.HOST, config.PORT), FridayHandler)
    dbi = db.db_info()
    print(f"")
    print(f"  {config.ASSISTANT_NAME} is online.")
    print(f"  Local:     http://127.0.0.1:{config.PORT}")
    print(f"  Network:   http://{config.HOST}:{config.PORT}  (use your PC's LAN IP from your phone/iPad)")
    print(f"  LLM:       {config.LLM_PROVIDER} ({_model_name()})")
    print(f"  Database:  {dbi.get('backend')} ({dbi.get('database') or dbi.get('path')})")
    print(f"  Voice:     {voice.get_voice_config().get('voice')} ({voice.get_voice_config().get('engine')})")
    print(f"  Passcode:  {'ENABLED (voice + text unlock)' if auth.is_lock_enabled() else 'disabled (set FRIDAY_PASSCODE in .env)'}")
    if not config.API_KEY:
        print(f"  API Key:   NONE (set FRIDAY_API_KEY in .env before exposing to network)")
    else:
        print(f"  API Key:   required for /api/*")
    print(f"  Workspace: {config.WORKSPACE_DIR}")
    print(f"")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
