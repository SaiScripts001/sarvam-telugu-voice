"""Session-only Sarvam API-key access for Anvaya.

A user can connect their own Sarvam API key for one session. The key
lives ONLY in this process's memory, in a dict keyed by a random
session id, and expires after a short TTL (default 2 hours). It is
never written to a file, database, log, or response — responses carry
only a masked identifier ("••••" + last 4). Removing the key or letting
it expire drops it immediately; a server restart drops every session.

Without a session key the backend falls back to the developer server
key (SARVAM_API_KEY env) if one is configured, otherwise to Free
Preview: a backend-enforced allowance of live-endpoint attempts per
client IP per day, after which the API asks the user to unlock by
connecting their own key.

Feature status is tracked per scope (one connected session, or the
server key) so one feature failing never locks the others.
"""

import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.services.sarvam import (
    BULBUL_MODEL,
    DICTATE_MODEL,
    LLM_MODEL,
    MAYURA_MODEL,
    SAARAS_MODEL,
    VISION_MODEL,
)

PROVIDER = "Sarvam AI"
SESSION_HEADER = "X-Anvaya-Session"
DEFAULT_SESSION_TTL_SECONDS = 2 * 60 * 60
DEFAULT_FREE_PREVIEW_LIMIT = 20
MAX_SESSIONS = 1000

# Feature registry: the single source for /access/status features.
# Implemented features are live Sarvam calls; the rest are honest
# upcoming/preview entries that never claim to work.
FEATURES: dict[str, dict] = {
    "companion": {
        "name": "Companion",
        "model": LLM_MODEL,
        "implemented": True,
        "idle_status": "not_tested",
        "note": "Sarvam 105B Conversations companion replies.",
    },
    "saaras": {
        "name": "Saaras",
        "model": SAARAS_MODEL,
        "implemented": True,
        "idle_status": "not_tested",
        "note": "Speech-to-text for consented family recordings, all 10 app languages.",
    },
    "mayura": {
        "name": "Mayura Translate",
        "model": MAYURA_MODEL,
        "implemented": True,
        "idle_status": "not_tested",
        "note": "Translation; Urdu pairs use sarvam-translate:v1.",
    },
    "bulbul": {
        "name": "Bulbul",
        "model": BULBUL_MODEL,
        "implemented": True,
        "idle_status": "not_tested",
        "note": "Read-aloud voices; no Urdu voice, so Urdu uses the labelled browser fallback.",
    },
    "vision": {
        "name": "Sarvam Vision",
        "model": VISION_MODEL,
        "implemented": True,
        "idle_status": "not_tested",
        "note": "Reading family letters, photos and PDFs (async parse job).",
    },
    "dictate": {
        "name": "Sarvam Dictate",
        "model": DICTATE_MODEL,
        "implemented": True,
        "idle_status": "not_tested",
        "note": "Finished text from speech; long stories use the job flow or batch transcription.",
    },
    "voice_agents": {
        "name": "Sarvam Voice Agents",
        "model": None,
        "implemented": False,
        "idle_status": "upcoming",
        "note": "Planned for guided family calls; not wired up yet.",
    },
    "own_voice": {
        "name": "Own Voice",
        "model": "voice-cloning-beta",
        "implemented": True,
        "idle_status": "not_tested",
        "note": (
            "A consented own voice (beta): create, preview and delete. "
            "No Urdu voice; voices are shared in the key owner's workspace."
        ),
    },
}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def session_ttl_seconds() -> int:
    return max(0, _env_int("ANVAYA_ACCESS_SESSION_TTL_SECONDS",
                           DEFAULT_SESSION_TTL_SECONDS))


def free_preview_limit() -> int:
    return max(0, _env_int("ANVAYA_FREE_PREVIEW_LIMIT",
                           DEFAULT_FREE_PREVIEW_LIMIT))


def mask_key(api_key: str) -> str:
    """The only form of a key that may ever leave the server."""
    return "••••" + api_key[-4:] if len(api_key) >= 4 else "••••"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fresh_feature_state(connected: bool) -> dict[str, dict]:
    state = {}
    for feature_id, spec in FEATURES.items():
        if not spec["implemented"]:
            status = spec["idle_status"]  # upcoming / preview, key or not
        elif connected:
            status = "not_tested"
        else:
            status = "preview"  # Free Preview demo fallback, not live
        state[feature_id] = {
            "status": status,
            "last_error_category": None,
            "last_checked_at": None,
        }
    return state


@dataclass
class SessionEntry:
    """One connected key. Ephemeral by design — memory only."""

    api_key: str = field(repr=False)  # never in a repr/log line
    connected_at: str
    expires_at: float  # time.time() epoch
    features: dict = field(default_factory=lambda: _fresh_feature_state(True))

    @property
    def masked_identifier(self) -> str:
        return mask_key(self.api_key)


_lock = threading.Lock()
_sessions: dict[str, SessionEntry] = {}
# Feature status for the developer server key (env scope).
_env_features: dict[str, dict] = _fresh_feature_state(True)
# Free Preview attempts, keyed by (UTC date, client IP). The IP is the
# enforcement key on purpose: a client-supplied session id could be
# rotated to reset the allowance, the socket IP cannot.
_free_attempts: dict[tuple[str, str], int] = {}


def reset_access_state() -> None:
    """Drop every session, feature record and Free Preview counter (tests)."""
    with _lock:
        _sessions.clear()
        _free_attempts.clear()
        _env_features.clear()
        _env_features.update(_fresh_feature_state(True))


def _prune_expired(now: float) -> None:
    expired = [sid for sid, e in _sessions.items() if e.expires_at <= now]
    for sid in expired:
        del _sessions[sid]


def create_session(api_key: str) -> tuple[str, SessionEntry]:
    """Store a validated key in memory under a fresh random session id."""
    now = time.time()
    entry = SessionEntry(
        api_key=api_key,
        connected_at=_now_iso(),
        expires_at=now + session_ttl_seconds(),
    )
    session_id = secrets.token_urlsafe(32)
    with _lock:
        _prune_expired(now)
        while len(_sessions) >= MAX_SESSIONS:
            # Evict the oldest session rather than growing without bound.
            oldest = min(_sessions, key=lambda sid: _sessions[sid].expires_at)
            del _sessions[oldest]
        _sessions[session_id] = entry
    return session_id, entry


def get_session(session_id: str | None) -> SessionEntry | None:
    """Look up a live session; an expired one is dropped, never revived."""
    if not session_id:
        return None
    now = time.time()
    with _lock:
        _prune_expired(now)
        return _sessions.get(session_id)


def delete_session(session_id: str | None) -> bool:
    """Remove a session key immediately. Returns True if one existed."""
    if not session_id:
        return False
    with _lock:
        return _sessions.pop(session_id, None) is not None


def record_feature(scope: str | None, feature: str, status: str,
                   error_category: str | None = None) -> None:
    """Update one feature's status for a scope ("env" or a session id).

    Free Preview (scope None) records nothing: demo fallbacks must not
    mark a feature failed for a key that was never connected.
    """
    if scope is None or feature not in FEATURES:
        return
    with _lock:
        if scope == "env":
            state = _env_features
        else:
            entry = _sessions.get(scope)
            if entry is None:
                return
            state = entry.features
        if status == "unavailable" and state[feature]["status"] == "working":
            # e.g. Bulbul has no Urdu voice but works in other
            # languages: keep "working", remember the category.
            status = "working"
        state[feature] = {
            "status": status,
            "last_error_category": error_category,
            "last_checked_at": _now_iso(),
        }


def features_payload(scope: str | None, connected: bool) -> dict[str, dict]:
    """Feature-level status for /access/status and connect responses."""
    with _lock:
        if scope == "env":
            state = {k: dict(v) for k, v in _env_features.items()}
        elif scope is not None and scope in _sessions:
            state = {k: dict(v) for k, v in _sessions[scope].features.items()}
        else:
            state = _fresh_feature_state(connected)
    payload = {}
    for feature_id, spec in FEATURES.items():
        entry = state.get(feature_id, {})
        status = entry.get("status", spec["idle_status"])
        note = spec["note"]
        if spec["implemented"] and not connected:
            note = ("Free Preview: labelled demo fallback only. "
                    "Connect a Sarvam key for live use.")
        elif status == "working":
            note = "Last live call succeeded. " + note
        elif status == "failed":
            note = ("Last live call failed; other features are unaffected. "
                    + note)
        elif status == "not_tested":
            note = "Connected; not tested yet in this session. " + note
        payload[feature_id] = {
            "name": spec["name"],
            "model": spec["model"],
            "status": status,
            "implemented": spec["implemented"],
            "note": note,
            "last_error_category": entry.get("last_error_category"),
            "last_checked_at": entry.get("last_checked_at"),
        }
    return payload


def free_preview_status(ip: str) -> dict:
    """This IP's Free Preview allowance for today (UTC)."""
    limit = free_preview_limit()
    today = datetime.now(timezone.utc).date().isoformat()
    with _lock:
        used = _free_attempts.get((today, ip), 0)
    return {"limit": limit, "used": used, "remaining": max(0, limit - used)}


def consume_free_preview(ip: str) -> dict | None:
    """Count one Free Preview attempt.

    Returns the updated allowance, or None when it is already exhausted
    (the caller then answers 429 quota + unlock, without calling Sarvam).
    """
    limit = free_preview_limit()
    today = datetime.now(timezone.utc).date().isoformat()
    with _lock:
        # Drop stale days so the counter dict cannot grow forever.
        for key in [k for k in _free_attempts if k[0] != today]:
            del _free_attempts[key]
        used = _free_attempts.get((today, ip), 0)
        if used >= limit:
            return None
        used += 1
        _free_attempts[(today, ip)] = used
    return {"limit": limit, "used": used, "remaining": max(0, limit - used)}
