from __future__ import annotations
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except Exception:
    def load_dotenv(*args, **kwargs):  # type: ignore
        return False

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()

HOST = _get("FRIDAY_HOST", "0.0.0.0")
PORT = int(_get("FRIDAY_PORT", "7749"))
API_KEY = _get("FRIDAY_API_KEY", "")

LLM_PROVIDER = _get("FRIDAY_LLM_PROVIDER", "ollama").lower()  # ollama|huggingface|gemini|openai|demo

OLLAMA_BASE_URL = _get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = _get("OLLAMA_MODEL", "llama3.2")

HUGGINGFACE_API_KEY = _get("HUGGINGFACE_API_KEY", "")
HUGGINGFACE_MODEL = _get("HUGGINGFACE_MODEL", "meta-llama/Llama-3.2-3B-Instruct")

GEMINI_API_KEY = _get("GEMINI_API_KEY", "")
GEMINI_MODEL = _get("GEMINI_MODEL", "gemini-2.0-flash")

OPENAI_API_KEY = _get("OPENAI_API_KEY", "")
OPENAI_BASE_URL = _get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_MODEL = _get("OPENAI_MODEL", "gpt-4o-mini")

ASSISTANT_NAME = _get("FRIDAY_NAME", "Friday")
USER_NAME = _get("FRIDAY_USER_NAME", "Boss")

WORKSPACE_DIR = Path(_get("FRIDAY_WORKSPACE", str(BASE_DIR / "workspace"))).resolve()
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "friday.db"

# --- Storage backend: sqlite | mongodb ---
DB_BACKEND = _get("FRIDAY_DB_BACKEND", "sqlite").lower()
MONGODB_URI = _get("MONGODB_URI", "mongodb://127.0.0.1:27017")
MONGODB_DB = _get("MONGODB_DB", "openfriday")

# --- Single-user passcode lock (optional; leave empty to disable) ---
PASSCODE = _get("FRIDAY_PASSCODE", "")

# --- Voice / TTS ---
TTS_ENGINE = _get("FRIDAY_TTS_ENGINE", "edge").lower()  # edge | browser
TTS_VOICE = _get("FRIDAY_TTS_VOICE", "en-GB-SoniaNeural")
TTS_RATE = _get("FRIDAY_TTS_RATE", "+0%")

NTFY_TOPIC = _get("NTFY_TOPIC", "")
NTFY_SERVER = _get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")

# Safety: shell tool disabled by default; enable explicitly in config if you want it
ALLOW_SHELL = _get("FRIDAY_ALLOW_SHELL", "false").lower() == "true"

def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
