"""Anvaya emotional upgrade — demo-labelled in-memory store.

A living connection to home, not a chatbot or a dashboard. This module
holds the emotional experiences behind the frontend:

- A Voice from Home (original voice/text kept exactly as given, with
  transcript and translation fields beside it — never replacing it,
  replies, collections and owner-controlled permission),
- Remember Us? (chronological memories, gentle contextual questions,
  and new versions that stay pending until the owner approves them),
- Things I Never Said (private drafts, owner-only, sent only after an
  explicit confirmation — never automatically),
- One Question Between Generations (a question, an answer in the
  answerer's own words, and approval before it joins the time
  machine),
- Our Little Traditions, Same Moment Together activities
  (invitations and participation — never faked as live), voluntary
  family missions, and family conversations (1-to-1 and group,
  text / voice / image metadata, translation history, search).

Honesty rules, enforced here rather than only in the UI:

- Everything is a clearly labelled DEMO: state lives only in server
  memory, seeded people/content are fictional examples, nothing is
  persisted, and no real family data, key or secret is held. Bodies
  that try to carry a key/password/token are refused, and nothing in
  this module logs request text.
- No invented Sarvam behaviour. Transcripts and translations are
  either supplied by the caller (labelled as supplied) or produced by
  the caller in ``app.main`` through the existing Sarvam adapters in
  ``app.services.sarvam`` and handed in as a finished result. Without
  that, translation is labelled demo/unavailable and the original
  words stand unchanged — a translation is never fabricated.
- Private means owner-only. A private (or otherwise not-visible)
  item answers with exactly the same polished 404 as an item that
  does not exist, so existence is never revealed.
- Sharing always carries owner / approved recipients / scope /
  purpose, and the owner can revoke it (for everyone, or for one
  recipient) at any time with immediate effect.
- No guilt and no ranking: there is no score, streak, rank, priority
  or pressure language anywhere in this module. Joining, answering
  and replying are always a free choice, and skipping is fine.
- Conversations are demo-saved only: no delivery or read receipts
  are claimed, and same-moment activities are never shown as live.

Family members and circles are reused from ``app.services.family``
(same fictional demo directory) wherever possible.
"""

from __future__ import annotations

import copy
import threading
from datetime import datetime, timezone
from uuid import uuid4

from app.services import family

DEMO_NOTE = (
    "In-memory demo store: fictional example family, nothing is "
    "persisted and no real family data or secrets are held."
)
PRINCIPLE = family.PRINCIPLE
LANGUAGES = family.LANGUAGE_NAMES
VISIBILITY_SCOPES = family.VISIBILITY_SCOPES

# Fields that must never be sent to (or stored by) this service.
_SECRET_FIELDS = {
    "api_key", "sarvam_api_key", "apikey", "key", "password",
    "secret", "token", "session_token", "access_token",
    "authorization",
}

MESSAGE_KINDS = ("text", "voice", "image")
ACTIVITY_RESPONSES = ("joined", "declined", "later")


class EmotionError(Exception):
    """A polished, user-safe error: {error: {title, message, retry}}."""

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


def _bad(message: str, status: int = 422,
         title: str = "Please check that and try again") -> EmotionError:
    return EmotionError(status, title, message)


def _not_found() -> EmotionError:
    """The one identical answer for missing and not-visible items."""
    return EmotionError(404, "Not found", "That could not be found.",
                        retry=False)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


# --- Body validation helpers (parsed by hand, polished errors) ---------

def clean_body(body) -> dict:
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise _bad("Something in that request was not quite right. "
                   "Please check it and try again.")
    if set(body) & _SECRET_FIELDS:
        # Never store, echo or log key material.
        raise _bad("Please do not send keys or passwords here. "
                   "Connect a key only through the access settings.")
    return body


def _text(body: dict, *fields: str, required: bool = False,
          max_length: int = 5000, label: str = "words") -> str:
    for field in fields:
        value = body.get(field)
        if isinstance(value, str) and value.strip():
            if len(value) > max_length:
                raise _bad(f"Those {label} are a little long. "
                           "Please shorten them and try again.")
            return value.strip()
    if required:
        raise _bad(f"Please add the {label} first.")
    return ""


def _actor(body: dict, *fields: str) -> str:
    """The acting member id, from whichever alias the caller used."""
    value = _text(body, *(fields or ("actor_id", "owner_id",
                                     "member_id", "viewer_id",
                                     "sender_id", "author_id")),
                  max_length=120, label="member")
    if not value:
        raise _bad("Please say which family member this is for.")
    _member_or_404(value)
    return value


def _id_list(body: dict, *fields: str) -> list[str]:
    for field in fields:
        value = body.get(field)
        if value is None:
            continue
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list) or len(value) > 100 or \
                not all(isinstance(v, str) and v.strip() for v in value):
            raise _bad("Please choose family members from the list "
                       "shown and try again.")
        cleaned: list[str] = []
        for member_id in value:
            member_id = member_id.strip()
            _member_or_404(member_id)
            if member_id not in cleaned:
                cleaned.append(member_id)
        return cleaned
    return []


def _language(body: dict, *fields: str, default: str = "en-IN") -> str:
    value = _text(body, *(fields or ("language_code", "language")),
                  max_length=10, label="language")
    if not value:
        return default
    if value not in LANGUAGES:
        raise _bad("That language is not supported yet. Choose one "
                   "of: " + ", ".join(LANGUAGES) + ".")
    return value


def _member_or_404(member_id: str) -> dict:
    try:
        return family.get_member(member_id)
    except family.FamilyError:
        raise EmotionError(404, "Not found",
                           "That family member was not found.",
                           retry=False) from None


def _media_metadata(body: dict) -> dict | None:
    """Voice/image metadata only — no file bytes are ever stored."""
    media = body.get("media") or body.get("audio") or body.get("image")
    if media is None:
        # Flat aliases are accepted too.
        media = {k: body[k] for k in
                 ("filename", "mime_type", "size_bytes",
                  "duration_seconds", "alt_text", "caption")
                 if k in body} or None
    if media is None:
        return None
    if not isinstance(media, dict):
        raise _bad("Please describe that file and try again.")
    if set(media) & _SECRET_FIELDS:
        raise _bad("Please do not send keys or passwords here.")
    cleaned = {}
    for field in ("filename", "mime_type", "alt_text", "caption"):
        value = media.get(field)
        if isinstance(value, str) and value.strip():
            cleaned[field] = value.strip()[:300]
    for field in ("size_bytes", "duration_seconds"):
        value = media.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool) \
                and 0 <= value <= 10 ** 9:
            cleaned[field] = value
    cleaned["stored"] = False
    cleaned["note"] = ("Demo metadata only — the file itself is not "
                       "stored or sent anywhere.")
    return cleaned


# --- Sharing / visibility ------------------------------------------------

def _sharing(owner_id: str, scope: str = "private",
             recipient_ids: list[str] | None = None,
             circle_id: str | None = None,
             purpose: str | None = None) -> dict:
    return {
        "owner_id": owner_id,
        "scope": scope,
        "approved_recipient_ids": list(recipient_ids or []),
        "excluded_recipient_ids": [],
        "circle_id": circle_id,
        "purpose": purpose,
        "revoked": False,
        "revoked_at": None,
    }


def _validate_sharing(owner_id: str, body: dict,
                      default_scope: str = "private") -> dict:
    """Owner / recipients / scope / purpose, or a polished refusal.

    Private carries no recipients and no circle; every shared scope
    needs an explicit purpose and explicit approved recipients (or a
    circle the owner belongs to). Sharing is always a choice.
    """
    scope = _text(body, "scope", "visibility_scope", "visibility",
                  max_length=40, label="sharing choice") or default_scope
    if scope not in VISIBILITY_SCOPES:
        raise _bad("Sharing must be one of: "
                   + ", ".join(VISIBILITY_SCOPES) + ".")
    recipients = [r for r in _id_list(
        body, "recipient_ids", "approved_recipient_ids", "recipients")
        if r != owner_id]
    circle_id = _text(body, "circle_id", max_length=120,
                      label="circle") or None
    purpose = _text(body, "purpose", max_length=300,
                    label="purpose of sharing") or None
    if scope == "private":
        if recipients or circle_id:
            raise _bad("A private item has no recipients and no "
                       "circle — it is for its owner only. Use the "
                       "share action if the owner chooses to share it.")
        return _sharing(owner_id)
    if not purpose:
        raise _bad("Please say the purpose of sharing, so recipients "
                   "know why this is being shared with them.")
    if scope == "members":
        if not recipients:
            raise _bad("Choose at least one approved recipient, or "
                       "keep this private.")
        return _sharing(owner_id, scope, recipients, None, purpose)
    if scope == "circle":
        if not circle_id:
            raise _bad("Choose which circle this is for.")
        try:
            circle = family.get_circle(circle_id, owner_id)
        except family.FamilyError:
            raise _not_found() from None
        if owner_id not in circle["member_ids"]:
            raise EmotionError(
                403, "Not available",
                "You can only share into a circle you belong to.",
                retry=False)
        if recipients:
            if any(r not in circle["member_ids"] for r in recipients):
                raise _bad("Approved recipients for a circle item "
                           "must belong to that circle.")
        else:
            recipients = [m for m in circle["member_ids"]
                          if m != owner_id]
        return _sharing(owner_id, scope, recipients, circle_id, purpose)
    # family scope: the whole directory, approved explicitly.
    if not recipients:
        recipients = [m["id"] for m in family.list_members()
                      if m["id"] != owner_id]
    return _sharing(owner_id, scope, recipients, None, purpose)


def _can_view(resource: dict, viewer_id: str) -> bool:
    """The single visibility rule every emotional read goes through."""
    sharing = resource.get("sharing") or {}
    if viewer_id == resource.get("owner_id"):
        return True
    if sharing.get("revoked"):
        return False
    if viewer_id in sharing.get("excluded_recipient_ids", []):
        return False
    scope = sharing.get("scope", "private")
    if scope == "private":
        return False
    if scope == "members":
        return viewer_id in sharing.get("approved_recipient_ids", [])
    if scope == "circle":
        if viewer_id not in sharing.get("approved_recipient_ids", []):
            return False
        try:
            circle = family.get_circle(sharing.get("circle_id") or "",
                                       viewer_id)
        except family.FamilyError:
            return False
        return viewer_id in circle["member_ids"]
    if scope == "family":
        try:
            family.get_member(viewer_id)
        except family.FamilyError:
            return False
        return True
    return False


def _visible_or_404(store_key: str, item_id: str,
                    viewer_id: str) -> dict:
    item = _store[store_key].get(item_id)
    if item is None or not _can_view(item, viewer_id):
        raise _not_found()
    return item


def _owned_or_404(store_key: str, item_id: str, owner_id: str) -> dict:
    """Owner-only action: anyone else gets the identical 404 when the
    item is not visible to them, and a plain 403 when it is."""
    item = _store[store_key].get(item_id)
    if item is None or (item.get("owner_id") != owner_id
                        and not _can_view(item, owner_id)):
        raise _not_found()
    if item.get("owner_id") != owner_id:
        raise EmotionError(403, "Not available",
                           "Only the owner can do that.", retry=False)
    return item


def _translation_entry(body: dict, supplied: dict | None,
                       source_language: str) -> dict | None:
    """One translation-history entry, honestly labelled.

    ``supplied`` is a finished result from app.main (live via the
    existing Sarvam adapter, or a labelled demo fallback). A caller
    may also supply translated text directly; it is labelled as
    supplied, never as live Sarvam. Nothing is fabricated here.
    """
    if supplied is not None:
        return {
            "id": _new_id("translation"),
            "source_language_code": source_language,
            "target_language_code":
                supplied.get("target_language_code"),
            "translated_text": supplied.get("translated_text"),
            "status": supplied.get("status", "demo_unavailable"),
            "live": bool(supplied.get("live")),
            "model": supplied.get("model"),
            "note": supplied.get("note") or (
                "Live translation; the original words above are "
                "unchanged." if supplied.get("live") else
                "Demo mode: no live translation was made, so the "
                "original words stand as they are."),
            "created_at": _now(),
        }
    translated = _text(body, "translated_text", "translation",
                       max_length=5000, label="translation")
    if not translated:
        return None
    target = _language(body, "target_language_code", "target_language",
                       default=source_language)
    return {
        "id": _new_id("translation"),
        "source_language_code": source_language,
        "target_language_code": target,
        "translated_text": translated,
        "status": "supplied",
        "live": False,
        "model": None,
        "note": ("Translation supplied with the message; the "
                 "original words above are unchanged."),
        "created_at": _now(),
    }


# --- Seed: fictional emotional examples ----------------------------------
# Member ids match app.services.family's seed. Every seeded item is a
# fictional example and says so.

def _seed() -> dict:
    voice = {
        "id": "voice-amma-morning-example",
        "owner_id": "amma", "sender_id": "amma",
        "title": "A morning hello from home (example)",
        "kind": "voice",
        "original": {
            "language_code": "te-IN",
            "language": LANGUAGES["te-IN"],
            "original_text": "Example words from Amma, kept exactly "
                             "as she said them.",
            "transcript": "Example words from Amma, kept exactly "
                          "as she said them.",
            "transcript_status": "supplied_demo_example",
            "media": {"filename": "morning-hello-example.wav",
                      "mime_type": "audio/wav",
                      "duration_seconds": 18, "stored": False,
                      "note": "Demo metadata only — the file itself "
                              "is not stored or sent anywhere."},
            "preserved": True,
        },
        "translations": [{
            "id": "translation-example-1",
            "source_language_code": "te-IN",
            "target_language_code": "en-IN",
            "translated_text": "Example translation, kept beside "
                               "the original — never instead of it.",
            "status": "supplied", "live": False, "model": None,
            "note": "Translation supplied with the message; the "
                    "original words above are unchanged.",
            "created_at": "2026-12-20T07:30:00+00:00",
        }],
        "collection_ids": ["collection-voices-from-home-example"],
        "replies": [{
            "id": "reply-example-1", "author_id": "sai",
            "kind": "text",
            "original_text": "Example reply from Sai.",
            "language_code": "te-IN",
            "created_at": "2026-12-20T08:05:00+00:00",
            "fictional_demo": True,
        }],
        "sharing": _sharing(
            "amma", "members", ["sai", "sister"], None,
            "So Sai and his sister can hear home whenever they "
            "would like."),
        "created_at": "2026-12-20T07:30:00+00:00",
        "fictional_demo": True,
    }
    collection = {
        "id": "collection-voices-from-home-example",
        "owner_id": "sai",
        "name": "Voices from home (example)",
        "description": "Example collection of voices Sai keeps "
                       "close.",
        "message_ids": ["voice-amma-morning-example"],
        "sharing": _sharing("sai"),
        "created_at": "2026-12-20T08:10:00+00:00",
        "fictional_demo": True,
    }
    memory = {
        "id": "memory-festival-morning-example",
        "owner_id": "sai",
        "title": "Festival morning at Thatha's house (example)",
        "occurred_at": "2019-01-14",
        "people_ids": ["thatha", "ammamma", "amma", "sister"],
        "places": ["Warangal (example)"],
        "versions": [{
            "id": "version-example-1", "author_id": "sai",
            "title": "Festival morning at Thatha's house (example)",
            "body": "Example memory in Sai's words: the radio, "
                    "the courtyard, and everyone together.",
            "status": "approved",
            "created_at": "2026-12-18T10:00:00+00:00",
        }],
        "approved_version_id": "version-example-1",
        "sharing": _sharing(
            "sai", "members", ["sister", "amma"], None,
            "Remember this together, each in our own words."),
        "created_at": "2026-12-18T10:00:00+00:00",
        "fictional_demo": True,
    }
    draft = {
        "id": "draft-sai-private-example",
        "owner_id": "sai",
        "title": "Words I am still shaping (example)",
        "body": "Private example draft. Only Sai can ever see this "
                "until he previews it and chooses to send it.",
        "language_code": "te-IN",
        "status": "private_draft",
        "recipient_ids": [],
        "purpose": None,
        "sent_at": None,
        "sharing": _sharing("sai"),
        "created_at": "2026-12-19T21:00:00+00:00",
        "updated_at": "2026-12-19T21:00:00+00:00",
        "fictional_demo": True,
    }
    question = {
        "id": "generation-question-example",
        "owner_id": "sai", "asker_id": "sai",
        "recipient_id": "thatha",
        "question": "Thatha, what did festival mornings sound "
                    "like when you were my age? (example)",
        "language_code": "te-IN",
        "status": "invited",
        "answer": None,
        "time_machine": {"status": "not_approved",
                         "approved_by": None, "approved_at": None},
        "sharing": _sharing(
            "sai", "members", ["thatha"], None,
            "One gentle question between generations."),
        "created_at": "2026-12-21T09:00:00+00:00",
        "fictional_demo": True,
    }
    tradition = {
        "id": "tradition-festival-recipe-example",
        "owner_id": "amma",
        "name": "Amma's festival recipe (example)",
        "description": "Example tradition: how the festival "
                       "morning dish is made at home.",
        "when_it_happens": "Festival mornings (example)",
        "contributions": [],
        "sharing": _sharing(
            "amma", "family",
            [m["id"] for m in family.list_members()
             if m["id"] != "amma"], None,
            "So everyone can cook it the same way, in any city."),
        "created_at": "2026-12-17T06:30:00+00:00",
        "fictional_demo": True,
    }
    activity = {
        "id": "activity-same-sunset-example",
        "owner_id": "cousin-ananya",
        "title": "Same sunset, four cities (example)",
        "activity_kind": "photo",
        "description": "Example: each cousin photographs today's "
                       "sunset from their city, if they would like.",
        "scheduled_for": None,
        "invitations": [
            {"member_id": mid, "status": "invited",
             "responded_at": None}
            for mid in ("sai", "sister", "cousin-arjun",
                        "cousin-meera")],
        "is_live": False,
        "live_note": "Not live: this is an invitation to do the "
                     "same small thing in your own time.",
        "sharing": _sharing(
            "cousin-ananya", "circle",
            ["sai", "sister", "cousin-arjun", "cousin-meera"],
            "cousins-corner",
            "A small shared moment for our circle."),
        "created_at": "2026-12-22T17:00:00+00:00",
        "fictional_demo": True,
    }
    mission = {
        "id": "mission-old-photo-example",
        "owner_id": "sister",
        "title": "Find one old family photo (example)",
        "description": "Example mission: if an old photo comes "
                       "to hand, share the story behind it. Only "
                       "if you would like — there is no hurry and "
                       "nothing to complete.",
        "voluntary": True,
        "participants": [],
        "sharing": _sharing(
            "sister", "members", ["sai", "cousin-ananya"], None,
            "A gentle shared mission, for whoever would like."),
        "created_at": "2026-12-22T11:00:00+00:00",
        "fictional_demo": True,
    }
    conversation = {
        "id": "conversation-sai-amma-example",
        "owner_id": "sai",
        "kind": "one_to_one",
        "title": "Sai and Amma (example)",
        "participant_ids": ["sai", "amma"],
        "messages": [{
            "id": "message-example-1", "author_id": "amma",
            "kind": "text",
            "original_text": "Example message from Amma, kept "
                             "exactly as written.",
            "language_code": "te-IN", "transcript": None,
            "media": None, "translations": [],
            "status": "demo_saved_not_delivered",
            "receipts": "not_available_in_demo",
            "created_at": "2026-12-23T08:00:00+00:00",
            "fictional_demo": True,
        }],
        "sharing": _sharing("sai", "members", ["amma"], None,
                            "A private conversation between the "
                            "two of them."),
        "created_at": "2026-12-23T08:00:00+00:00",
        "fictional_demo": True,
    }
    return {
        "voice_messages": {voice["id"]: voice},
        "collections": {collection["id"]: collection},
        "memories": {memory["id"]: memory},
        "drafts": {draft["id"]: draft},
        "generation_questions": {question["id"]: question},
        "traditions": {tradition["id"]: tradition},
        "activities": {activity["id"]: activity},
        "missions": {mission["id"]: mission},
        "conversations": {conversation["id"]: conversation},
        "presence": {},
        "personalization": {},
    }


_lock = threading.RLock()
_store: dict = _seed()


def reset_emotion_store() -> None:
    """Restore the fictional seed (used by tests; demo store only)."""
    global _store
    with _lock:
        _store = _seed()


def _public(item: dict) -> dict:
    result = copy.deepcopy(item)
    result["demo"] = True
    result["demo_note"] = DEMO_NOTE
    return result


def overview() -> dict:
    with _lock:
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "principle": PRINCIPLE, "equal_importance": True,
            "features": [
                "voice_from_home", "remember_us", "never_said",
                "generation_questions", "traditions",
                "same_moment", "missions", "conversations",
                "presence", "personalization", "journeys",
            ],
            "visibility_scopes": list(VISIBILITY_SCOPES),
            "private_items_visible_to_others": False,
            "original_words_always_preserved": True,
            "drafts_sent_automatically": False,
            "activities_are_live": False,
            "delivery_or_read_receipts": False,
            "choice_note": "Everything here is an invitation. "
                           "Joining, answering or replying is "
                           "always your choice, and skipping is "
                           "completely fine.",
        }


# --- Presence profiles, circles, personalisation -------------------------
# Presence is what a member chooses to share about themselves — never
# a live online signal, and never inferred.

def _presence_profile(member: dict) -> dict:
    saved = _store["presence"].get(member["id"]) or {}
    return {
        "member_id": member["id"],
        "name": member["name"], "relation": member["relation"],
        "relation_group": member["relation_group"],
        "city": member["city"],
        "language_code": member["language_code"],
        "language": member["language"],
        "interests": list(member["interests"]),
        "presence": {
            "status_text": saved.get("status_text", ""),
            "availability_note": saved.get("availability_note", ""),
            "sharing": saved.get("sharing", "not_sharing"),
            "is_live": False,
            "note": "Presence is written by the member themselves; "
                    "Anvaya does not show who is online.",
            "updated_at": saved.get("updated_at"),
        },
        "fictional_demo": True,
    }


def list_presence_profiles() -> dict:
    with _lock:
        return {"demo": True, "demo_note": DEMO_NOTE,
                "principle": PRINCIPLE,
                "members": [_presence_profile(m)
                            for m in family.list_members()]}


def get_presence(member_id: str) -> dict:
    with _lock:
        return {"demo": True, "demo_note": DEMO_NOTE,
                "profile": _presence_profile(_member_or_404(member_id))}


def update_presence(member_id: str, body: dict) -> dict:
    """A member writes their own presence note; nobody else's."""
    with _lock:
        body = clean_body(body)
        member = _member_or_404(member_id)
        actor = _text(body, "actor_id", "member_id", "owner_id",
                      max_length=120, label="member") or member_id
        if actor != member_id:
            raise EmotionError(
                403, "Not available",
                "Only you can write your own presence note.",
                retry=False)
        sharing = _text(body, "sharing", max_length=40,
                        label="presence choice") or "family"
        if sharing not in ("family", "not_sharing"):
            raise _bad("Presence can be shared with the family or "
                       "kept unshared.")
        _store["presence"][member_id] = {
            "status_text": _text(body, "status_text", "status",
                                 max_length=200, label="status"),
            "availability_note": _text(
                body, "availability_note", "availability",
                max_length=200, label="availability note"),
            "sharing": sharing, "updated_at": _now(),
        }
        return {"demo": True, "demo_note": DEMO_NOTE,
                "profile": _presence_profile(member),
                "message": "Your presence note is saved."}


def list_circles(viewer_id: str | None = None) -> dict:
    """Circles are reused from the family service, unchanged."""
    if viewer_id:
        _member_or_404(viewer_id)
    return {"demo": True, "demo_note": DEMO_NOTE,
            "circles_are_optional": True,
            "circles": family.list_circles(viewer_id)}


_PERSONALIZATION_FIELDS = {
    "language_code", "elder_mode", "reduce_motion", "large_text",
    "home_moment_topics", "favourite_collections",
    "companion_enabled", "voice_replies", "gentle_reminders",
}


def _default_personalization(member: dict) -> dict:
    return {
        "member_id": member["id"],
        "language_code": member["language_code"],
        "language": member["language"],
        "elder_mode": False, "reduce_motion": False,
        "large_text": False,
        "home_moment_topics": list(member["interests"][:3]),
        "favourite_collections": [],
        "companion_enabled": True, "voice_replies": True,
        "gentle_reminders": False,
        "design_note": "Personalisation changes content choices "
                       "only — never the design.",
    }


def _personalization_from(member: dict, current: dict,
                          body: dict) -> dict:
    unknown = set(body) - _PERSONALIZATION_FIELDS - {
        "actor_id", "member_id", "owner_id", "confirm", "apply"}
    if unknown:
        raise _bad("Some of those choices are not available. "
                   "Please pick from the options shown.")
    result = copy.deepcopy(current)
    if "language_code" in body:
        code = _language(body)
        result["language_code"] = code
        result["language"] = LANGUAGES[code]
    for field in ("elder_mode", "reduce_motion", "large_text",
                  "companion_enabled", "voice_replies",
                  "gentle_reminders"):
        if field in body:
            if not isinstance(body[field], bool):
                raise _bad("Each of those choices is on or off. "
                           "Please try again.")
            result[field] = body[field]
    for field in ("home_moment_topics", "favourite_collections"):
        if field in body:
            value = body[field]
            if not isinstance(value, list) or len(value) > 20 or \
                    not all(isinstance(v, str) and v.strip()
                            for v in value):
                raise _bad("Please list up to 20 short choices.")
            result[field] = [v.strip()[:80] for v in value]
    result["member_id"] = member["id"]
    return result


def get_personalization(member_id: str) -> dict:
    with _lock:
        member = _member_or_404(member_id)
        saved = _store["personalization"].get(member_id) \
            or _default_personalization(member)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "member_id": member_id,
                "personalization": copy.deepcopy(saved)}


def preview_personalization(member_id: str, body: dict) -> dict:
    """Preview only — nothing is saved until the member applies it."""
    with _lock:
        body = clean_body(body)
        member = _member_or_404(member_id)
        current = _store["personalization"].get(member_id) \
            or _default_personalization(member)
        proposed = _personalization_from(member, current, body)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "member_id": member_id, "saved": False,
                "current": copy.deepcopy(current),
                "proposed": proposed,
                "message": "This is only a preview. Nothing has "
                           "changed yet — apply it only if it "
                           "feels right."}


def update_personalization(member_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        member = _member_or_404(member_id)
        actor = _text(body, "actor_id", "member_id", "owner_id",
                      max_length=120, label="member") or member_id
        if actor != member_id:
            raise EmotionError(
                403, "Not available",
                "Personalisation belongs to each member alone.",
                retry=False)
        current = _store["personalization"].get(member_id) \
            or _default_personalization(member)
        updated = _personalization_from(member, current, body)
        _store["personalization"][member_id] = updated
        return {"demo": True, "demo_note": DEMO_NOTE,
                "member_id": member_id, "saved": True,
                "personalization": copy.deepcopy(updated),
                "message": "Your choices are saved."}


# --- A Voice from Home -----------------------------------------------------

def _voice_public(message: dict) -> dict:
    result = _public(message)
    result["permission"] = copy.deepcopy(message["sharing"])
    return result


def list_voice_messages(viewer_id: str,
                        collection_id: str | None = None) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        messages = [m for m in _store["voice_messages"].values()
                    if _can_view(m, viewer_id)]
        if collection_id:
            collection = _visible_or_404("collections",
                                         collection_id, viewer_id)
            wanted = set(collection["message_ids"])
            messages = [m for m in messages if m["id"] in wanted]
        messages.sort(key=lambda m: m["created_at"], reverse=True)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id,
                "messages": [_voice_public(m) for m in messages]}


def create_voice_message(body: dict,
                         translation: dict | None = None) -> dict:
    """Original words are stored exactly once and never rewritten;
    transcript/translation live beside them."""
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "sender_id", "actor_id",
                          "member_id")
        kind = _text(body, "kind", max_length=20,
                     label="message kind") or "voice"
        if kind not in ("voice", "text"):
            raise _bad("A voice from home is a voice or text "
                       "message.")
        original_text = _text(body, "original_text", "text", "body",
                              max_length=5000, label="original words")
        transcript = _text(body, "transcript", max_length=5000,
                           label="transcript")
        if kind == "text" and not original_text:
            raise _bad("Please add the words first.")
        if kind == "voice" and not (original_text or transcript
                                    or body.get("media")
                                    or body.get("audio")
                                    or body.get("filename")):
            raise _bad("Please add the recording, its words, or a "
                       "transcript first.")
        language = _language(
            body, default=_member_or_404(owner_id)["language_code"])
        # Default: shared with the named recipients, else private.
        default_scope = "members" if _id_list(
            body, "recipient_ids", "approved_recipient_ids") \
            else "private"
        sharing = _validate_sharing(owner_id, body, default_scope)
        collection_ids = []
        raw_collections = body.get("collection_ids") or []
        if not isinstance(raw_collections, list) or \
                not all(isinstance(c, str) for c in raw_collections):
            raise _bad("Please choose collections from the list "
                       "shown.")
        for collection_id in raw_collections:
            collection = _store["collections"].get(collection_id)
            if collection is None or \
                    collection["owner_id"] != owner_id:
                raise _not_found()
            collection_ids.append(collection_id)
        message = {
            "id": _new_id("voice"),
            "owner_id": owner_id, "sender_id": owner_id,
            "title": _text(body, "title", max_length=200,
                           label="title") or "A voice from home",
            "kind": kind,
            "original": {
                "language_code": language,
                "language": LANGUAGES[language],
                "original_text": original_text or transcript,
                "transcript": transcript or original_text,
                "transcript_status": (
                    "supplied" if transcript else
                    "original_words" if original_text else
                    "not_transcribed_in_demo"),
                "media": _media_metadata(body),
                "preserved": True,
            },
            "translations": [],
            "collection_ids": collection_ids,
            "replies": [],
            "sharing": sharing,
            "created_at": _now(), "fictional_demo": True,
        }
        entry = _translation_entry(body, translation, language)
        if entry:
            message["translations"].append(entry)
        _store["voice_messages"][message["id"]] = message
        for collection_id in collection_ids:
            ids = _store["collections"][collection_id]["message_ids"]
            if message["id"] not in ids:
                ids.append(message["id"])
        return _voice_public(message)


def get_voice_message(message_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        return _voice_public(_visible_or_404(
            "voice_messages", message_id, viewer_id))


def reply_to_voice_message(message_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        author_id = _actor(body, "author_id", "actor_id",
                           "member_id", "owner_id", "sender_id")
        message = _visible_or_404("voice_messages", message_id,
                                  author_id)
        kind = _text(body, "kind", max_length=20,
                     label="reply kind") or "text"
        if kind not in ("voice", "text"):
            raise _bad("A reply is a voice or text message.")
        text = _text(body, "original_text", "text", "body",
                     "transcript", max_length=5000, label="reply",
                     required=(kind == "text"))
        reply = {
            "id": _new_id("reply"), "author_id": author_id,
            "kind": kind, "original_text": text,
            "language_code": _language(
                body,
                default=_member_or_404(author_id)["language_code"]),
            "media": _media_metadata(body),
            "created_at": _now(), "fictional_demo": True,
        }
        message["replies"].append(reply)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "message_id": message_id, "reply": copy.deepcopy(reply),
                "note": "Demo reply, saved here only — nothing was "
                        "sent anywhere."}


def add_voice_translation(message_id: str, body: dict,
                          translation: dict | None = None) -> dict:
    """Append to translation history; the original never changes."""
    with _lock:
        body = clean_body(body)
        actor_id = _actor(body, "actor_id", "member_id", "owner_id",
                          "author_id")
        message = _visible_or_404("voice_messages", message_id,
                                  actor_id)
        entry = _translation_entry(
            body, translation, message["original"]["language_code"])
        if entry is None:
            raise _bad("Please add the translation first.")
        message["translations"].append(entry)
        return _voice_public(message)


def delete_voice_message(message_id: str, owner_id: str) -> dict:
    with _lock:
        _member_or_404(owner_id)
        _owned_or_404("voice_messages", message_id, owner_id)
        del _store["voice_messages"][message_id]
        for collection in _store["collections"].values():
            if message_id in collection["message_ids"]:
                collection["message_ids"].remove(message_id)
        return {"demo": True, "deleted": True, "id": message_id,
                "message": "That voice message is deleted."}


# --- Collections -----------------------------------------------------------

def list_collections(viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        collections = [c for c in _store["collections"].values()
                       if _can_view(c, viewer_id)]
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id,
                "collections": [_public(c) for c in collections]}


def create_collection(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        collection = {
            "id": _new_id("collection"), "owner_id": owner_id,
            "name": _text(body, "name", "title", required=True,
                          max_length=200, label="collection name"),
            "description": _text(body, "description",
                                 max_length=1000,
                                 label="description"),
            "message_ids": [],
            "sharing": _validate_sharing(owner_id, body),
            "created_at": _now(), "fictional_demo": True,
        }
        _store["collections"][collection["id"]] = collection
        return _public(collection)


def get_collection(collection_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        collection = _visible_or_404("collections", collection_id,
                                     viewer_id)
        result = _public(collection)
        result["messages"] = [
            _voice_public(_store["voice_messages"][mid])
            for mid in collection["message_ids"]
            if mid in _store["voice_messages"]
            and _can_view(_store["voice_messages"][mid], viewer_id)]
        return result


def add_to_collection(collection_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        collection = _owned_or_404("collections", collection_id,
                                   owner_id)
        message_id = _text(body, "message_id", "voice_message_id",
                           required=True, max_length=120,
                           label="voice message")
        _visible_or_404("voice_messages", message_id, owner_id)
        if message_id not in collection["message_ids"]:
            collection["message_ids"].append(message_id)
        message = _store["voice_messages"][message_id]
        if collection_id not in message["collection_ids"]:
            message["collection_ids"].append(collection_id)
        return get_collection(collection_id, owner_id)


# --- Remember Us? ----------------------------------------------------------

def _memory_public(memory: dict, viewer_id: str) -> dict:
    result = _public(memory)
    # Pending versions are for the owner and their author only;
    # everyone else sees approved versions.
    result["versions"] = [
        v for v in result["versions"]
        if v["status"] == "approved"
        or viewer_id in (memory["owner_id"], v["author_id"])]
    approved = next(
        (v for v in memory["versions"]
         if v["id"] == memory["approved_version_id"]), None)
    result["current_version"] = copy.deepcopy(approved)
    return result


def list_memories(viewer_id: str) -> dict:
    """Chronological, oldest first — a life in order, no ranking."""
    with _lock:
        _member_or_404(viewer_id)
        memories = [m for m in _store["memories"].values()
                    if _can_view(m, viewer_id)]
        memories.sort(key=lambda m: (m.get("occurred_at") or "",
                                     m["created_at"]))
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id, "order": "chronological",
                "memories": [_memory_public(m, viewer_id)
                             for m in memories]}


def create_memory(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id",
                          "author_id")
        title = _text(body, "title", required=True, max_length=200,
                      label="memory title")
        text = _text(body, "body", "text", "memory", required=True,
                     max_length=5000, label="memory")
        occurred_at = _text(body, "occurred_at", "date",
                            max_length=40, label="date") or None
        places = body.get("places") or []
        if not isinstance(places, list) or len(places) > 20 or \
                not all(isinstance(p, str) and p.strip()
                        for p in places):
            raise _bad("Please list places as short names.")
        default_scope = "members" if _id_list(
            body, "recipient_ids", "approved_recipient_ids") \
            else "private"
        version = {"id": _new_id("version"), "author_id": owner_id,
                   "title": title, "body": text, "status": "approved",
                   "created_at": _now()}
        memory = {
            "id": _new_id("memory"), "owner_id": owner_id,
            "title": title, "occurred_at": occurred_at,
            "people_ids": _id_list(body, "people_ids", "people"),
            "places": [p.strip()[:120] for p in places],
            "versions": [version],
            "approved_version_id": version["id"],
            "sharing": _validate_sharing(owner_id, body,
                                         default_scope),
            "created_at": _now(), "fictional_demo": True,
        }
        _store["memories"][memory["id"]] = memory
        return _memory_public(memory, owner_id)


def get_memory(memory_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        return _memory_public(
            _visible_or_404("memories", memory_id, viewer_id),
            viewer_id)


def add_memory_version(memory_id: str, body: dict) -> dict:
    """Another person's version stays pending until the owner
    approves it; the original version is never overwritten."""
    with _lock:
        body = clean_body(body)
        author_id = _actor(body, "author_id", "actor_id",
                           "member_id", "owner_id")
        memory = _visible_or_404("memories", memory_id, author_id)
        version = {
            "id": _new_id("version"), "author_id": author_id,
            "title": _text(body, "title", max_length=200,
                           label="title") or memory["title"],
            "body": _text(body, "body", "text", required=True,
                          max_length=5000, label="your version"),
            "status": ("approved" if author_id == memory["owner_id"]
                       else "pending_approval"),
            "created_at": _now(),
        }
        memory["versions"].append(version)
        if version["status"] == "approved":
            memory["approved_version_id"] = version["id"]
            memory["title"] = version["title"]
        result = _memory_public(memory, author_id)
        result["new_version"] = copy.deepcopy(version)
        result["message"] = (
            "Your version is saved." if version["status"] == "approved"
            else "Your version is saved and waiting for the owner "
                 "to approve it. The original is unchanged.")
        return result


def decide_memory_version(memory_id: str, version_id: str,
                          body: dict, approve: bool) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        memory = _owned_or_404("memories", memory_id, owner_id)
        version = next((v for v in memory["versions"]
                        if v["id"] == version_id), None)
        if version is None:
            raise _not_found()
        if version["status"] != "pending_approval":
            raise _bad("That version has already been decided.")
        version["status"] = "approved" if approve else "declined"
        version["decided_by"] = owner_id
        version["decided_at"] = _now()
        if approve:
            memory["approved_version_id"] = version["id"]
            memory["title"] = version["title"]
        result = _memory_public(memory, owner_id)
        result["message"] = (
            "That version is now part of the memory."
            if approve else
            "That version will stay out of the memory. Nothing "
            "else changed.")
        return result


def memory_questions(memory_id: str, viewer_id: str) -> dict:
    """Gentle contextual questions, built only from what this memory
    itself names. Deterministic demo prompts — no AI claim, and no
    invented memories."""
    with _lock:
        _member_or_404(viewer_id)
        memory = _visible_or_404("memories", memory_id, viewer_id)
        questions = []
        for person_id in memory["people_ids"]:
            if person_id == viewer_id:
                continue
            name = _member_or_404(person_id)["name"]
            questions.append({
                "id": f"question-{memory_id}-{person_id}",
                "for_member_id": person_id,
                "question": f"How do you remember "
                            f"\"{memory['title']}\"?",
                "context": f"About a memory with {name}.",
                "optional": True,
            })
        for place in memory["places"]:
            questions.append({
                "id": f"question-{memory_id}-place-"
                      f"{abs(hash(place)) % 100000}",
                "for_member_id": None,
                "question": f"What is one small thing about "
                            f"{place} you would like kept?",
                "context": "About a place named in this memory.",
                "optional": True,
            })
        if not questions:
            questions.append({
                "id": f"question-{memory_id}-general",
                "for_member_id": None,
                "question": "Is there a small detail of this "
                            "memory you would like to add, in "
                            "your own words?",
                "context": "Only if something comes to mind.",
                "optional": True,
            })
        return {"demo": True, "demo_note": DEMO_NOTE,
                "memory_id": memory_id,
                "source": "demo_contextual_prompts",
                "note": "Gentle demo prompts from this memory's own "
                        "people and places. Answering is always "
                        "your choice.",
                "questions": questions}


# --- Things I Never Said ---------------------------------------------------

def _draft_public(draft: dict) -> dict:
    result = _public(draft)
    result["auto_send"] = False
    result["note"] = ("Private until the owner previews it and "
                      "explicitly chooses to send it. It is never "
                      "sent automatically.")
    return result


def list_drafts(owner_id: str) -> dict:
    """Only the owner's own drafts — there is no other list."""
    with _lock:
        _member_or_404(owner_id)
        drafts = [d for d in _store["drafts"].values()
                  if d["owner_id"] == owner_id]
        drafts.sort(key=lambda d: d["updated_at"], reverse=True)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "owner_id": owner_id,
                "drafts": [_draft_public(d) for d in drafts]}


def create_draft(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id",
                          "author_id")
        draft = {
            "id": _new_id("draft"), "owner_id": owner_id,
            "title": _text(body, "title", max_length=200,
                           label="title") or "Things I never said",
            "body": _text(body, "body", "text", required=True,
                          max_length=5000, label="your words"),
            "language_code": _language(
                body,
                default=_member_or_404(owner_id)["language_code"]),
            "status": "private_draft", "recipient_ids": [],
            "purpose": None, "sent_at": None,
            "sharing": _sharing(owner_id),
            "created_at": _now(), "updated_at": _now(),
            "fictional_demo": True,
        }
        _store["drafts"][draft["id"]] = draft
        return _draft_public(draft)


def get_draft(draft_id: str, viewer_id: str) -> dict:
    """Owner-only while private; after a confirmed demo send, the
    chosen recipients may read it. Everyone else: identical 404."""
    with _lock:
        _member_or_404(viewer_id)
        draft = _store["drafts"].get(draft_id)
        if draft is None or not _can_view(draft, viewer_id):
            raise _not_found()
        return _draft_public(draft)


def update_draft(draft_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        draft = _owned_or_404("drafts", draft_id, owner_id)
        if draft["status"] != "private_draft":
            raise _bad("That has already been sent in this demo, "
                       "so it can no longer be edited.")
        if "title" in body:
            draft["title"] = _text(body, "title", required=True,
                                   max_length=200, label="title")
        if "body" in body or "text" in body:
            draft["body"] = _text(body, "body", "text",
                                  required=True, max_length=5000,
                                  label="your words")
        if "language_code" in body or "language" in body:
            draft["language_code"] = _language(body)
        draft["updated_at"] = _now()
        return _draft_public(draft)


def send_draft(draft_id: str, body: dict) -> dict:
    """Explicit confirmation or nothing happens. Demo send only:
    saved for the chosen recipients here, delivered nowhere."""
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        draft = _owned_or_404("drafts", draft_id, owner_id)
        if draft["status"] != "private_draft":
            raise _bad("That has already been sent in this demo.")
        if body.get("confirm") is not True and \
                body.get("confirmed") is not True:
            raise _bad("Please preview your words and confirm "
                       "before sending. Nothing has been sent.")
        recipients = [r for r in _id_list(
            body, "recipient_ids", "approved_recipient_ids",
            "recipients") if r != owner_id]
        if not recipients:
            raise _bad("Choose who this is for, or keep it "
                       "private a little longer.")
        purpose = _text(body, "purpose", max_length=300,
                        label="purpose of sharing") or \
            "Words I chose to share with you."
        draft["status"] = "sent_demo"
        draft["recipient_ids"] = recipients
        draft["purpose"] = purpose
        draft["sent_at"] = _now()
        draft["updated_at"] = _now()
        draft["sharing"] = _sharing(owner_id, "members",
                                    recipients, None, purpose)
        result = _draft_public(draft)
        result["message"] = (
            "Saved for the people you chose, in this demo only — "
            "nothing was delivered anywhere.")
        return result


def delete_draft(draft_id: str, owner_id: str) -> dict:
    with _lock:
        _member_or_404(owner_id)
        _owned_or_404("drafts", draft_id, owner_id)
        del _store["drafts"][draft_id]
        return {"demo": True, "deleted": True, "id": draft_id,
                "message": "That draft is deleted."}


# --- One Question Between Generations + time machine -----------------------

def list_generation_questions(viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        questions = [q for q in _store["generation_questions"].values()
                     if _can_view(q, viewer_id)
                     or viewer_id == q["recipient_id"]]
        questions.sort(key=lambda q: q["created_at"], reverse=True)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id,
                "questions": [_public(q) for q in questions],
                "choice_note": "Answering is always a choice, in "
                               "your own time and your own words."}


def create_generation_question(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        asker_id = _actor(body, "asker_id", "owner_id", "actor_id",
                          "member_id")
        recipient_id = _text(body, "recipient_id", "for_member_id",
                             required=True, max_length=120,
                             label="who this question is for")
        _member_or_404(recipient_id)
        if recipient_id == asker_id:
            raise _bad("Choose someone else in the family for "
                       "this question.")
        question = {
            "id": _new_id("generation-question"),
            "owner_id": asker_id, "asker_id": asker_id,
            "recipient_id": recipient_id,
            "question": _text(body, "question", "text",
                              required=True, max_length=1000,
                              label="question"),
            "language_code": _language(
                body,
                default=_member_or_404(asker_id)["language_code"]),
            "status": "invited", "answer": None,
            "time_machine": {"status": "not_approved",
                             "approved_by": None,
                             "approved_at": None},
            "sharing": _sharing(
                asker_id, "members", [recipient_id], None,
                _text(body, "purpose", max_length=300,
                      label="purpose of sharing") or
                "One gentle question between generations."),
            "created_at": _now(), "fictional_demo": True,
        }
        _store["generation_questions"][question["id"]] = question
        return _public(question)


def _generation_or_404(question_id: str, viewer_id: str) -> dict:
    question = _store["generation_questions"].get(question_id)
    if question is None or not (
            _can_view(question, viewer_id)
            or viewer_id == question["recipient_id"]):
        raise _not_found()
    return question


def get_generation_question(question_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        return _public(_generation_or_404(question_id, viewer_id))


def answer_generation_question(question_id: str, body: dict,
                               translation: dict | None = None) -> dict:
    """Only the person asked can answer, in their own words. The
    answer stays between asker and answerer until approval."""
    with _lock:
        body = clean_body(body)
        answerer_id = _actor(body, "answerer_id", "actor_id",
                             "member_id", "owner_id")
        question = _generation_or_404(question_id, answerer_id)
        if answerer_id != question["recipient_id"]:
            raise EmotionError(
                403, "Not available",
                "Only the person this question is for can answer "
                "it, in their own words.", retry=False)
        if question["answer"] is not None:
            raise _bad("That question already has an answer. The "
                       "original answer is kept as it is.")
        language = _language(
            body,
            default=_member_or_404(answerer_id)["language_code"])
        answer = {
            "id": _new_id("answer"), "author_id": answerer_id,
            "original_text": _text(
                body, "answer", "original_text", "text", "body",
                required=True, max_length=5000, label="answer"),
            "language_code": language,
            "transcript": _text(body, "transcript",
                                max_length=5000,
                                label="transcript") or None,
            "media": _media_metadata(body),
            "translations": [],
            "approval_status": "pending_approval",
            "created_at": _now(), "fictional_demo": True,
        }
        entry = _translation_entry(body, translation, language)
        if entry:
            answer["translations"].append(entry)
        question["answer"] = answer
        question["status"] = "answered_pending_approval"
        result = _public(question)
        result["message"] = (
            "Thank you. Your answer is kept between you and the "
            "person who asked, until you approve it for the "
            "family time machine.")
        return result


def decide_time_machine(question_id: str, body: dict,
                        approve: bool) -> dict:
    """The answerer approves (or not) sharing beyond the asker.
    Approval widens sharing only as the answerer chooses."""
    with _lock:
        body = clean_body(body)
        actor_id = _actor(body, "actor_id", "answerer_id",
                          "member_id", "owner_id")
        question = _generation_or_404(question_id, actor_id)
        if question["answer"] is None:
            raise _bad("There is no answer to approve yet.")
        if actor_id != question["answer"]["author_id"]:
            raise EmotionError(
                403, "Not available",
                "Only the person who answered can approve sharing "
                "their answer.", retry=False)
        if question["time_machine"]["status"] != "not_approved":
            raise _bad("That choice has already been made.")
        if approve:
            # Default widening: the whole family. The answerer may
            # instead name recipients / a circle / keep it members.
            sharing_body = dict(body)
            sharing_body.setdefault("scope", "family")
            sharing_body.setdefault(
                "purpose",
                "Approved by the answerer for the family time "
                "machine.")
            question["sharing"] = _validate_sharing(
                question["owner_id"], sharing_body)
            # Asker and answerer always keep access.
            for keep in (question["asker_id"],
                         question["answer"]["author_id"]):
                if keep != question["owner_id"] and keep not in \
                        question["sharing"]["approved_recipient_ids"]:
                    question["sharing"][
                        "approved_recipient_ids"].append(keep)
            question["answer"]["approval_status"] = "approved"
            question["status"] = "in_time_machine"
            question["time_machine"] = {
                "status": "approved", "approved_by": actor_id,
                "approved_at": _now()}
            message = ("Your answer is now in the family time "
                       "machine, shared exactly as you chose.")
        else:
            question["answer"]["approval_status"] = "kept_between_us"
            question["status"] = "answered_kept_between_us"
            question["time_machine"] = {
                "status": "kept_between_us",
                "approved_by": actor_id, "approved_at": _now()}
            message = ("Your answer stays between you and the "
                       "person who asked. That is completely fine.")
        result = _public(question)
        result["message"] = message
        return result


def list_time_machine(viewer_id: str) -> dict:
    """Only answers their answerer approved, visible to the viewer."""
    with _lock:
        _member_or_404(viewer_id)
        entries = []
        for question in _store["generation_questions"].values():
            if question["time_machine"]["status"] != "approved":
                continue
            if not (_can_view(question, viewer_id)
                    or viewer_id == question["recipient_id"]):
                continue
            entries.append({
                "id": f"time-machine-{question['id']}",
                "question_id": question["id"],
                "asker_id": question["asker_id"],
                "answerer_id": question["answer"]["author_id"],
                "question": question["question"],
                "answer": copy.deepcopy(question["answer"]),
                "approved_at":
                    question["time_machine"]["approved_at"],
                "sharing": copy.deepcopy(question["sharing"]),
                "fictional_demo": True,
            })
        entries.sort(key=lambda e: e["approved_at"] or "")
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id, "order": "chronological",
                "entries": entries}


# --- Our Little Traditions -------------------------------------------------

def list_traditions(viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        traditions = [t for t in _store["traditions"].values()
                      if _can_view(t, viewer_id)]
        traditions.sort(key=lambda t: t["name"].lower())
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id,
                "traditions": [_public(t) for t in traditions]}


def create_tradition(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id",
                          "author_id")
        default_scope = "members" if _id_list(
            body, "recipient_ids", "approved_recipient_ids") \
            else "private"
        tradition = {
            "id": _new_id("tradition"), "owner_id": owner_id,
            "name": _text(body, "name", "title", required=True,
                          max_length=200, label="tradition name"),
            "description": _text(body, "description", "body",
                                 "text", required=True,
                                 max_length=5000,
                                 label="how it goes"),
            "when_it_happens": _text(body, "when_it_happens",
                                     "when", max_length=200,
                                     label="when it happens"),
            "contributions": [],
            "sharing": _validate_sharing(owner_id, body,
                                         default_scope),
            "created_at": _now(), "fictional_demo": True,
        }
        _store["traditions"][tradition["id"]] = tradition
        return _public(tradition)


def get_tradition(tradition_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        tradition = _visible_or_404("traditions", tradition_id,
                                    viewer_id)
        result = _public(tradition)
        result["contributions"] = [
            c for c in result["contributions"]
            if c["status"] == "approved"
            or viewer_id in (tradition["owner_id"], c["author_id"])]
        return result


def add_tradition_contribution(tradition_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        author_id = _actor(body, "author_id", "actor_id",
                           "member_id", "owner_id")
        tradition = _visible_or_404("traditions", tradition_id,
                                    author_id)
        contribution = {
            "id": _new_id("contribution"), "author_id": author_id,
            "body": _text(body, "body", "text", required=True,
                          max_length=5000, label="your addition"),
            "status": ("approved"
                       if author_id == tradition["owner_id"]
                       else "pending_approval"),
            "created_at": _now(),
        }
        tradition["contributions"].append(contribution)
        result = get_tradition(tradition_id, author_id)
        result["new_contribution"] = copy.deepcopy(contribution)
        result["message"] = (
            "Your addition is saved."
            if contribution["status"] == "approved" else
            "Your addition is saved and waiting for the owner to "
            "approve it.")
        return result


def approve_tradition_contribution(tradition_id: str,
                                   contribution_id: str,
                                   body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        tradition = _owned_or_404("traditions", tradition_id,
                                  owner_id)
        contribution = next(
            (c for c in tradition["contributions"]
             if c["id"] == contribution_id), None)
        if contribution is None:
            raise _not_found()
        if contribution["status"] != "pending_approval":
            raise _bad("That addition has already been decided.")
        contribution["status"] = "approved"
        contribution["decided_by"] = owner_id
        contribution["decided_at"] = _now()
        result = get_tradition(tradition_id, owner_id)
        result["message"] = "That addition is now part of the " \
                            "tradition."
        return result


# --- Same Moment Together ----------------------------------------------------
# Invitations and participation only. Nothing here is live, and no
# one is shown as present, watching or taking part right now.

def list_activities(viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        activities = [a for a in _store["activities"].values()
                      if _can_view(a, viewer_id)]
        activities.sort(key=lambda a: a["created_at"], reverse=True)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id, "is_live": False,
                "activities": [_public(a) for a in activities]}


def create_activity(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id",
                          "organiser_id", "organizer_id")
        invited = [m for m in _id_list(
            body, "invited_ids", "invitee_ids", "recipient_ids",
            "approved_recipient_ids") if m != owner_id]
        if not invited and not body.get("circle_id") and \
                _text(body, "scope", "visibility_scope",
                      max_length=40, label="sharing choice") \
                not in ("circle", "family"):
            raise _bad("Invite at least one family member, or "
                       "share it with a circle or the family.")
        sharing_body = dict(body)
        if invited and not sharing_body.get("scope") and \
                not sharing_body.get("visibility_scope"):
            sharing_body["scope"] = "members"
            sharing_body["recipient_ids"] = invited
            sharing_body.setdefault(
                "purpose", "A small same-moment activity, for "
                           "whoever would like.")
        sharing = _validate_sharing(owner_id, sharing_body)
        if not invited:
            invited = list(sharing["approved_recipient_ids"])
        activity = {
            "id": _new_id("activity"), "owner_id": owner_id,
            "title": _text(body, "title", "name", required=True,
                           max_length=200, label="activity title"),
            "activity_kind": _text(body, "activity_kind", "kind",
                                   max_length=60,
                                   label="activity kind") or "together",
            "description": _text(body, "description", "body",
                                 max_length=2000,
                                 label="description"),
            "scheduled_for": _text(body, "scheduled_for", "when",
                                   max_length=60,
                                   label="when") or None,
            "invitations": [
                {"member_id": mid, "status": "invited",
                 "responded_at": None} for mid in invited],
            "is_live": False,
            "live_note": "Not live: this is an invitation to do "
                         "the same small thing in your own time.",
            "sharing": sharing,
            "created_at": _now(), "fictional_demo": True,
        }
        _store["activities"][activity["id"]] = activity
        return _public(activity)


def get_activity(activity_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        return _public(_visible_or_404("activities", activity_id,
                                       viewer_id))


def respond_to_activity(activity_id: str, body: dict) -> dict:
    """Join, decline or later — each answer is equally fine, and
    changing your mind is fine too."""
    with _lock:
        body = clean_body(body)
        member_id = _actor(body, "member_id", "actor_id",
                           "owner_id")
        activity = _visible_or_404("activities", activity_id,
                                   member_id)
        response = _text(body, "response", "status", required=True,
                         max_length=40, label="response").lower()
        response = {"join": "joined", "yes": "joined",
                    "decline": "declined", "no": "declined",
                    "maybe": "later"}.get(response, response)
        if response not in ACTIVITY_RESPONSES:
            raise _bad("Please choose joined, declined or later — "
                       "each is completely fine.")
        invitation = next(
            (i for i in activity["invitations"]
             if i["member_id"] == member_id), None)
        if invitation is None:
            if member_id == activity["owner_id"]:
                raise _bad("You organised this one; everyone you "
                           "invited can answer for themselves.")
            raise _not_found()
        invitation["status"] = response
        invitation["responded_at"] = _now()
        result = _public(activity)
        result["message"] = {
            "joined": "Lovely — enjoy it in your own time.",
            "declined": "Of course. There will be other small "
                        "moments whenever you would like.",
            "later": "No hurry at all. It will be here if you "
                     "would like it later.",
        }[response]
        return result


# --- Family missions (voluntary, no scores, no ranking) --------------------

def list_missions(viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        missions = [m for m in _store["missions"].values()
                    if _can_view(m, viewer_id)]
        missions.sort(key=lambda m: m["created_at"], reverse=True)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id, "voluntary": True,
                "missions": [_public(m) for m in missions],
                "choice_note": "Missions are invitations only. "
                               "There is nothing to win and "
                               "nothing to keep up with."}


def create_mission(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        default_scope = "members" if _id_list(
            body, "recipient_ids", "approved_recipient_ids",
            "invited_ids") else "private"
        sharing_body = dict(body)
        if body.get("invited_ids") and \
                not sharing_body.get("recipient_ids"):
            sharing_body["recipient_ids"] = body["invited_ids"]
        mission = {
            "id": _new_id("mission"), "owner_id": owner_id,
            "title": _text(body, "title", "name", required=True,
                           max_length=200, label="mission title"),
            "description": _text(body, "description", "body",
                                 max_length=2000,
                                 label="description"),
            "voluntary": True,
            "participants": [],
            "sharing": _validate_sharing(owner_id, sharing_body,
                                         default_scope),
            "created_at": _now(), "fictional_demo": True,
        }
        _store["missions"][mission["id"]] = mission
        return _public(mission)


def get_mission(mission_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        return _public(_visible_or_404("missions", mission_id,
                                       viewer_id))


def _mission_participant(mission: dict, member_id: str) -> dict | None:
    return next((p for p in mission["participants"]
                 if p["member_id"] == member_id), None)


def join_mission(mission_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        member_id = _actor(body, "member_id", "actor_id",
                           "owner_id")
        mission = _visible_or_404("missions", mission_id, member_id)
        if _mission_participant(mission, member_id) is None:
            mission["participants"].append({
                "member_id": member_id, "status": "joined",
                "joined_at": _now(), "done_at": None})
        result = _public(mission)
        result["message"] = "You are in, in your own time. " \
                            "Leaving later is fine too."
        return result


def leave_mission(mission_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        member_id = _actor(body, "member_id", "actor_id",
                           "owner_id")
        mission = _visible_or_404("missions", mission_id, member_id)
        mission["participants"] = [
            p for p in mission["participants"]
            if p["member_id"] != member_id]
        result = _public(mission)
        result["message"] = "Of course — no explanation needed."
        return result


def done_mission(mission_id: str, body: dict) -> dict:
    """Marking your own part done, for yourself. It is not compared
    with anyone else's, ever."""
    with _lock:
        body = clean_body(body)
        member_id = _actor(body, "member_id", "actor_id",
                           "owner_id")
        mission = _visible_or_404("missions", mission_id, member_id)
        participant = _mission_participant(mission, member_id)
        if participant is None:
            participant = {"member_id": member_id, "status": "joined",
                           "joined_at": _now(), "done_at": None}
            mission["participants"].append(participant)
        participant["status"] = "done"
        participant["done_at"] = _now()
        result = _public(mission)
        result["message"] = "Thank you for that small moment."
        return result


# --- Family conversations ----------------------------------------------------
# 1-to-1 and group, text / voice / image metadata, translation
# history and search. Demo-saved only: no delivery, no read receipts.

def _conversation_or_404(conversation_id: str,
                         viewer_id: str) -> dict:
    conversation = _store["conversations"].get(conversation_id)
    if conversation is None or \
            viewer_id not in conversation["participant_ids"]:
        raise _not_found()
    return conversation


def _conversation_public(conversation: dict,
                         with_messages: bool = True) -> dict:
    result = _public(conversation)
    if not with_messages:
        result["message_count"] = len(conversation["messages"])
        result.pop("messages", None)
    result["receipts"] = "not_available_in_demo"
    result["delivery_note"] = (
        "Demo conversation: messages are saved here only and are "
        "not delivered anywhere.")
    return result


def list_conversations(viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        conversations = [
            c for c in _store["conversations"].values()
            if viewer_id in c["participant_ids"]]
        conversations.sort(key=lambda c: c["created_at"],
                           reverse=True)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id,
                "conversations": [
                    _conversation_public(c, with_messages=False)
                    for c in conversations]}


def create_conversation(body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        owner_id = _actor(body, "owner_id", "actor_id", "member_id",
                          "creator_id")
        participants = [owner_id]
        for member_id in _id_list(body, "participant_ids",
                                  "member_ids", "recipient_ids"):
            if member_id not in participants:
                participants.append(member_id)
        if len(participants) < 2:
            raise _bad("Choose at least one other family member "
                       "for this conversation.")
        kind = _text(body, "kind", "type", max_length=20,
                     label="conversation kind").lower()
        if kind in ("one_to_one", "1-1", "direct", ""):
            kind = "one_to_one" if len(participants) == 2 else "group"
        elif kind == "group":
            if len(participants) < 3:
                raise _bad("A group conversation needs at least "
                           "three people; two people is a "
                           "one-to-one conversation.")
        else:
            raise _bad("A conversation is one-to-one or a group.")
        if kind == "one_to_one" and len(participants) != 2:
            raise _bad("A one-to-one conversation is between two "
                       "people; choose group for more.")
        names = [_member_or_404(m)["name"] for m in participants]
        conversation = {
            "id": _new_id("conversation"), "owner_id": owner_id,
            "kind": kind,
            "title": _text(body, "title", "name", max_length=200,
                           label="conversation title")
                     or ", ".join(names),
            "participant_ids": participants,
            "messages": [],
            "sharing": _sharing(
                owner_id, "members",
                [m for m in participants if m != owner_id], None,
                "A conversation between its participants only."),
            "created_at": _now(), "fictional_demo": True,
        }
        _store["conversations"][conversation["id"]] = conversation
        return _conversation_public(conversation)


def get_conversation(conversation_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        return _conversation_public(
            _conversation_or_404(conversation_id, viewer_id))


def add_conversation_message(conversation_id: str, body: dict,
                             translation: dict | None = None) -> dict:
    with _lock:
        body = clean_body(body)
        author_id = _actor(body, "author_id", "actor_id",
                           "member_id", "sender_id", "owner_id")
        conversation = _conversation_or_404(conversation_id,
                                            author_id)
        kind = _text(body, "kind", "type", max_length=20,
                     label="message kind").lower() or "text"
        if kind not in MESSAGE_KINDS:
            raise _bad("A message is text, voice or an image.")
        original_text = _text(body, "original_text", "text", "body",
                              max_length=5000,
                              label="message words")
        transcript = _text(body, "transcript", max_length=5000,
                           label="transcript")
        media = _media_metadata(body)
        if kind == "text" and not original_text:
            raise _bad("Please add the words first.")
        if kind == "voice" and not (original_text or transcript
                                    or media):
            raise _bad("Please add the recording, its words, or "
                       "a transcript first.")
        if kind == "image" and not (media or original_text):
            raise _bad("Please add the image details or a caption "
                       "first.")
        language = _language(
            body,
            default=_member_or_404(author_id)["language_code"])
        message = {
            "id": _new_id("message"), "author_id": author_id,
            "kind": kind,
            "original_text": original_text or transcript,
            "language_code": language,
            "transcript": transcript or None,
            "media": media,
            "translations": [],
            "status": "demo_saved_not_delivered",
            "receipts": "not_available_in_demo",
            "created_at": _now(), "fictional_demo": True,
        }
        entry = _translation_entry(body, translation, language)
        if entry:
            message["translations"].append(entry)
        conversation["messages"].append(message)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "conversation_id": conversation_id,
                "message": copy.deepcopy(message),
                "note": "Demo message, saved here only — nothing "
                        "was delivered anywhere."}


def add_message_translation(conversation_id: str, message_id: str,
                            body: dict,
                            translation: dict | None = None) -> dict:
    """Append to a message's translation history; the original
    words never change."""
    with _lock:
        body = clean_body(body)
        actor_id = _actor(body, "actor_id", "member_id",
                          "author_id", "owner_id")
        conversation = _conversation_or_404(conversation_id,
                                            actor_id)
        message = next((m for m in conversation["messages"]
                        if m["id"] == message_id), None)
        if message is None:
            raise _not_found()
        entry = _translation_entry(body, translation,
                                   message["language_code"])
        if entry is None:
            raise _bad("Please add the translation first.")
        message["translations"].append(entry)
        return {"demo": True, "demo_note": DEMO_NOTE,
                "conversation_id": conversation_id,
                "message": copy.deepcopy(message)}


def _message_matches(message: dict, needle: str) -> bool:
    haystacks = [message.get("original_text") or "",
                 message.get("transcript") or ""]
    haystacks += [t.get("translated_text") or ""
                  for t in message.get("translations", [])]
    media = message.get("media") or {}
    haystacks += [media.get("alt_text") or "",
                  media.get("caption") or "",
                  media.get("filename") or ""]
    return any(needle in h.lower() for h in haystacks)


def search_conversation(conversation_id: str, viewer_id: str,
                        query: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        conversation = _conversation_or_404(conversation_id,
                                            viewer_id)
        needle = (query or "").strip().lower()
        messages = [m for m in conversation["messages"]
                    if not needle or _message_matches(m, needle)]
        return {"demo": True, "demo_note": DEMO_NOTE,
                "conversation_id": conversation_id, "query": query,
                "messages": copy.deepcopy(messages)}


def search_emotion(viewer_id: str, query: str) -> dict:
    """Search only what the viewer may already see: their
    conversations, voices from home and memories. Private items of
    other people can never appear."""
    with _lock:
        _member_or_404(viewer_id)
        needle = (query or "").strip().lower()
        results = []
        for conversation in _store["conversations"].values():
            if viewer_id not in conversation["participant_ids"]:
                continue
            for message in conversation["messages"]:
                if needle and _message_matches(message, needle):
                    results.append({
                        "type": "conversation_message",
                        "conversation_id": conversation["id"],
                        "message_id": message["id"],
                        "author_id": message["author_id"],
                        "kind": message["kind"],
                        "original_text": message["original_text"],
                        "created_at": message["created_at"]})
        for voice in _store["voice_messages"].values():
            if not _can_view(voice, viewer_id):
                continue
            text = " ".join([
                voice["title"],
                voice["original"]["original_text"] or "",
                voice["original"]["transcript"] or ""])
            if needle and needle in text.lower():
                results.append({
                    "type": "voice_from_home", "id": voice["id"],
                    "owner_id": voice["owner_id"],
                    "title": voice["title"],
                    "created_at": voice["created_at"]})
        for memory in _store["memories"].values():
            if not _can_view(memory, viewer_id):
                continue
            approved = next(
                (v for v in memory["versions"]
                 if v["id"] == memory["approved_version_id"]), {})
            text = " ".join([memory["title"],
                             approved.get("body") or ""])
            if needle and needle in text.lower():
                results.append({
                    "type": "memory", "id": memory["id"],
                    "owner_id": memory["owner_id"],
                    "title": memory["title"],
                    "created_at": memory["created_at"]})
        results.sort(key=lambda r: r["created_at"])
        return {"demo": True, "demo_note": DEMO_NOTE,
                "viewer_id": viewer_id, "query": query,
                "order": "chronological", "results": results}


# --- Sharing consent: share / revoke -----------------------------------------
# Owner, approved recipients, scope and purpose travel with every
# shared item; revoking takes effect immediately.

_SHAREABLE = {
    "voice": "voice_messages", "voice_from_home": "voice_messages",
    "voice_message": "voice_messages",
    "collection": "collections",
    "memory": "memories", "remember_us": "memories",
    "tradition": "traditions",
    "activity": "activities", "same_moment": "activities",
    "mission": "missions",
}


def share_item(kind: str, item_id: str, body: dict) -> dict:
    with _lock:
        body = clean_body(body)
        store_key = _SHAREABLE.get(kind)
        if store_key is None:
            raise _not_found()
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        item = _owned_or_404(store_key, item_id, owner_id)
        if _text(body, "scope", "visibility_scope", max_length=40,
                 label="sharing choice") == "private":
            raise _bad("To make this private again, revoke its "
                       "sharing instead.")
        item["sharing"] = _validate_sharing(owner_id, body)
        result = _public(item)
        result["permission"] = copy.deepcopy(item["sharing"])
        result["message"] = "Sharing updated exactly as you chose."
        return result


def revoke_item(kind: str, item_id: str, body: dict) -> dict:
    """Revoke for everyone, or for one recipient. The owner keeps
    their own item; everyone else loses access immediately."""
    with _lock:
        body = clean_body(body)
        store_key = _SHAREABLE.get(kind)
        if store_key is None:
            raise _not_found()
        owner_id = _actor(body, "owner_id", "actor_id", "member_id")
        item = _owned_or_404(store_key, item_id, owner_id)
        recipient_id = _text(body, "recipient_id", max_length=120,
                             label="recipient") or None
        sharing = item["sharing"]
        if recipient_id is None:
            sharing["revoked"] = True
            sharing["revoked_at"] = _now()
            message = "Sharing is revoked. Only you can see this " \
                      "now."
        else:
            _member_or_404(recipient_id)
            if recipient_id in sharing["approved_recipient_ids"]:
                sharing["approved_recipient_ids"].remove(recipient_id)
            if recipient_id not in sharing["excluded_recipient_ids"]:
                sharing["excluded_recipient_ids"].append(recipient_id)
            message = "That person's access is revoked. Everyone " \
                      "else you chose keeps theirs."
        result = _public(item)
        result["permission"] = copy.deepcopy(sharing)
        result["message"] = message
        return result


# --- Journeys 1-4 --------------------------------------------------------------
# Helper descriptions of the four emotional journeys, with the
# endpoints and fictional seed examples each one uses.

JOURNEYS = {
    "1": {
        "id": "1", "name": "A Voice from Home",
        "feeling": "Hear home, in their own voice and language, "
                   "whenever you would like.",
        "steps": [
            "A family member leaves a voice or text message; the "
            "original is kept exactly as given.",
            "Transcript and translation sit beside the original, "
            "honestly labelled, never replacing it.",
            "You reply in your own words and language, and keep "
            "favourite voices in your own collections.",
            "The sender controls permission and can revoke it at "
            "any time.",
        ],
        "endpoints": [
            "GET /emotion/voice-from-home?viewer_id=",
            "POST /emotion/voice-from-home",
            "POST /emotion/voice-from-home/{id}/reply",
            "GET /emotion/collections?viewer_id=",
            "POST /emotion/sharing/voice/{id}/share",
            "POST /emotion/sharing/voice/{id}/revoke",
        ],
        "seed_example_id": "voice-amma-morning-example",
    },
    "2": {
        "id": "2", "name": "Remember Us?",
        "feeling": "A shared past, told by everyone who was there, "
                   "each in their own words.",
        "steps": [
            "Memories are kept in chronological order.",
            "Gentle questions come only from the people and places "
            "a memory itself names.",
            "Anyone the memory is shared with can add their "
            "version; it waits for the owner's approval.",
            "Approved versions join the memory; the original is "
            "never overwritten.",
        ],
        "endpoints": [
            "GET /emotion/memories?viewer_id=",
            "POST /emotion/memories",
            "GET /emotion/memories/{id}/questions?viewer_id=",
            "POST /emotion/memories/{id}/versions",
            "POST /emotion/memories/{id}/versions/{version_id}/approve",
        ],
        "seed_example_id": "memory-festival-morning-example",
    },
    "3": {
        "id": "3", "name": "Things I Never Said",
        "feeling": "Words that are hard to say, kept safe until "
                   "you are ready — if that day comes.",
        "steps": [
            "Write a private draft. Only you can ever see it.",
            "Shape it in your own time; nothing is sent "
            "automatically, ever.",
            "Preview it, choose who it is for, and confirm "
            "explicitly before any demo send.",
            "Keeping it private forever is a complete and fine "
            "ending too.",
        ],
        "endpoints": [
            "GET /emotion/never-said?owner_id=",
            "POST /emotion/never-said",
            "PUT /emotion/never-said/{id}",
            "POST /emotion/never-said/{id}/send",
        ],
        "seed_example_id": "draft-sai-private-example",
    },
    "4": {
        "id": "4", "name": "One Question Between Generations",
        "feeling": "One gentle question, answered in their own "
                   "words, kept for the family with permission.",
        "steps": [
            "Ask one person one gentle question.",
            "They answer in their own language and words, in "
            "their own time — or not at all; both are fine.",
            "The answer stays between the two of you until the "
            "answerer approves sharing it.",
            "Approved answers join the family time machine, "
            "shared exactly as the answerer chose.",
        ],
        "endpoints": [
            "GET /emotion/generation-questions?viewer_id=",
            "POST /emotion/generation-questions",
            "POST /emotion/generation-questions/{id}/answer",
            "POST /emotion/generation-questions/{id}/approve-time-machine",
            "GET /emotion/time-machine?viewer_id=",
        ],
        "seed_example_id": "generation-question-example",
    },
}


def list_journeys() -> dict:
    return {"demo": True, "demo_note": DEMO_NOTE,
            "principle": PRINCIPLE,
            "journeys": [copy.deepcopy(JOURNEYS[key])
                         for key in sorted(JOURNEYS)],
            "choice_note": "Each journey is an invitation. Start "
                           "one, skip one, or simply enjoy "
                           "reading — each choice is equally fine."}


def get_journey(journey_id: str) -> dict:
    journey = JOURNEYS.get(str(journey_id).strip().lower()
                           .removeprefix("journey-")
                           .removeprefix("journey"))
    if journey is None:
        raise _not_found()
    return {"demo": True, "demo_note": DEMO_NOTE,
            "journey": copy.deepcopy(journey)}
