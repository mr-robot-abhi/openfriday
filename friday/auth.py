from __future__ import annotations
import difflib
import hashlib
import hmac
import re
import secrets
import threading
import time
from typing import Dict, Optional, Tuple
from . import config, db

_lock = threading.Lock()
_tokens: Dict[str, float] = {}  # token -> created_at
_PBKDF2_ROUNDS = 120_000


def _hash_passcode(code: str, salt: Optional[str] = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), bytes.fromhex(salt_hex), _PBKDF2_ROUNDS)
    return f"{salt_hex}${dk.hex()}"


def _verify_hash(code: str, stored: str) -> bool:
    try:
        salt_hex, expected_hex = stored.split("$", 1)
    except ValueError:
        return False
    computed = _hash_passcode(code, salt_hex).split("$", 1)[1]
    return hmac.compare_digest(computed, expected_hex)


def _normalize(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _has_passcode_hash() -> bool:
    return bool(db.get_setting("passcode_hash", ""))


def is_lock_enabled() -> bool:
    return _has_passcode_hash() or bool(config.PASSCODE)


def _store_voice_hint(code: str) -> None:
    # Stored ONLY locally in the user's DB settings for tolerant voice-unlock matching
    # (never returned by any API endpoint).
    db.set_setting("passcode_norm_hash", _hash_passcode(_normalize(code)))


def set_passcode(new_code: str) -> None:
    cleaned = new_code.strip()
    if not cleaned:
        raise ValueError("Passcode cannot be empty")
    db.set_setting("passcode_hash", _hash_passcode(cleaned))
    # Store normalized plain fallback? Better: store normalized token ONLY as fuzzy check
    # via phonetic/substring list hashed? Keep normalized string private in local DB settings
    # so speech recognition variants ("abby", "abi", "hey friday abhi") work reliably!
    db.set_setting("passcode_voice_phrase", _normalize(cleaned))
    # Revoke older unlock tokens? No, keep current caller authenticated via returned new token.
    db.log_activity("security", "Passcode updated")


def _phonetic(s: str) -> str:
    """Lightweight phonetic normalizer so speech-to-text variants match cleanly."""
    t = re.sub(r"[^a-z0-9]", "", (s or "").lower())
    # Collapse common STT substitutions (aspirated stops, vowel endings, doubles)
    t = t.replace("ph", "f").replace("bh", "b").replace("dh", "d").replace("kh", "k").replace("th", "t").replace("gh", "g")
    t = re.sub(r"(ey|ee|ie|y)$", "i", t)
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


def _voice_phrase_match(spoken: str, target_norm: str) -> bool:
    if not target_norm:
        return False
    spoken_clean = re.sub(r"[^a-z0-9\s]", " ", (spoken or "").lower()).strip()
    if not spoken_clean:
        return False
    tokens = spoken_clean.split()
    whole = "".join(tokens)
    if target_norm in whole:
        return True
    target_phon = _phonetic(target_norm)
    if target_phon and target_phon in _phonetic(whole):
        return True
    for tok in tokens:
        if len(tok) < 2:
            continue
        if difflib.SequenceMatcher(None, tok, target_norm).ratio() >= 0.72:
            return True
        if target_phon and difflib.SequenceMatcher(None, _phonetic(tok), target_phon).ratio() >= 0.8:
            return True
    return difflib.SequenceMatcher(None, whole, target_norm).ratio() >= 0.75


def verify_passcode(attempt: str, source: str = "text") -> bool:
    if not is_lock_enabled():
        return True
    attempt = (attempt or "").strip()
    if not attempt:
        return False

    stored_hash = db.get_setting("passcode_hash", "")
    if stored_hash:
        if _verify_hash(attempt, stored_hash):
            return True
        if source == "voice":
            vp = db.get_setting("passcode_voice_phrase", "")
            return _voice_phrase_match(attempt, vp or "")
        # Case-insensitive typed convenience fallback? Keep exact for typed passcode.
        return False

    # Configured via FRIDAY_PASSCODE in .env
    env_code = config.PASSCODE
    if not env_code:
        return True
    if hmac.compare_digest(attempt, env_code):
        return True
    if source == "voice":
        return _voice_phrase_match(attempt, _normalize(env_code))
    return False


def issue_token() -> str:
    tok = secrets.token_urlsafe(32)
    with _lock:
        _tokens[tok] = time.time()
    return tok


def validate_token(token: Optional[str]) -> bool:
    if not is_lock_enabled():
        return True
    if not token:
        return False
    with _lock:
        return token in _tokens


def revoke_token(token: Optional[str]) -> None:
    if not token:
        return
    with _lock:
        _tokens.pop(token, None)


def attempt_unlock(attempt: str, source: str = "text") -> Tuple[bool, Optional[str]]:
    if not verify_passcode(attempt, source=source):
        db.log_activity("security", f"Failed unlock attempt ({source})")
        return False, None
    tok = issue_token()
    db.log_activity("security", f"HUD unlocked via {source}")
    return True, tok
