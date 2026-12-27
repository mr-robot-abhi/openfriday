from __future__ import annotations
import asyncio
import datetime
import random
import re
from typing import Dict, List, Optional
from . import config, db

# Curated female neural voices (edge-tts — free, natural, zero API key).
FEMALE_VOICES: List[Dict[str, str]] = [
    {
        "id": "en-GB-SoniaNeural",
        "label": "Sonia — British RP (Refined & Warm)",
        "accent": "British",
        "sample": "Good day, Sir. Sonia voice profile online. All systems are operating within normal parameters.",
    },
    {
        "id": "en-GB-LibbyNeural",
        "label": "Libby — British (Bright & Friendly)",
        "accent": "British",
        "sample": "Hello there, Boss. Libby voice profile ready whenever you need me.",
    },
    {
        "id": "en-GB-MaisieNeural",
        "label": "Maisie — British (Crisp & Sharp)",
        "accent": "British",
        "sample": "Welcome back, Sir. Maisie online and awaiting your orders.",
    },
    {
        "id": "en-IE-EmilyNeural",
        "label": "Emily — Irish (Classic MCU Friday)",
        "accent": "Irish",
        "sample": "Systems online, Boss. Standing by for your command.",
    },
    {
        "id": "en-US-AriaNeural",
        "label": "Aria — US (Crisp Assistant)",
        "accent": "US",
        "sample": "Hello Boss. Aria voice profile active and ready.",
    },
    {
        "id": "en-US-AvaNeural",
        "label": "Ava — US (Warm & Conversational)",
        "accent": "US",
        "sample": "Welcome back. Let's get things moving whenever you're ready.",
    },
]

_VALID_VOICE_IDS = {v["id"] for v in FEMALE_VOICES}


def edge_tts_available() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except Exception:
        return False


def get_voice_config() -> Dict[str, str]:
    engine = (db.get_setting("tts_engine") or config.TTS_ENGINE or "edge").lower()
    voice = db.get_setting("tts_voice") or config.TTS_VOICE or "en-GB-SoniaNeural"
    rate = db.get_setting("tts_rate") or config.TTS_RATE or "+0%"
    if voice not in _VALID_VOICE_IDS:
        voice = "en-GB-SoniaNeural"
    return {
        "engine": engine if engine in ("edge", "browser") else "edge",
        "voice": voice,
        "rate": rate,
        "edge_available": "true" if edge_tts_available() else "false",
    }


def set_voice_config(engine: Optional[str] = None, voice: Optional[str] = None, rate: Optional[str] = None) -> Dict[str, str]:
    if engine in ("edge", "browser"):
        db.set_setting("tts_engine", engine)
    if voice and voice in _VALID_VOICE_IDS:
        db.set_setting("tts_voice", voice)
    if rate and re.match(r"^[+-]\d{1,2}%$", rate.strip()):
        db.set_setting("tts_rate", rate.strip())
    return get_voice_config()


def clean_for_speech(text: str) -> str:
    """Strip markdown, code blocks, URLs, and symbols so TTS sounds natural."""
    s = text or ""
    s = re.sub(r"```[\s\S]*?```", " code block omitted. ", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"https?://\S+", " link ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[*_#>`~|]+", " ", s)
    s = re.sub(r"^\s*[-•]\s+", "", s, flags=re.M)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1200]


async def _synth_edge_async(text: str, voice: str, rate: str) -> bytes:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    chunks: List[bytes] = []
    async for chunk in comm.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.append(chunk["data"])
    return b"".join(chunks)


def synthesize_mp3(text: str, voice: Optional[str] = None, rate: Optional[str] = None) -> bytes:
    cfg = get_voice_config()
    use_voice = voice if (voice and voice in _VALID_VOICE_IDS) else cfg["voice"]
    use_rate = rate if (rate and re.match(r"^[+-]\d{1,2}%$", rate.strip())) else cfg["rate"]
    cleaned = clean_for_speech(text)
    if not cleaned:
        raise ValueError("Nothing to speak")
    return asyncio.run(_synth_edge_async(cleaned, use_voice, use_rate))


def build_welcome_message() -> Dict[str, str]:
    now = datetime.datetime.now()
    hour = now.hour
    if hour < 12:
        tod = "Good morning"
        vibe = random.choice([
            "Hope you slept well — ready to conquer the morning?",
            "Fresh start today. Shall we review your priorities?",
            "Tea or coffee first, or straight into the mission?",
        ])
    elif hour < 17:
        tod = "Good afternoon"
        vibe = random.choice([
            "How is your day going so far?",
            "How's the day treating you? All systems are standing by.",
            "Right on schedule. What are we tackling this afternoon?",
        ])
    else:
        tod = "Good evening"
        vibe = random.choice([
            "How was your day?",
            "Long day? Everything is ready whenever you are.",
            "All quiet on my end. Care to wrap up a few objectives or start something new?",
        ])

    honorific = config.USER_NAME or "Boss"
    open_tasks = len(db.list_tasks(status="open"))
    active_autos = sum(1 for a in db.list_automations() if a.get("enabled"))
    date_line = now.strftime("%A, %B %d")

    parts = [f"Welcome back, {honorific}. {tod} — it's {date_line}."]
    if open_tasks == 0:
        parts.append("Your task list is completely clear.")
    elif open_tasks == 1:
        parts.append("You have one open task waiting.")
    else:
        parts.append(f"You have {open_tasks} open tasks on deck.")
    if active_autos:
        parts.append(f"{active_autos} automated protocol{'s are' if active_autos != 1 else ' is'} active.")
    parts.append(vibe)

    text = " ".join(parts)
    return {
        "text": text,
        "spoken": text,
        "time_of_day": tod,
        "open_tasks": str(open_tasks),
        "active_autos": str(active_autos),
    }
