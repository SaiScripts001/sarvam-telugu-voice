"""Anvaya Living Family World — persistent-ish DEMO identity service.

This is a clearly labelled demo, not real authentication:

- Families, members, invitations, sessions, preferences and devices
  live in server memory and are mirrored to a JSON file under
  ``backend/data/world_demo.json`` (override with the
  ``ANVAYA_WORLD_DATA_FILE`` environment variable) so a demo family
  survives a backend restart. Nothing here is a real credential:
  session tokens are demo tokens (only their SHA-256 hash is kept),
  profile switching is demo verification (no password/PIN is checked,
  and every response says so), and all seeded people/content are
  fictional examples.
- Private items are visible to their owner only — never to other
  members, never in search results for anyone else. Shared-device
  profiles expose name / relationship / avatar initial only.
- No ranking, score or priority exists anywhere in this module:
  search results are ordered by date, and every member matters
  equally.
- Every error is polished JSON ``{error: {title, message, retry}}``
  (see ``WorldError`` and the handlers in ``app.main``); raw
  validation/exception text never reaches the client.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import threading
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

DEMO_NOTE = (
    "Demo identity: families and sessions are kept in memory and in "
    "a local demo JSON file so they survive a restart. This is not "
    "real sign-in — no password is checked and no real family data "
    "is held."
)
DEMO_VERIFICATION_LABEL = (
    "Demo verification — tapping a profile switches to it without a "
    "password or PIN. A real release would ask the person to verify."
)

LANGUAGES = {
    "te-IN": "Telugu", "hi-IN": "Hindi", "en-IN": "English",
    "kn-IN": "Kannada", "ta-IN": "Tamil", "ml-IN": "Malayalam",
    "bn-IN": "Bengali", "gu-IN": "Gujarati", "or-IN": "Odia",
    "ur-IN": "Urdu",
}
_LANGUAGE_ALIASES = {name.lower(): code for code, name in LANGUAGES.items()}
_LANGUAGE_ALIASES.update({code.split("-")[0]: code for code in LANGUAGES})
_LANGUAGE_ALIASES["od-in"] = "or-IN"  # Sarvam spelling of Odia

SEARCH_TYPES = (
    "members", "memories", "photos", "voice", "transcripts",
    "messages", "letters", "recipes", "questions", "activities",
    "storybooks",
)
_TYPE_ALIASES = {
    "member": "members", "memory": "memories", "photo": "photos",
    "voice_message": "voice", "voice_messages": "voice",
    "transcript": "transcripts", "message": "messages",
    "letter": "letters", "recipe": "recipes", "question": "questions",
    "activity": "activities", "storybook": "storybooks",
    "story": "memories", "stories": "memories", "journal": "memories",
    "draft": "letters", "tradition": "recipes",
}

DEMO_FAMILY_ID = "demo-family"
_SESSION_DAYS = 30


class WorldError(Exception):
    """A polished, user-safe error: {error:{title,message,retry}}."""

    def __init__(self, status_code: int, title: str, message: str,
                 retry: bool = True):
        super().__init__(message)
        self.status_code = status_code
        self.title = title
        self.message = message
        self.retry = retry

    def payload(self) -> dict:
        return {"error": {"title": self.title, "message": self.message,
                          "retry": self.retry}}


def _bad(title: str, message: str, status: int = 422,
         retry: bool = True) -> WorldError:
    return WorldError(status, title, message, retry)


# --- Seed: fictional extended family + rich searchable content ----------
# Member ids intentionally match app.services.family's seed (sai,
# sister, thatha, ...) so universal search can apply that module's
# visibility rules to its items for the same people.

def _seed_member(mid, name, relationship, language, interests,
                 created="2025-01-05T09:00:00+00:00"):
    return {
        "id": mid, "family_id": DEMO_FAMILY_ID, "name": name,
        "relationship": relationship, "language": language,
        "avatar_initial": (name.strip()[:1] or "?").upper(),
        "is_creator": mid == "sai", "interests": list(interests),
        "created_at": created, "fictional_demo": True,
    }


def _seed_members() -> dict:
    rows = [
        ("thatha", "Thatha (example)", "grandfather", "te-IN",
         ["old radio songs", "village stories"]),
        ("ammamma", "Ammamma (example)", "grandmother", "te-IN",
         ["recipes", "festival mornings", "gardening"]),
        ("nanna", "Nanna (example)", "father", "te-IN",
         ["cricket", "old photographs"]),
        ("amma", "Amma (example)", "mother", "te-IN",
         ["cooking", "temple visits", "songs"]),
        ("sai", "Sai", "self / son / brother", "te-IN",
         ["building apps", "music", "movies"]),
        ("sister", "Keerthi (example)", "sister", "te-IN",
         ["painting", "childhood games"]),
        ("cousin-ananya", "Ananya (example)", "cousin", "kn-IN",
         ["photography", "travel"]),
        ("cousin-arjun", "Arjun (example)", "cousin", "ta-IN",
         ["football", "cooking experiments"]),
        ("cousin-meera", "Meera (example)", "cousin", "hi-IN",
         ["books", "classical dance"]),
        ("uncle-ravi", "Ravi Mavayya (example)", "uncle", "te-IN",
         ["family traditions", "gardening"]),
        ("aunt-lakshmi", "Lakshmi Attayya (example)", "aunt", "te-IN",
         ["festivals", "recipes"]),
        ("child-aarav", "Aarav (example)", "child (of uncle and aunt)",
         "te-IN", ["drawing", "stories"]),
        ("guardian-padma", "Padma (example)", "guardian", "te-IN",
         ["school days", "family history"]),
    ]
    return {r[0]: _seed_member(*r) for r in rows}


def _item(iid, type_, title, body, owner, visibility, created,
          keywords, recipients=(), language="te-IN"):
    return {
        "id": iid, "type": type_, "title": title, "body": body,
        "owner_id": owner, "family_id": DEMO_FAMILY_ID,
        "visibility": visibility,
        "approved_recipient_ids": list(recipients),
        "keywords": list(keywords), "language": language,
        "created_at": created, "source": "world_seed",
        "fictional_demo": True,
    }


def _seed_items() -> list[dict]:
    return [
        # Memories
        _item("w-mem-radio", "memories",
              "Thatha and the old radio (example)",
              "Festival mornings began with the old radio and "
              "Thatha humming along before anyone else woke.",
              "thatha", "family", "2025-01-14T06:30:00+00:00",
              ["radio", "festival", "morning", "రేడియో", "పండుగ",
               "తాతయ్య", "katha"]),
        _item("w-mem-mango", "memories",
              "Mango season at Ammamma's house (example)",
              "Every summer the cousins raced for the first ripe "
              "mango from the tree behind Ammamma's house.",
              "ammamma", "family", "2025-05-20T10:00:00+00:00",
              ["mango", "summer", "cousins", "మామిడి", "అమ్మమ్మ",
               "వేసవి"]),
        _item("w-mem-sai-private", "memories",
              "A note only for me (example)",
              "Private memory with the unique word velvetmoon — "
              "only its owner may ever find this in search.",
              "sai", "private", "2025-11-02T21:00:00+00:00",
              ["velvetmoon", "private", "నా జ్ఞాపకం"]),
        _item("w-mem-sister-private", "memories",
              "Keerthi's private page (example)",
              "Private memory with the unique word silverkite — "
              "only Keerthi may ever find this in search.",
              "sister", "private", "2025-11-03T21:00:00+00:00",
              ["silverkite", "private"]),
        # Photos
        _item("w-photo-sunset", "photos",
              "Same sunset, four cities (example)",
              "The cousins photographed the same evening sky from "
              "Hyderabad, Bengaluru, Chennai and Pune.",
              "cousin-ananya", "family", "2025-08-15T18:45:00+00:00",
              ["sunset", "photo", "cities", "సూర్యాస్తమయం", "ఫోటో"]),
        _item("w-photo-school", "photos",
              "First day of school (example)",
              "Padma kept this photograph of the first school day, "
              "uniforms a little too big for everyone.",
              "guardian-padma", "family", "2024-06-10T08:00:00+00:00",
              ["school", "photograph", "childhood", "బడి", "పాఠశాల"]),
        _item("w-photo-festival", "photos",
              "Festival morning at home (example)",
              "Marigolds, lamps and everyone in new clothes before "
              "the festival breakfast.",
              "amma", "family", "2025-10-20T07:15:00+00:00",
              ["festival", "lamps", "marigold", "పండుగ", "దీపాలు"]),
        # Voice + transcripts
        _item("w-voice-thatha", "voice",
              "Thatha's voice: the village well (example)",
              "A two-minute voice memory about the village well, "
              "shared with Sai and Keerthi.",
              "thatha", "members", "2025-02-02T17:00:00+00:00",
              ["voice", "village", "well", "గొంతు", "ఊరు", "బావి"],
              recipients=["sai", "sister"]),
        _item("w-voice-amma", "voice",
              "Amma singing at dawn (example)",
              "Amma's morning song, kept so the house can hear it "
              "in any city.",
              "amma", "family", "2025-03-08T05:45:00+00:00",
              ["song", "voice", "dawn", "పాట", "అమ్మ"]),
        _item("w-transcript-radio", "transcripts",
              "Transcript: Thatha's radio story (example)",
              "Written words of the radio story, in Telugu and "
              "English, for anyone who prefers to read.",
              "thatha", "family", "2025-01-15T09:00:00+00:00",
              ["transcript", "radio", "read", "రేడియో", "కథ"]),
        _item("w-transcript-ammamma", "transcripts",
              "Transcript: Ammamma's garden (example)",
              "Ammamma describes her curry-leaf plant and the "
              "neighbours who borrow from it.",
              "ammamma", "family", "2025-04-11T09:30:00+00:00",
              ["transcript", "garden", "curry leaf", "తోట",
               "కరివేపాకు"]),
        # Messages + letters
        _item("w-msg-sunday", "messages",
              "Sunday call, same time? (example)",
              "Amma's message asking everyone to join the Sunday "
              "call after lunch, from wherever they are.",
              "amma", "family", "2025-09-07T11:00:00+00:00",
              ["sunday", "call", "message", "ఆదివారం", "ఫోన్"]),
        _item("w-msg-sai-private", "messages",
              "Draft message I never sent (example)",
              "Private draft with the unique word quietharbor — "
              "only Sai may ever find this.",
              "sai", "private", "2025-12-01T22:00:00+00:00",
              ["quietharbor", "draft", "private"]),
        _item("w-letter-uncle", "letters",
              "A letter from Ravi Mavayya (example)",
              "Uncle writes about how the family welcomes the new "
              "year, and why the first sweet is always shared.",
              "uncle-ravi", "family", "2025-01-01T10:00:00+00:00",
              ["letter", "new year", "tradition", "ఉత్తరం",
               "కొత్త సంవత్సరం", "మావయ్య"]),
        _item("w-letter-aunt", "letters",
              "Lakshmi Attayya's festival letter (example)",
              "Aunt describes the festival kitchen of her "
              "childhood, sent to Sai and Keerthi.",
              "aunt-lakshmi", "members", "2025-10-18T10:00:00+00:00",
              ["letter", "festival", "kitchen", "ఉత్తరం", "అత్తయ్య"],
              recipients=["sai", "sister"]),
        # Recipes
        _item("w-recipe-pongal", "recipes",
              "Ammamma's pongal (example)",
              "Rice, moong dal, pepper and ghee — Ammamma's "
              "festival pongal, step by step in her words.",
              "ammamma", "family", "2025-01-14T08:00:00+00:00",
              ["pongal", "recipe", "festival", "పొంగలి", "వంటకం",
               "అమ్మమ్మ"]),
        _item("w-recipe-pulusu", "recipes",
              "Amma's tomato pulusu (example)",
              "Tangy tomato pulusu the way Amma makes it on rainy "
              "evenings, with a little jaggery at the end.",
              "amma", "family", "2025-07-19T19:00:00+00:00",
              ["pulusu", "tomato", "recipe", "పులుసు", "వంటకం",
               "టమాటా"]),
        _item("w-recipe-arjun", "recipes",
              "Arjun's masala dosa experiment (example)",
              "A cousin's dosa experiment, rated by the whole "
              "family over a video call.",
              "cousin-arjun", "family", "2025-06-22T09:00:00+00:00",
              ["dosa", "recipe", "experiment", "దోస", "వంటకం"]),
        # Questions
        _item("w-q-childhood", "questions",
              "What did your childhood street sound like? (example)",
              "One question between generations, for Thatha and "
              "Ammamma whenever it feels right.",
              "sai", "family", "2025-02-20T12:00:00+00:00",
              ["question", "childhood", "street", "ప్రశ్న", "చిన్నప్పుడు"]),
        _item("w-q-recipe", "questions",
              "Who taught you your first recipe? (example)",
              "A gentle question for Amma and Lakshmi Attayya "
              "about the first dish they ever cooked.",
              "sister", "family", "2025-03-15T12:00:00+00:00",
              ["question", "recipe", "first dish", "ప్రశ్న", "వంట"]),
        # Activities
        _item("w-act-walk", "activities",
              "Same evening walk, every city (example)",
              "Everyone walks at six in their own city and shares "
              "one thing they saw.",
              "nanna", "family", "2025-09-14T18:00:00+00:00",
              ["walk", "activity", "evening", "నడక", "సాయంత్రం"]),
        _item("w-act-drawing", "activities",
              "Aarav draws the family tree (example)",
              "Aarav's drawing activity: every name on one big "
              "tree, grandparents at the roots.",
              "child-aarav", "family", "2025-08-30T16:00:00+00:00",
              ["drawing", "family tree", "activity", "బొమ్మ",
               "కుటుంబం"]),
        # Storybooks
        _item("w-book-radio", "storybooks",
              "The Radio That Woke the Village — storybook (example)",
              "Thatha's radio story as a small illustrated "
              "storybook for Aarav, in Telugu and English.",
              "thatha", "family", "2025-05-05T10:00:00+00:00",
              ["storybook", "radio", "village", "కథల పుస్తకం",
               "రేడియో"]),
        _item("w-book-mango", "storybooks",
              "The First Mango — storybook (example)",
              "Ammamma's mango-season memory as a storybook the "
              "cousins read to Aarav together.",
              "ammamma", "family", "2025-05-25T10:00:00+00:00",
              ["storybook", "mango", "summer", "కథల పుస్తకం",
               "మామిడి"]),
    ]


def _default_preferences(member: dict) -> dict:
    return {
        "member_id": member["id"],
        "language": member.get("language") or "en-IN",
        "language_name": LANGUAGES.get(member.get("language"), "English"),
        "voice_text": "both",
        "accessibility": {
            "large_text": False, "high_contrast": False,
            "reduce_motion": False, "captions": True,
        },
        "font_size": "medium",
        "theme": "warm",
        "notifications": {
            "family_messages": True, "reminders": True,
            "weekly_digest": False,
        },
        "interests": list(member.get("interests") or []),
        "demo": True,
    }


def _seed_store() -> dict:
    members = _seed_members()
    return {
        "version": 1,
        "families": {
            DEMO_FAMILY_ID: {
                "id": DEMO_FAMILY_ID,
                "name": "Our Family (demo)",
                "created_by": "sai",
                "created_at": "2025-01-05T09:00:00+00:00",
                "fictional_demo": True,
            },
        },
        "members": members,
        "invitations": {},
        "sessions": {},  # sha256(token) -> session; raw token never kept
        "preferences": {mid: _default_preferences(m)
                        for mid, m in members.items()},
        "devices": {
            "device-sai-phone-demo": {
                "id": "device-sai-phone-demo", "member_id": "sai",
                "family_id": DEMO_FAMILY_ID,
                "label": "Sai's phone (demo)", "platform": "demo",
                "status": "active",
                "created_at": "2025-01-05T09:05:00+00:00",
                "last_seen_at": "2025-01-05T09:05:00+00:00",
                "fictional_demo": True,
            },
        },
        "items": _seed_items(),
    }


# --- Persistence (demo JSON file) ----------------------------------------

_lock = threading.RLock()
_data_file_override: Path | None = None


def data_file() -> Path:
    if _data_file_override is not None:
        return _data_file_override
    env = os.environ.get("ANVAYA_WORLD_DATA_FILE")
    if env:
        return Path(env)
    # backend/data/world_demo.json (this file is backend/app/services/)
    return Path(__file__).resolve().parents[2] / "data" / "world_demo.json"


def _load_store() -> dict:
    path = data_file()
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and "families" in loaded:
                store = _seed_store()
                for key in ("families", "members", "invitations",
                            "sessions", "preferences", "devices"):
                    if isinstance(loaded.get(key), dict):
                        store[key].update(loaded[key])
                # Seeded content always comes from code, so new seed
                # items appear without wiping demo identity state.
                return store
        except (OSError, ValueError):
            pass  # corrupt demo file: fall back to the seed, never crash
    return _seed_store()


_store: dict = _load_store()


def _save() -> None:
    """Mirror identity state to the demo JSON file (best effort)."""
    try:
        path = data_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {k: _store[k] for k in
                   ("version", "families", "members", "invitations",
                    "sessions", "preferences", "devices")}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass  # in-memory demo keeps working if the disk is unavailable


def reset_world_store(path: str | Path | None = None,
                      load_existing: bool = False) -> None:
    """Reset to the fictional seed (tests). ``path`` redirects the
    demo JSON file; with ``load_existing`` the store is reloaded from
    that file instead, which is how persistence is verified."""
    global _store, _data_file_override
    with _lock:
        _data_file_override = Path(path) if path is not None else None
        _store = _load_store() if load_existing else _seed_store()


# --- Helpers --------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _text(body: dict, *fields: str, required: bool = False,
          label: str = "This field", max_length: int = 120) -> str:
    for field in fields:
        value = body.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()[:max_length]
    if required:
        raise _bad("A little more is needed",
                   f"{label} is needed to continue. Please add it "
                   "and try again.")
    return ""


def normalize_language(value, default: str = "en-IN") -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if not isinstance(value, str):
        raise _bad("That language is not supported yet",
                   "Please choose one of: "
                   + ", ".join(LANGUAGES.values()) + ".")
    key = value.strip().lower()
    if key in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[key]
    if value.strip() in LANGUAGES:
        return value.strip()
    raise _bad("That language is not supported yet",
               "Please choose one of: "
               + ", ".join(LANGUAGES.values()) + ".")


def _family_or_404(family_id: str) -> dict:
    family = _store["families"].get(family_id or "")
    if family is None:
        raise _bad("Family not found",
                   "We could not find that family. Please check the "
                   "invitation or start again.", status=404,
                   retry=False)
    return family


def _member_or_404(member_id: str) -> dict:
    member = _store["members"].get(member_id or "")
    if member is None:
        raise _bad("Profile not found",
                   "We could not find that family profile. Please "
                   "choose a profile and try again.", status=404,
                   retry=False)
    return member


def profile(member: dict) -> dict:
    return {
        "member_id": member["id"], "id": member["id"],
        "family_id": member["family_id"], "name": member["name"],
        "relationship": member["relationship"],
        "language": member["language"],
        "language_name": LANGUAGES.get(member["language"],
                                       member["language"]),
        "avatar_initial": member["avatar_initial"],
        "is_creator": bool(member.get("is_creator")),
        "created_at": member.get("created_at"),
        "fictional_demo": bool(member.get("fictional_demo")),
        "demo": True,
    }


def _family_payload(family: dict) -> dict:
    return {"family_id": family["id"], "id": family["id"],
            "name": family["name"], "family_name": family["name"],
            "created_by": family.get("created_by"),
            "created_at": family.get("created_at"), "demo": True}


def _new_member(family_id: str, name: str, relationship: str,
                language: str, is_creator: bool = False) -> dict:
    member = {
        "id": f"member-{uuid4().hex[:12]}", "family_id": family_id,
        "name": name, "relationship": relationship,
        "language": language,
        "avatar_initial": (name.strip()[:1] or "?").upper(),
        "is_creator": is_creator, "interests": [],
        "created_at": _iso(_now()), "fictional_demo": False,
    }
    _store["members"][member["id"]] = member
    _store["preferences"][member["id"]] = _default_preferences(member)
    return member


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_session(member: dict, device_label: str = "",
                 platform: str = "") -> tuple[str, dict]:
    token = "demo_" + secrets.token_urlsafe(32)
    device = {
        "id": f"device-{uuid4().hex[:12]}",
        "member_id": member["id"], "family_id": member["family_id"],
        "label": device_label or "This device (demo)",
        "platform": platform or "browser (demo)",
        "status": "active", "created_at": _iso(_now()),
        "last_seen_at": _iso(_now()), "fictional_demo": False,
    }
    _store["devices"][device["id"]] = device
    session = {
        "member_id": member["id"], "family_id": member["family_id"],
        "device_id": device["id"], "created_at": _iso(_now()),
        "last_seen_at": _iso(_now()), "locked": False,
        "expires_at": _iso(_now() + timedelta(days=_SESSION_DAYS)),
        "demo": True,
    }
    _store["sessions"][_token_hash(token)] = session
    return token, session


def _session_or_error(token: str) -> tuple[str, dict]:
    if not token or not isinstance(token, str):
        raise _bad("Please sign in again",
                   "This device is not signed in. Please choose your "
                   "profile to continue.", status=401, retry=False)
    key = _token_hash(token.strip())
    session = _store["sessions"].get(key)
    if session is None:
        raise _bad("Please sign in again",
                   "This session is no longer active. Please choose "
                   "your profile to continue.", status=401, retry=False)
    expires = _parse_dt(session.get("expires_at"))
    if expires is not None and expires <= _now():
        del _store["sessions"][key]
        _save()
        raise _bad("Session ended",
                   "This demo session has ended. Please choose your "
                   "profile to continue.", status=410, retry=False)
    return key, session


def _session_payload(token: str, member: dict, family: dict,
                     session: dict) -> dict:
    return {
        "demo": True, "demo_note": DEMO_NOTE,
        "family_id": family["id"], "member_id": member["id"],
        "session_token": token, "token_type": "demo",
        "session": {
            "member_id": member["id"], "family_id": family["id"],
            "device_id": session["device_id"],
            "locked": bool(session.get("locked")),
            "expires_at": session.get("expires_at"), "demo": True,
        },
        "family": _family_payload(family),
        "profile": profile(member),
        "member": profile(member),
    }


# --- Overview ---------------------------------------------------------------

def overview() -> dict:
    with _lock:
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "product": "Anvaya Living Family World",
            "family_count": len(_store["families"]),
            "member_count": len(_store["members"]),
            "seeded_item_count": len(_store["items"]),
            "search_types": list(SEARCH_TYPES),
            "languages": LANGUAGES,
            "private_items_visible_to_others": False,
            "demo_verification": DEMO_VERIFICATION_LABEL,
        }


# --- Families, invitations, join -------------------------------------------

def create_family(body: dict) -> dict:
    with _lock:
        family_name = _text(body, "family_name", "name", required=True,
                            label="A family name", max_length=100)
        creator_name = _text(body, "creator_name", "name_of_creator",
                             "creator", required=True,
                             label="Your name", max_length=80)
        relationship = _text(body, "relationship", "relation",
                             required=True, label="Your relationship",
                             max_length=80)
        language = normalize_language(
            body.get("language") or body.get("language_code"),
            default="te-IN")
        family = {
            "id": f"family-{uuid4().hex[:12]}", "name": family_name,
            "created_by": None, "created_at": _iso(_now()),
            "fictional_demo": False,
        }
        _store["families"][family["id"]] = family
        member = _new_member(family["id"], creator_name, relationship,
                             language, is_creator=True)
        family["created_by"] = member["id"]
        token, session = _new_session(
            member, _text(body, "device_label"),
            _text(body, "platform"))
        _save()
        return _session_payload(token, member, family, session)


_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no look-alike chars


def _new_code() -> str:
    while True:
        raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
        code = f"ANV-{raw[:4]}-{raw[4:]}"
        if code not in _store["invitations"]:
            return code


def _normalize_code(code: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(code or "")).upper()
    if cleaned.startswith("ANV") and len(cleaned) == 11:
        return f"ANV-{cleaned[3:7]}-{cleaned[7:]}"
    return str(code or "").strip().upper()


def _invitation_payload(inv: dict) -> dict:
    family = _store["families"].get(inv["family_id"], {})
    invite_text = (
        f"Join our family '{family.get('name', 'Anvaya')}' on Anvaya. "
        f"Open Anvaya and enter invitation code {inv['code']} "
        f"(demo invitation, expires {inv['expires_at']}).")
    return {
        "demo": True, "demo_note": DEMO_NOTE,
        "code": inv["code"], "invitation_code": inv["code"],
        "family_id": inv["family_id"],
        "family_name": family.get("name"),
        "created_by": inv["created_by"],
        "created_at": inv["created_at"],
        "expires_at": inv["expires_at"],
        "status": inv["status"], "revocable": True,
        "revoked_at": inv.get("revoked_at"),
        "uses": inv.get("uses", 0),
        "whatsapp_link": "https://wa.me/?text=" + quote(invite_text),
        "qr_payload": (f"anvaya://join?code={inv['code']}"
                       f"&family={inv['family_id']}"),
        "share_text": invite_text,
    }


def create_invitation(body: dict) -> dict:
    with _lock:
        family = _family_or_404(
            _text(body, "family_id", required=True, label="The family"))
        created_by = _text(body, "created_by", "member_id",
                           "creator_id", required=True,
                           label="Who is inviting")
        creator = _member_or_404(created_by)
        if creator["family_id"] != family["id"]:
            raise _bad("That profile is in another family",
                       "Only a member of this family can invite "
                       "people to it.", status=403, retry=False)
        raw_hours = body.get("expires_hours",
                             body.get("expiry_hours", 72))
        try:
            hours = float(raw_hours)
        except (TypeError, ValueError):
            raise _bad("Check the expiry time",
                       "Please choose how many hours the invitation "
                       "stays open, for example 72.") from None
        if hours < 0 or hours > 24 * 30:
            raise _bad("Check the expiry time",
                       "An invitation can stay open from 0 hours "
                       "(expires at once) up to 30 days.")
        inv = {
            "code": _new_code(), "family_id": family["id"],
            "created_by": created_by, "created_at": _iso(_now()),
            "expires_at": _iso(_now() + timedelta(hours=hours)),
            "status": "active", "revoked_at": None, "uses": 0,
        }
        _store["invitations"][inv["code"]] = inv
        _save()
        return _invitation_payload(inv)


def revoke_invitation(code: str, body: dict | None = None) -> dict:
    with _lock:
        inv = _store["invitations"].get(_normalize_code(code))
        if inv is None:
            raise _bad("Invitation not found",
                       "We could not find that invitation code. It "
                       "may already have been removed.", status=404,
                       retry=False)
        if inv["status"] != "revoked":
            inv["status"] = "revoked"
            inv["revoked_at"] = _iso(_now())
            _save()
        return {**_invitation_payload(inv),
                "message": "This invitation code no longer works. "
                           "You can create a new one any time."}


def join_family(body: dict) -> dict:
    with _lock:
        code = _normalize_code(_text(body, "code", "invitation_code",
                                     required=True,
                                     label="The invitation code"))
        inv = _store["invitations"].get(code)
        if inv is None:
            raise _bad("That code did not work",
                       "Please check the invitation code and try "
                       "again, or ask your family for a new one.",
                       status=404)
        if inv["status"] == "revoked":
            raise _bad("This invitation was cancelled",
                       "Your family cancelled this invitation code. "
                       "Please ask them for a new one.", status=410,
                       retry=False)
        expires = _parse_dt(inv.get("expires_at"))
        if expires is not None and expires <= _now():
            inv["status"] = "expired"
            _save()
            raise _bad("This invitation has expired",
                       "Invitation codes stay open for a short time "
                       "to keep the family safe. Please ask your "
                       "family for a new one.", status=410,
                       retry=False)
        family = _family_or_404(inv["family_id"])
        name = _text(body, "name", "member_name", required=True,
                     label="Your name", max_length=80)
        relationship = _text(body, "relationship", "relation",
                             required=True, label="Your relationship",
                             max_length=80)
        language = normalize_language(
            body.get("language") or body.get("language_code"),
            default="te-IN")
        member = _new_member(family["id"], name, relationship, language)
        inv["uses"] = inv.get("uses", 0) + 1
        token, session = _new_session(
            member, _text(body, "device_label"),
            _text(body, "platform"))
        _save()
        return {**_session_payload(token, member, family, session),
                "joined_via": "invitation",
                "message": f"Welcome to {family['name']}, {name}."}


# --- Session restore / lock / sign out / switch -----------------------------

def restore_session(token: str) -> dict:
    with _lock:
        _key, session = _session_or_error(token)
        member = _member_or_404(session["member_id"])
        family = _family_or_404(session["family_id"])
        session["last_seen_at"] = _iso(_now())
        device = _store["devices"].get(session["device_id"])
        if device is not None:
            device["last_seen_at"] = _iso(_now())
        _save()
        if session.get("locked"):
            # Locked on a shared device: identity hint only, no
            # preferences or private content until the profile is
            # chosen again (demo verification).
            return {
                "demo": True, "demo_note": DEMO_NOTE,
                "locked": True, "status": "locked",
                "family_id": family["id"], "member_id": member["id"],
                "family": _family_payload(family),
                "profile": {
                    "member_id": member["id"], "name": member["name"],
                    "relationship": member["relationship"],
                    "avatar_initial": member["avatar_initial"],
                },
                "message": "This profile is locked on this device. "
                           "Choose your profile to continue.",
                "demo_verification": DEMO_VERIFICATION_LABEL,
            }
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "locked": False, "status": "active",
            "family_id": family["id"], "member_id": member["id"],
            "family": _family_payload(family),
            "profile": profile(member), "member": profile(member),
            "preferences": copy.deepcopy(
                _store["preferences"].get(member["id"])
                or _default_preferences(member)),
            "session": {
                "device_id": session["device_id"],
                "created_at": session.get("created_at"),
                "expires_at": session.get("expires_at"),
                "locked": False, "demo": True,
            },
        }


def lock_session(token: str) -> dict:
    with _lock:
        _key, session = _session_or_error(token)
        session["locked"] = True
        _save()
        member = _store["members"].get(session["member_id"], {})
        return {
            "demo": True, "locked": True, "status": "locked",
            "member_id": session["member_id"],
            "family_id": session["family_id"],
            "profile": {
                "member_id": session["member_id"],
                "name": member.get("name"),
                "relationship": member.get("relationship"),
                "avatar_initial": member.get("avatar_initial"),
            },
            "message": "Locked. Your private things stay private "
                       "until you choose your profile again.",
        }


def signout_session(token: str) -> dict:
    with _lock:
        key, session = _session_or_error(token)
        member_id, family_id = session["member_id"], session["family_id"]
        del _store["sessions"][key]
        device = _store["devices"].get(session["device_id"])
        if device is not None and device["status"] == "active":
            device["status"] = "signed_out"
            device["last_seen_at"] = _iso(_now())
        _save()
        return {
            "demo": True, "signed_out": True, "status": "signed_out",
            "member_id": member_id, "family_id": family_id,
            "message": "Signed out on this device. Choose a profile "
                       "whenever you come back.",
        }


def family_profiles(family_id: str) -> dict:
    """Shared-device profile picker: name / relationship / avatar
    initial only — never private content, preferences or contact
    details."""
    with _lock:
        family = _family_or_404(family_id)
        profiles = [
            {"member_id": m["id"], "name": m["name"],
             "relationship": m["relationship"],
             "avatar_initial": m["avatar_initial"]}
            for m in _store["members"].values()
            if m["family_id"] == family["id"]
        ]
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "family_id": family["id"], "family_name": family["name"],
            "profiles": profiles,
            "note": "Names only, for choosing a profile on a shared "
                    "device. Private things are never shown here.",
            "demo_verification": DEMO_VERIFICATION_LABEL,
        }


def switch_profile(body: dict, previous_token: str = "") -> dict:
    with _lock:
        family = _family_or_404(
            _text(body, "family_id", required=True, label="The family"))
        member = _member_or_404(
            _text(body, "member_id", "profile_id", required=True,
                  label="The profile"))
        if member["family_id"] != family["id"]:
            raise _bad("That profile is in another family",
                       "Please choose a profile from this family.",
                       status=403, retry=False)
        # Lock the previous session: the one handed over, plus any
        # other unlocked session of this family on the shared
        # device, so the previous person's private things close.
        locked_count = 0
        previous = (previous_token
                    or _text(body, "previous_session_token",
                             "session_token", "current_session_token"))
        for key, session in _store["sessions"].items():
            same_family_other = (
                session["family_id"] == family["id"]
                and session["member_id"] != member["id"])
            handed_over = bool(previous) and key == _token_hash(previous)
            if (same_family_other or handed_over) \
                    and not session.get("locked"):
                session["locked"] = True
                locked_count += 1
        token, session = _new_session(
            member, _text(body, "device_label"),
            _text(body, "platform"))
        _save()
        return {
            **_session_payload(token, member, family, session),
            "switched": True,
            "locked_previous_session": locked_count > 0,
            "locked_previous_sessions": locked_count,
            "demo_verification": True,
            "verification_method": "demo_profile_tap",
            "verification_label": DEMO_VERIFICATION_LABEL,
            "message": f"Welcome back, {member['name']}.",
        }


# --- Preferences --------------------------------------------------------------

_FONT_SIZES = ("small", "medium", "large", "extra_large")
_THEMES = ("light", "dark", "warm", "system")
_VOICE_TEXT = ("voice", "text", "both")


def get_preferences(member_id: str) -> dict:
    with _lock:
        member = _member_or_404(member_id)
        prefs = _store["preferences"].get(member_id) \
            or _default_preferences(member)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "member_id": member_id,
                "preferences": copy.deepcopy(prefs)}


def _bool_map(current: dict, value, field: str) -> dict:
    if isinstance(value, bool):
        return {key: value for key in current}
    if isinstance(value, list):  # e.g. ["large_text", "captions"]
        unknown = [v for v in value if v not in current]
        if unknown:
            raise _bad("Check those choices",
                       f"Some {field} choices are not available. "
                       "Please pick from the options shown.")
        return {key: key in value for key in current}
    if isinstance(value, dict):
        unknown = [k for k in value if k not in current]
        if unknown:
            raise _bad("Check those choices",
                       f"Some {field} choices are not available. "
                       "Please pick from the options shown.")
        merged = dict(current)
        for key, val in value.items():
            if not isinstance(val, bool):
                raise _bad("Check those choices",
                           f"Each {field} choice is on or off. "
                           "Please try again.")
            merged[key] = val
        return merged
    raise _bad("Check those choices",
               f"Please choose your {field} options and try again.")


def update_preferences(member_id: str, body: dict) -> dict:
    with _lock:
        member = _member_or_404(member_id)
        if not isinstance(body, dict) or not body:
            raise _bad("Nothing to change",
                       "Please choose at least one preference to "
                       "update.")
        # Accept {"preferences": {...}} as well as a flat body.
        if isinstance(body.get("preferences"), dict):
            body = body["preferences"]
        prefs = copy.deepcopy(_store["preferences"].get(member_id)
                              or _default_preferences(member))
        allowed = {"language", "language_code", "voice_text",
                   "accessibility", "font_size", "theme",
                   "notifications", "interests"}
        unknown = [k for k in body if k not in allowed]
        if unknown:
            raise _bad("Check those choices",
                       "Some of those preferences are not available. "
                       "Please pick from the options shown.")
        if "language" in body or "language_code" in body:
            prefs["language"] = normalize_language(
                body.get("language") or body.get("language_code"),
                default=prefs["language"])
            prefs["language_name"] = LANGUAGES[prefs["language"]]
            member["language"] = prefs["language"]
        if "voice_text" in body:
            value = str(body["voice_text"]).strip().lower()
            value = {"voice_only": "voice", "text_only": "text",
                     "voice_and_text": "both"}.get(value, value)
            if value not in _VOICE_TEXT:
                raise _bad("Check that choice",
                           "Please choose voice, text, or both.")
            prefs["voice_text"] = value
        if "accessibility" in body:
            prefs["accessibility"] = _bool_map(
                prefs["accessibility"], body["accessibility"],
                "accessibility")
        if "font_size" in body:
            value = body["font_size"]
            if isinstance(value, (int, float)) \
                    and not isinstance(value, bool):
                if not 12 <= value <= 32:
                    raise _bad("Check the text size",
                               "Text size can be between 12 and 32.")
                prefs["font_size"] = int(value)
            elif isinstance(value, str) \
                    and value.strip().lower() in _FONT_SIZES:
                prefs["font_size"] = value.strip().lower()
            else:
                raise _bad("Check the text size",
                           "Please choose small, medium, large or "
                           "extra large text.")
        if "theme" in body:
            value = str(body["theme"]).strip().lower()
            if value not in _THEMES:
                raise _bad("Check that choice",
                           "Please choose a light, dark, warm or "
                           "system theme.")
            prefs["theme"] = value
        if "notifications" in body:
            prefs["notifications"] = _bool_map(
                prefs["notifications"], body["notifications"],
                "notification")
        if "interests" in body:
            value = body["interests"]
            if not isinstance(value, list) or len(value) > 20 or \
                    not all(isinstance(v, str) and v.strip()
                            for v in value):
                raise _bad("Check your interests",
                           "Please list up to 20 interests, each a "
                           "few words.")
            prefs["interests"] = [v.strip()[:60] for v in value]
            member["interests"] = list(prefs["interests"])
        prefs["member_id"] = member_id
        prefs["demo"] = True
        _store["preferences"][member_id] = prefs
        _save()
        return {"demo": True, "demo_note": DEMO_NOTE,
                "member_id": member_id,
                "preferences": copy.deepcopy(prefs),
                "message": "Your preferences are saved."}


# --- Devices & privacy --------------------------------------------------------

def list_devices(member_id: str, current_token: str = "") -> dict:
    with _lock:
        _member_or_404(member_id)
        current_device_id = None
        if current_token:
            session = _store["sessions"].get(_token_hash(current_token))
            if session is not None:
                current_device_id = session["device_id"]
        devices = []
        for device in _store["devices"].values():
            if device["member_id"] != member_id:
                continue
            devices.append({
                "device_id": device["id"], "id": device["id"],
                "member_id": device["member_id"],
                "family_id": device["family_id"],
                "label": device["label"],
                "platform": device["platform"],
                "status": device["status"],
                "current": device["id"] == current_device_id,
                "created_at": device["created_at"],
                "last_seen_at": device["last_seen_at"],
                "demo": True,
            })
        devices.sort(key=lambda d: d["created_at"] or "")
        return {"demo": True, "demo_note": DEMO_NOTE,
                "member_id": member_id, "devices": devices,
                "note": "Demo device list. Revoking a device signs "
                        "this profile out there at once."}


def revoke_device(device_id: str, body: dict | None = None) -> dict:
    with _lock:
        device = _store["devices"].get(device_id or "")
        if device is None:
            raise _bad("Device not found",
                       "We could not find that device. It may "
                       "already have been removed.", status=404,
                       retry=False)
        member_id = _text(body or {}, "member_id")
        if member_id and member_id != device["member_id"]:
            raise _bad("That device belongs to someone else",
                       "Only the owner of a device can remove it.",
                       status=403, retry=False)
        device["status"] = "revoked"
        device["last_seen_at"] = _iso(_now())
        removed = [key for key, s in _store["sessions"].items()
                   if s["device_id"] == device_id]
        for key in removed:
            del _store["sessions"][key]
        _save()
        return {
            "demo": True, "device_id": device_id, "status": "revoked",
            "member_id": device["member_id"],
            "sessions_ended": len(removed),
            "message": "That device is signed out and can no longer "
                       "open this profile.",
        }


def privacy_summary(member_id: str) -> dict:
    with _lock:
        member = _member_or_404(member_id)
        own_items = [i for i in _store["items"]
                     if i["owner_id"] == member_id]
        family_invitations = [
            i for i in _store["invitations"].values()
            if i["family_id"] == member["family_id"]
            and i["status"] == "active"
            and (_parse_dt(i["expires_at"]) or _now()) > _now()]
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "member_id": member_id, "family_id": member["family_id"],
            "profile": profile(member),
            "what_is_stored": (
                "Demo only: your family, profile, preferences, "
                "invitations, devices and hashed demo session "
                "tokens, in memory and a local demo JSON file. No "
                "password, no real family content, nothing sent "
                "anywhere."),
            "private_items": {
                "count": sum(1 for i in own_items
                             if i["visibility"] == "private"),
                "visible_to": "only you — never other members, "
                              "never search results for anyone else",
            },
            "shared_items": {
                "count": sum(1 for i in own_items
                             if i["visibility"] != "private"),
                "visible_to": "only the people each item was shared "
                              "with; you can unshare any time",
            },
            "active_sessions": sum(
                1 for s in _store["sessions"].values()
                if s["member_id"] == member_id
                and not s.get("locked")),
            "locked_sessions": sum(
                1 for s in _store["sessions"].values()
                if s["member_id"] == member_id and s.get("locked")),
            "devices": {
                "active": sum(1 for d in _store["devices"].values()
                              if d["member_id"] == member_id
                              and d["status"] == "active"),
                "total": sum(1 for d in _store["devices"].values()
                             if d["member_id"] == member_id),
            },
            "active_family_invitations": len(family_invitations),
            "controls": [
                "Lock this profile on a shared device",
                "Sign out on this device",
                "Revoke any device",
                "Cancel any invitation code",
                "Change language, voice/text, accessibility, text "
                "size, theme, notifications and interests",
            ],
            "demo_verification": DEMO_VERIFICATION_LABEL,
        }


# --- Universal search ----------------------------------------------------------

def _normalize_type(value: str | None) -> str | None:
    if value is None or not str(value).strip():
        return None
    key = str(value).strip().lower()
    if key in SEARCH_TYPES:
        return key
    if key in _TYPE_ALIASES:
        return _TYPE_ALIASES[key]
    raise _bad("That kind of thing is not searchable yet",
               "Please search in: " + ", ".join(SEARCH_TYPES) + ".")


def _date_bound(value: str | None, *, end: bool) -> datetime | None:
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    try:
        day = date.fromisoformat(text)
        return datetime.combine(day, time.max if end else time.min,
                                tzinfo=timezone.utc)
    except ValueError:
        parsed = _parse_dt(text)
        if parsed is None:
            raise _bad("Check those dates",
                       "Please use dates like 2025-01-31.") from None
        return parsed


def _matches(query: str, haystack: str) -> bool:
    if not query:
        return True
    text = haystack.casefold()
    phrase = query.casefold().strip()
    if phrase in text:
        return True
    tokens = [t for t in re.split(r"\s+", phrase) if t]
    return bool(tokens) and all(t in text for t in tokens)


def _can_view_world_item(item: dict, viewer: dict | None) -> bool:
    viewer_id = viewer["id"] if viewer else None
    if viewer_id is not None and viewer_id == item["owner_id"]:
        return True
    if item["visibility"] == "private":
        return False
    if item["visibility"] == "members":
        return viewer_id in item["approved_recipient_ids"]
    if item["visibility"] == "family":
        # Seeded demo content is open to any demo viewer; a real
        # family's items would stay inside that family.
        if item["family_id"] == DEMO_FAMILY_ID:
            return True
        return viewer is not None \
            and viewer["family_id"] == item["family_id"]
    return False


def _result(item_id, type_, title, body, owner_id, family_id,
            visibility, language, created_at, source, extra=None):
    owner = _store["members"].get(owner_id, {})
    result = {
        "id": item_id, "type": type_, "title": title,
        "snippet": (body or "")[:180],
        "owner_id": owner_id, "owner_name": owner.get("name"),
        "family_id": family_id, "visibility": visibility,
        "language": language,
        "language_name": LANGUAGES.get(language, language),
        "created_at": created_at,
        "date": (created_at or "")[:10] or None,
        "source": source, "demo": True,
    }
    if extra:
        result.update(extra)
    return result


def search(q: str = "", member_id: str | None = None,
           type_: str | None = None, date_from: str | None = None,
           date_to: str | None = None) -> dict:
    """Permission-aware keyword search (Telugu + English).

    Private items appear only for their owner; member-shared items
    only for approved recipients; family items for the family (and,
    for the seeded fictional demo family, any demo viewer). Members
    are searchable only inside the viewer's family plus the seeded
    demo family — other families' people never appear.
    """
    with _lock:
        viewer = _member_or_404(member_id) if member_id else None
        wanted_type = _normalize_type(type_)
        start = _date_bound(date_from, end=False)
        end = _date_bound(date_to, end=True)
        if start is not None and end is not None and start > end:
            raise _bad("Check those dates",
                       "The start date is after the end date. "
                       "Please swap them and try again.")
        query = (q or "").strip()
        results: list[dict] = []

        def in_range(created_at: str | None) -> bool:
            when = _parse_dt(created_at)
            if when is None:
                return start is None and end is None
            return (start is None or when >= start) \
                and (end is None or when <= end)

        # Members (same family + seeded demo family only).
        if wanted_type in (None, "members"):
            for member in _store["members"].values():
                visible = member["family_id"] == DEMO_FAMILY_ID or (
                    viewer is not None
                    and member["family_id"] == viewer["family_id"])
                if not visible or not in_range(member.get("created_at")):
                    continue
                haystack = " ".join([
                    member["name"], member["relationship"],
                    LANGUAGES.get(member["language"], ""),
                    " ".join(member.get("interests") or []),
                    "member family కుటుంబం"])
                if _matches(query, haystack):
                    results.append(_result(
                        member["id"], "members", member["name"],
                        f"{member['relationship']} · "
                        f"{LANGUAGES.get(member['language'], '')}",
                        member["id"], member["family_id"], "family",
                        member["language"], member.get("created_at"),
                        "world_members",
                        {"relationship": member["relationship"],
                         "avatar_initial": member["avatar_initial"]}))

        # Seeded world content.
        if wanted_type != "members":
            for item in _store["items"]:
                if wanted_type and item["type"] != wanted_type:
                    continue
                if not _can_view_world_item(item, viewer):
                    continue
                if not in_range(item["created_at"]):
                    continue
                owner = _store["members"].get(item["owner_id"], {})
                haystack = " ".join([
                    item["title"], item["body"], item["type"],
                    " ".join(item["keywords"]),
                    owner.get("name", ""), owner.get("relationship", ""),
                    LANGUAGES.get(item["language"], "")])
                if _matches(query, haystack):
                    results.append(_result(
                        item["id"], item["type"], item["title"],
                        item["body"], item["owner_id"],
                        item["family_id"], item["visibility"],
                        item["language"], item["created_at"],
                        item["source"],
                        {"keywords": list(item["keywords"])}))

        # Family-architecture items (app.services.family), under that
        # module's own visibility rules.
        if wanted_type != "members":
            from app.services import family as family_service
            family_member_ids = {
                m["id"] for m in family_service.list_members()}
            for item in family_service.list_items(
                    viewer["id"], None) if viewer is not None \
                    and viewer["id"] in family_member_ids else []:
                mapped = _TYPE_ALIASES.get(item["kind"], "memories")
                if wanted_type and mapped != wanted_type:
                    continue
                if not in_range(item.get("created_at")):
                    continue
                owner = _store["members"].get(item["owner_id"], {})
                haystack = " ".join([
                    item["title"], item.get("body", ""), item["kind"],
                    owner.get("name", "")])
                if _matches(query, haystack):
                    results.append(_result(
                        f"family:{item['id']}", mapped, item["title"],
                        item.get("body", ""), item["owner_id"],
                        DEMO_FAMILY_ID, item["visibility_scope"],
                        owner.get("language", "te-IN"),
                        item.get("created_at"), "family_demo"))
            if viewer is None or viewer["id"] not in family_member_ids:
                # Demo viewers outside the seeded family still see
                # its family-wide items — never private/member ones.
                for item in family_service.list_items("sai", "shared"):
                    if item["visibility_scope"] != "family" \
                            or item.get("revoked"):
                        continue
                    mapped = _TYPE_ALIASES.get(item["kind"], "memories")
                    if wanted_type and mapped != wanted_type:
                        continue
                    if not in_range(item.get("created_at")):
                        continue
                    owner = _store["members"].get(item["owner_id"], {})
                    haystack = " ".join([
                        item["title"], item.get("body", ""),
                        item["kind"], owner.get("name", "")])
                    if _matches(query, haystack):
                        results.append(_result(
                            f"family:{item['id']}", mapped,
                            item["title"], item.get("body", ""),
                            item["owner_id"], DEMO_FAMILY_ID,
                            item["visibility_scope"],
                            owner.get("language", "te-IN"),
                            item.get("created_at"), "family_demo"))

        # Date order only — no ranking or scores, ever.
        results.sort(key=lambda r: (r["created_at"] or "", r["title"]),
                     reverse=True)
        counts: dict[str, int] = {}
        for result in results:
            counts[result["type"]] = counts.get(result["type"], 0) + 1
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "query": query, "member_id": member_id,
            "type": wanted_type,
            "date_from": date_from, "date_to": date_to,
            "total": len(results), "counts_by_type": counts,
            "results": results,
            "note": "Private things appear only for their owner. "
                    "Results are in date order; nobody and nothing "
                    "is ranked.",
        }
