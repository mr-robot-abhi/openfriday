from __future__ import annotations
import json
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from . import config

Message = Dict[str, Any]


@dataclass
class ToolCall:
    name: str
    args: Dict[str, Any] = field(default_factory=dict)
    call_id: str = ""


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    native_tools: bool = False
    raw_message: Optional[Dict[str, Any]] = None


class LLMError(Exception):
    pass


class ToolsUnsupportedError(LLMError):
    """Raised when a provider/model rejects native tool declarations."""


def chat(messages: List[Message], temperature: float = 0.4) -> str:
    """Simple text-only chat wrapper (backward compatible)."""
    return chat_turn(messages, tools=None, temperature=temperature).content


def chat_turn(
    messages: List[Message],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
) -> LLMResponse:
    """Single LLM turn with optional native function/tool calling."""
    provider = config.LLM_PROVIDER
    if provider == "ollama":
        return _ollama(messages, tools=tools, temperature=temperature)
    if provider == "huggingface":
        return _huggingface(messages, tools=tools, temperature=temperature)
    if provider == "gemini":
        return _gemini(messages, tools=tools, temperature=temperature)
    if provider == "openai":
        return _openai(messages, tools=tools, temperature=temperature)
    if provider == "demo":
        return LLMResponse(content=_demo(messages), native_tools=False)
    if provider == "auto":
        for fn in (_ollama, _gemini, _huggingface):
            try:
                return fn(messages, tools=tools, temperature=temperature)
            except Exception:
                continue
        return LLMResponse(content=_demo(messages), native_tools=False)
    raise LLMError(f"Unknown LLM provider: {provider}")


def _post_json(
    url: str,
    payload: Dict[str, Any],
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 120,
) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        raise LLMError(f"HTTP {e.code} from {url}: {body[:500]}") from e
    except urllib.error.URLError as e:
        raise LLMError(f"Could not reach {url}: {e.reason}") from e


def _parse_args(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except Exception:
            return {}
    return {}


def _ollama_tools(tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["parameters"],
            },
        }
        for t in tools
    ]


def _ollama(
    messages: List[Message],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
) -> LLMResponse:
    url = f"{config.OLLAMA_BASE_URL}/api/chat"
    payload: Dict[str, Any] = {
        "model": config.OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature},
    }
    if tools:
        payload["tools"] = _ollama_tools(tools)
    try:
        res = _post_json(url, payload, timeout=180)
    except LLMError as e:
        if tools and "support" in str(e).lower() and "tool" in str(e).lower():
            raise ToolsUnsupportedError(str(e)) from e
        raise

    msg = res.get("message") or {}
    content = (msg.get("content") or "").strip()
    parsed_calls: List[ToolCall] = []
    for idx, tc in enumerate(msg.get("tool_calls") or []):
        fn = tc.get("function") or {}
        name = fn.get("name") or ""
        if name:
            parsed_calls.append(
                ToolCall(
                    name=name,
                    args=_parse_args(fn.get("arguments")),
                    call_id=tc.get("id") or f"call_{idx}",
                )
            )
    if not content and not parsed_calls:
        raise LLMError(f"Unexpected Ollama response: {str(res)[:400]}")
    return LLMResponse(
        content=content,
        tool_calls=parsed_calls,
        native_tools=bool(tools),
        raw_message=msg,
    )


def _openai_compatible(
    url: str,
    api_key: str,
    model: str,
    messages: List[Message],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
    label: str = "OpenAI",
) -> LLMResponse:
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if tools:
        payload["tools"] = _ollama_tools(tools)
        payload["tool_choice"] = "auto"
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        res = _post_json(url, payload, headers=headers, timeout=120)
    except LLMError as e:
        if tools and ("tool" in str(e).lower() or "function" in str(e).lower()) and "400" in str(e):
            raise ToolsUnsupportedError(str(e)) from e
        raise
    try:
        msg = res["choices"][0]["message"]
    except Exception as e:
        raise LLMError(f"Unexpected {label} response: {str(res)[:400]}") from e

    content = (msg.get("content") or "").strip()
    parsed_calls: List[ToolCall] = []
    for idx, tc in enumerate(msg.get("tool_calls") or []):
        fn = tc.get("function") or {}
        name = fn.get("name") or ""
        if name:
            parsed_calls.append(
                ToolCall(
                    name=name,
                    args=_parse_args(fn.get("arguments")),
                    call_id=tc.get("id") or f"call_{idx}",
                )
            )
    return LLMResponse(
        content=content,
        tool_calls=parsed_calls,
        native_tools=bool(tools),
        raw_message=msg,
    )


def _huggingface(
    messages: List[Message],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
) -> LLMResponse:
    if not config.HUGGINGFACE_API_KEY:
        raise LLMError(
            "HUGGINGFACE_API_KEY is not set. Get a free token at https://huggingface.co/settings/tokens"
        )
    return _openai_compatible(
        url="https://router.huggingface.co/v1/chat/completions",
        api_key=config.HUGGINGFACE_API_KEY,
        model=config.HUGGINGFACE_MODEL,
        messages=messages,
        tools=tools,
        temperature=temperature,
        label="HuggingFace",
    )


def _openai(
    messages: List[Message],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
) -> LLMResponse:
    if not config.OPENAI_API_KEY:
        raise LLMError("OPENAI_API_KEY is not set.")
    return _openai_compatible(
        url=f"{config.OPENAI_BASE_URL}/chat/completions",
        api_key=config.OPENAI_API_KEY,
        model=config.OPENAI_MODEL,
        messages=messages,
        tools=tools,
        temperature=temperature,
        label="OpenAI",
    )


def _gemini(
    messages: List[Message],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
) -> LLMResponse:
    if not config.GEMINI_API_KEY:
        raise LLMError(
            "GEMINI_API_KEY is not set. Get a free key at https://aistudio.google.com/app/apikey"
        )
    system_parts: List[str] = []
    contents: List[Dict[str, Any]] = []
    for m in messages:
        role = m.get("role", "user")
        if role == "system":
            system_parts.append(str(m.get("content", "")))
        elif role == "tool":
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": m.get("name") or "tool",
                                "response": {"result": str(m.get("content", ""))},
                            }
                        }
                    ],
                }
            )
        elif role == "assistant" and m.get("tool_calls"):
            parts: List[Dict[str, Any]] = []
            if m.get("content"):
                parts.append({"text": str(m["content"])})
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                parts.append(
                    {
                        "functionCall": {
                            "name": fn.get("name", ""),
                            "args": _parse_args(fn.get("arguments")),
                        }
                    }
                )
            contents.append({"role": "model", "parts": parts})
        else:
            contents.append(
                {
                    "role": "user" if role == "user" else "model",
                    "parts": [{"text": str(m.get("content", ""))}],
                }
            )
    if not contents:
        contents = [{"role": "user", "parts": [{"text": "Hello"}]}]

    payload: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 1024},
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    if tools:
        payload["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    }
                    for t in tools
                ]
            }
        ]
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
    )
    res = _post_json(url, payload, timeout=120)
    try:
        parts = res["candidates"][0]["content"]["parts"]
    except Exception as e:
        raise LLMError(f"Unexpected Gemini response: {str(res)[:400]}") from e

    text_chunks: List[str] = []
    parsed_calls: List[ToolCall] = []
    for idx, p in enumerate(parts):
        if "text" in p:
            text_chunks.append(p["text"])
        if "functionCall" in p:
            fc = p["functionCall"]
            parsed_calls.append(
                ToolCall(
                    name=fc.get("name", ""),
                    args=_parse_args(fc.get("args")),
                    call_id=f"call_{idx}",
                )
            )
    return LLMResponse(
        content="\n".join(text_chunks).strip(),
        tool_calls=parsed_calls,
        native_tools=bool(tools),
    )


def _demo(messages: List[Message]) -> str:
    last = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last = str(m.get("content", ""))
            break
    return (
        f"(Demo mode) I received your message: \"{last[:200]}\".\n\n"
        "I'm running in demo mode because no LLM provider is configured. "
        "To make me fully smart, install Ollama (free, local) and run `ollama pull llama3.2`, "
        "or set a free Hugging Face / Gemini API key in your .env file. "
        "I can still manage tasks, automations, notes, and reminders via the UI and built-in tools."
    )
