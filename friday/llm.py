from __future__ import annotations
import json
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional
from . import config

Message = Dict[str, str]  # {"role": "system"|"user"|"assistant", "content": "..."}

class LLMError(Exception):
    pass

def chat(messages: List[Message], temperature: float = 0.4) -> str:
    provider = config.LLM_PROVIDER
    if provider == "ollama":
        return _ollama(messages, temperature)
    if provider == "huggingface":
        return _huggingface(messages, temperature)
    if provider == "gemini":
        return _gemini(messages, temperature)
    if provider == "openai":
        return _openai(messages, temperature)
    if provider == "demo":
        return _demo(messages)
    # auto-detect: try ollama then hf then gemini then demo
    if provider == "auto":
        for fn in (_ollama, _gemini, _huggingface):
            try:
                return fn(messages, temperature)
            except Exception:
                continue
        return _demo(messages)
    raise LLMError(f"Unknown LLM provider: {provider}")


def _post_json(url: str, payload: Dict[str, Any], headers: Optional[Dict[str, str]] = None, timeout: int = 120) -> Dict[str, Any]:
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


def _ollama(messages: List[Message], temperature: float) -> str:
    url = f"{config.OLLAMA_BASE_URL}/api/chat"
    payload = {
        "model": config.OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature},
    }
    res = _post_json(url, payload, timeout=180)
    # ollama returns {"message": {"content": "..."}}
    msg = res.get("message") or {}
    content = msg.get("content")
    if not content:
        raise LLMError(f"Unexpected Ollama response: {str(res)[:400]}")
    return content


def _huggingface(messages: List[Message], temperature: float) -> str:
    if not config.HUGGINGFACE_API_KEY:
        raise LLMError("HUGGINGFACE_API_KEY is not set. Get a free token at https://huggingface.co/settings/tokens")
    # Use the OpenAI-compatible router endpoint (works for many HF models)
    url = "https://router.huggingface.co/v1/chat/completions"
    payload = {
        "model": config.HUGGINGFACE_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": 1024,
    }
    headers = {"Authorization": f"Bearer {config.HUGGINGFACE_API_KEY}"}
    res = _post_json(url, payload, headers=headers, timeout=120)
    try:
        return res["choices"][0]["message"]["content"]
    except Exception as e:
        # Fallback: old inference API style
        raise LLMError(f"Unexpected HuggingFace response: {str(res)[:400]}") from e


def _gemini(messages: List[Message], temperature: float) -> str:
    if not config.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not set. Get a free key at https://aistudio.google.com/app/apikey")
    # Convert messages to Gemini format
    system_parts = []
    contents = []
    for m in messages:
        role = m.get("role", "user")
        text = m.get("content", "")
        if role == "system":
            system_parts.append(text)
        else:
            contents.append({"role": "user" if role == "user" else "model", "parts": [{"text": text}]})
    if not contents:
        contents = [{"role": "user", "parts": [{"text": "Hello"}]}]
    payload: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 1024},
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
    res = _post_json(url, payload, timeout=120)
    try:
        return res["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:
        raise LLMError(f"Unexpected Gemini response: {str(res)[:400]}") from e


def _openai(messages: List[Message], temperature: float) -> str:
    if not config.OPENAI_API_KEY:
        raise LLMError("OPENAI_API_KEY is not set.")
    url = f"{config.OPENAI_BASE_URL}/chat/completions"
    payload = {
        "model": config.OPENAI_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    headers = {"Authorization": f"Bearer {config.OPENAI_API_KEY}"}
    res = _post_json(url, payload, headers=headers, timeout=120)
    try:
        return res["choices"][0]["message"]["content"]
    except Exception as e:
        raise LLMError(f"Unexpected OpenAI response: {str(res)[:400]}") from e


def _demo(messages: List[Message]) -> str:
    # Offline fallback so the app still runs with no keys.
    last = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last = m.get("content", "")
            break
    return (
        f"(Demo mode) I received your message: \"{last[:200]}\".\n\n"
        "I'm running in demo mode because no LLM provider is configured. "
        "To make me fully smart, install Ollama (free, local) and run `ollama pull llama3.2`, "
        "or set a free Hugging Face / Gemini API key in your .env file. "
        "I can still manage tasks, automations, notes, and reminders via the UI and built-in tools."
    )
