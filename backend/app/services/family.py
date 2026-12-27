"""Entire Family Connection Architecture — in-memory demo service.

Principle: every family member matters equally, and connection is
always the user's choice. There is no ranking of people, no score,
no priority order and no guilt anywhere in this module: members,
circles, capabilities and suggestions are presented as equals the
user may pick from, skip, or ignore entirely.

This is a clearly labelled DEMO store. All seeded people are
fictional examples (grandparents, parents, two siblings — Sai and
his sister — three cousins, an uncle, plus aunt / child / guardian
examples). State lives only in server memory for the life of the
process; nothing is persisted, no secrets are held, and no real
family data is involved. A real deployment would replace this store
with authenticated, persistent storage behind the same interface.

Visibility model (personal vs shared context separation):
- ``private``  — personal context. Visible to the owner only, never
  to any other member and never to any circle, whatever circles the
  owner belongs to.
- ``members``  — shared with the owner's approved recipients only.
- ``circle``   — shared inside one optional circle. Circles have
  independent visibility: sharing into one circle exposes nothing to
  another circle or to the wider family.
- ``family``   — shared with the whole family directory.

Every shared item carries its owner, approved recipients, visibility
scope and purpose, and the owner can revoke sharing (for everyone,
or for one recipient) at any time; revocation takes effect
immediately. Only an explicit share action by the owner can move an
item out of ``private``.
"""

from __future__ import annotations

import copy
import re
import threading
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field

DEMO_NOTE = (
    "In-memory demo store: fictional example family, nothing is "
    "persisted and no real family data or secrets are held."
)
PRINCIPLE = (
    "Every family member matters equally. Connection is always your "
    "choice — pick anyone, any circle, or no one at all."
)

LANGUAGE_NAMES = {
    "te-IN": "Telugu", "hi-IN": "Hindi", "en-IN": "English",
    "kn-IN": "Kannada", "ta-IN": "Tamil", "ml-IN": "Malayalam",
    "bn-IN": "Bengali", "gu-IN": "Gujarati", "or-IN": "Odia",
    "ur-IN": "Urdu",
}

VISIBILITY_SCOPES = ("private", "members", "circle", "family")
CIRCLE_VISIBILITIES = ("members_only", "family_visible_metadata")


class FamilyError(Exception):
    """A clean, user-safe family-domain error (status + message)."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# --- Request schemas ----------------------------------------------------

class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    # Flexible: any relation label the family uses ("mavayya",
    # "guardian", "family friend", ...) — never a fixed enum.
    relation: str = Field(min_length=1, max_length=80)
    relation_group: str = Field(default="family", max_length=40)
    city: str = Field(default="", max_length=80)
    language_code: str = Field(default="en-IN", max_length=10)
    interests: list[str] = Field(default_factory=list, max_length=20)


class RelationshipCreate(BaseModel):
    from_member_id: str = Field(min_length=1)
    to_member_id: str = Field(min_length=1)
    # Flexible free-text label, e.g. "cousin", "guardian of",
    # "childhood playmate". Direction is from -> to as labelled.
    label: str = Field(min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=300)


class CircleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=300)
    created_by: str = Field(min_length=1)
    member_ids: list[str] = Field(default_factory=list)
    # Independent per circle: members_only hides even the circle's
    # existence from non-members; family_visible_metadata lets the
    # family see that the circle exists, but never its items.
    visibility: str = Field(default="members_only")


class CircleMemberAdd(BaseModel):
    member_id: str = Field(min_length=1)
    added_by: str = Field(min_length=1)


class ItemCreate(BaseModel):
    owner_id: str = Field(min_length=1)
    # Flexible kind: story, voice_message, photo, question,
    # tradition, activity, journal, draft, memory, checkin, ...
    kind: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=5000)
    visibility_scope: str = Field(default="private")
    approved_recipient_ids: list[str] = Field(default_factory=list)
    circle_id: str | None = None
    # Why this is being shared; required for every shared scope.
    purpose: str | None = Field(default=None, max_length=300)


class ItemShare(BaseModel):
    owner_id: str = Field(min_length=1)
    visibility_scope: str = Field(min_length=1)
    approved_recipient_ids: list[str] = Field(default_factory=list)
    circle_id: str | None = None
    purpose: str = Field(min_length=1, max_length=300)


class ItemRevoke(BaseModel):
    owner_id: str = Field(min_length=1)
    # Omit to revoke sharing for everyone; set to revoke one person.
    recipient_id: str | None = None


# --- Seven capabilities -------------------------------------------------
# The seven Together capabilities, each with member/circle scoping
# metadata. They are equals: listed alphabetically by id, with no
# order of importance implied.

def _capability(cid, name, description, scopes, default_visibility):
    return {
        "id": cid,
        "name": name,
        "description": description,
        "scopes": list(scopes),
        "member_scoping": {
            "supports_member_to_member": "members" in scopes,
            "requires_approved_recipients": "members" in scopes,
            "owner_can_revoke_any_time": True,
        },
        "circle_scoping": {
            "supports_circle": "circle" in scopes,
            "independent_visibility": True,
            "circle_membership_is_optional": True,
        },
        "supports_family_scope": "family" in scopes,
        "supports_private": "private" in scopes,
        "default_visibility": default_visibility,
        "user_choice_required": True,
    }


CAPABILITIES = sorted(
    [
        _capability(
            "daily_checkin", "How Was Your Day",
            "Share how today felt, or keep it in a private journal.",
            ("private", "members", "circle", "family"), "private"),
        _capability(
            "family_missions", "Family Missions",
            "Small shared missions anyone may join, or skip.",
            ("members", "circle", "family"), "circle"),
        _capability(
            "generations_connect", "Generations Connect",
            "Speak in your language; family hears it in theirs, "
            "with the original kept safe.",
            ("members", "circle", "family"), "members"),
        _capability(
            "one_question", "One Question Between Generations",
            "One gentle question to ask anyone in the family, "
            "whenever it feels right.",
            ("private", "members", "circle", "family"), "members"),
        _capability(
            "same_moment", "Same Moment Together",
            "The same song, recipe or movie across cities, so "
            "distance feels a little smaller.",
            ("members", "circle", "family"), "circle"),
        _capability(
            "time_capsule", "Time Capsule",
            "Stories, photos and voice memories kept for the "
            "people the owner chooses.",
            ("private", "members", "circle", "family"), "private"),
        _capability(
            "unspoken", "Things I Never Said",
            "Words kept private until the owner previews them and "
            "chooses whether to send, and to whom.",
            ("private", "members"), "private"),
    ],
    key=lambda c: c["id"],
)


# --- Seed: fictional extended family ------------------------------------

def _member(mid, name, relation, group, city, language_code, interests):
    return {
        "id": mid, "name": name, "relation": relation,
        "relation_group": group, "city": city,
        "language_code": language_code,
        "language": LANGUAGE_NAMES.get(language_code, language_code),
        "interests": list(interests),
        "fictional_demo": True,
    }


def _seed() -> dict:
    members = [
        _member("thatha", "Thatha (example)", "grandfather",
                "grandparent", "Warangal", "te-IN",
                ["old radio songs", "village stories", "morning walks"]),
        _member("ammamma", "Ammamma (example)", "grandmother",
                "grandparent", "Warangal", "te-IN",
                ["recipes", "festival mornings", "gardening"]),
        _member("nanna", "Nanna (example)", "father", "parent",
                "Hyderabad", "te-IN", ["cricket", "old photographs"]),
        _member("amma", "Amma (example)", "mother", "parent",
                "Hyderabad", "te-IN", ["cooking", "temple visits", "songs"]),
        _member("sai", "Sai", "self / son / brother", "self",
                "Hyderabad", "te-IN", ["building apps", "music", "movies"]),
        _member("sister", "Keerthi (example)", "sister", "sibling",
                "Bengaluru", "te-IN", ["painting", "childhood games"]),
        _member("cousin-ananya", "Ananya (example)", "cousin", "cousin",
                "Bengaluru", "kn-IN", ["photography", "travel"]),
        _member("cousin-arjun", "Arjun (example)", "cousin", "cousin",
                "Chennai", "ta-IN", ["football", "cooking experiments"]),
        _member("cousin-meera", "Meera (example)", "cousin", "cousin",
                "Pune", "hi-IN", ["books", "classical dance"]),
        _member("uncle-ravi", "Ravi Mavayya (example)", "uncle", "uncle",
                "Vijayawada", "te-IN", ["family traditions", "gardening"]),
        _member("aunt-lakshmi", "Lakshmi Attayya (example)", "aunt",
                "aunt", "Vijayawada", "te-IN", ["festivals", "recipes"]),
        _member("child-aarav", "Aarav (example)",
                "child (of uncle and aunt)", "child",
                "Vijayawada", "te-IN", ["drawing", "stories"]),
        _member("guardian-padma", "Padma (example)", "guardian",
                "guardian", "Warangal", "te-IN",
                ["school days", "family history"]),
    ]
    by_id = {m["id"]: m for m in members}

    def rel(a, b, label, note=None):
        return {"id": f"rel-{a}-{b}-{re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')}",
                "from_member_id": a, "to_member_id": b,
                "label": label, "note": note}

    relationships = [
        rel("sai", "thatha", "grandchild–grandparent"),
        rel("sai", "ammamma", "grandchild–grandparent"),
        rel("sister", "thatha", "grandchild–grandparent"),
        rel("sister", "ammamma", "grandchild–grandparent"),
        rel("sai", "nanna", "child–parent"),
        rel("sai", "amma", "child–parent"),
        rel("sister", "nanna", "child–parent"),
        rel("sister", "amma", "child–parent"),
        rel("sai", "sister", "siblings"),
        rel("sai", "cousin-ananya", "cousin–cousin"),
        rel("sai", "cousin-arjun", "cousin–cousin"),
        rel("sai", "cousin-meera", "cousin–cousin"),
        rel("sister", "cousin-ananya", "cousin–cousin"),
        rel("cousin-ananya", "cousin-arjun", "cousin–cousin"),
        rel("cousin-arjun", "cousin-meera", "cousin–cousin"),
        rel("sai", "uncle-ravi", "nephew–uncle"),
        rel("sai", "aunt-lakshmi", "nephew–aunt"),
        rel("uncle-ravi", "aunt-lakshmi", "partners"),
        rel("uncle-ravi", "child-aarav", "parent–child"),
        rel("aunt-lakshmi", "child-aarav", "parent–child"),
        rel("sai", "child-aarav", "cousin–cousin"),
        rel("guardian-padma", "sai", "guardian of",
            "Example of a guardian relationship — a flexible label "
            "the family chooses, equal in importance to any other."),
        rel("thatha", "ammamma", "partners"),
        rel("nanna", "amma", "partners"),
        rel("nanna", "thatha", "child–parent"),
        rel("uncle-ravi", "thatha", "child–parent"),
    ]

    circles = [
        {
            "id": "cousins-corner", "name": "Cousins Corner",
            "purpose": "Cousins and siblings sharing photos, games "
                       "and plans — only if they want to.",
            "created_by": "sai",
            "member_ids": ["sai", "sister", "cousin-ananya",
                           "cousin-arjun", "cousin-meera"],
            "visibility": "members_only", "optional": True,
        },
        {
            "id": "stories-with-grandparents",
            "name": "Stories with Thatha & Ammamma",
            "purpose": "Grandparents' stories, kept for the "
                       "grandchildren they choose.",
            "created_by": "thatha",
            "member_ids": ["thatha", "ammamma", "sai", "sister"],
            "visibility": "members_only", "optional": True,
        },
        {
            "id": "sunday-together", "name": "Sunday Together",
            "purpose": "A relaxed Sunday call or same-moment "
                       "activity across cities, whenever it suits.",
            "created_by": "amma",
            "member_ids": ["amma", "nanna", "sai", "sister",
                           "uncle-ravi", "aunt-lakshmi"],
            "visibility": "family_visible_metadata", "optional": True,
        },
    ]

    def item(iid, owner, kind, title, body, scope, recipients,
             circle_id, purpose, revoked=False):
        return {
            "id": iid, "owner_id": owner, "kind": kind,
            "title": title, "body": body,
            "visibility_scope": scope,
            "approved_recipient_ids": list(recipients),
            "excluded_recipient_ids": [],
            "circle_id": circle_id, "purpose": purpose,
            "revoked": revoked,
            "revoked_at": _now() if revoked else None,
            "created_at": _now(), "fictional_demo": True,
        }

    everyone_else = [m["id"] for m in members]
    items = [
        item("item-sai-private-journal", "sai", "journal",
             "A quiet note to myself (example)",
             "Private journal entry. Only Sai can ever see this.",
             "private", [], None, None),
        item("item-sister-private-draft", "sister", "draft",
             "Words I am still shaping (example)",
             "Private draft. Only its owner can ever see this.",
             "private", [], None, None),
        item("item-thatha-radio-story", "thatha", "story",
             "The old radio on festival mornings (example)",
             "Thatha's story, shared with Sai and his sister.",
             "members", ["sai", "sister"], None,
             "Keep this story for my grandchildren."),
        item("item-cousins-photo-plan", "cousin-ananya", "activity",
             "Same sunset, four cities (example)",
             "Cousins each photograph today's sunset and share "
             "them inside this circle only.",
             "circle",
             ["sai", "sister", "cousin-arjun", "cousin-meera"],
             "cousins-corner",
             "A small shared moment for our circle."),
        item("item-amma-recipe", "amma", "tradition",
             "Amma's festival recipe (example)",
             "A recipe Amma chose to share with the whole family.",
             "family",
             [m for m in everyone_else if m != "amma"], None,
             "So everyone can cook it the same way, in any city."),
        item("item-uncle-tradition", "uncle-ravi", "tradition",
             "How our family welcomes the new year (example)",
             "Uncle's account of a family tradition, shared with "
             "Sai and his sister.",
             "members", ["sai", "sister"], None,
             "Pass the tradition on, in my own words."),
        item("item-revoked-example", "sai", "memory",
             "A memory Sai chose to unshare (example)",
             "This was shared once and then revoked by its owner, "
             "so no one else can see it now.",
             "members", ["cousin-arjun"], None,
             "Shared earlier; since revoked.", revoked=True),
    ]
    assert set(by_id) == {m["id"] for m in members}
    return {"members": by_id, "relationships": relationships,
            "circles": {c["id"]: c for c in circles},
            "items": {i["id"]: i for i in items}}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


_lock = threading.Lock()
_store: dict = _seed()


def reset_family_store() -> None:
    """Restore the fictional seed (used by tests; demo store only)."""
    global _store
    with _lock:
        _store = _seed()


# --- Helpers --------------------------------------------------------------

def _member_or_404(member_id: str) -> dict:
    member = _store["members"].get(member_id)
    if member is None:
        raise FamilyError(404, "That family member was not found.")
    return member


def _circle_or_404(circle_id: str) -> dict:
    circle = _store["circles"].get(circle_id)
    if circle is None:
        raise FamilyError(404, "That circle was not found.")
    return circle


def _validate_recipients(owner_id: str, recipient_ids: list[str]) -> list[str]:
    cleaned: list[str] = []
    for rid in recipient_ids:
        _member_or_404(rid)
        if rid != owner_id and rid not in cleaned:
            cleaned.append(rid)
    return cleaned


def _validate_sharing(owner_id: str, scope: str, recipient_ids: list[str],
                      circle_id: str | None, purpose: str | None):
    """Return (recipients, circle_id, purpose) or raise FamilyError.

    Private items can never carry recipients or a circle; every
    shared scope needs an explicit purpose and, where relevant,
    explicit approved recipients — sharing is always a choice.
    """
    if scope not in VISIBILITY_SCOPES:
        raise FamilyError(
            422, "Visibility must be one of: "
            + ", ".join(VISIBILITY_SCOPES) + ".")
    if scope == "private":
        if recipient_ids or circle_id:
            raise FamilyError(
                422, "A private item has no recipients and no "
                "circle — it is for its owner only. Use the share "
                "action if the owner chooses to share it.")
        return [], None, None
    if not (purpose and purpose.strip()):
        raise FamilyError(
            422, "Please say the purpose of sharing, so recipients "
            "know why this is being shared with them.")
    recipients = _validate_recipients(owner_id, recipient_ids)
    if scope == "members":
        if not recipients:
            raise FamilyError(
                422, "Choose at least one approved recipient, or "
                "keep the item private.")
        return recipients, None, purpose.strip()
    if scope == "circle":
        if not circle_id:
            raise FamilyError(422, "Choose which circle this is for.")
        circle = _circle_or_404(circle_id)
        if owner_id not in circle["member_ids"]:
            raise FamilyError(
                403, "You can only share into a circle you belong to.")
        # Approved recipients may narrow the circle; empty means the
        # whole circle (minus the owner) is approved.
        if recipients:
            outsiders = [r for r in recipients
                         if r not in circle["member_ids"]]
            if outsiders:
                raise FamilyError(
                    422, "Approved recipients for a circle item must "
                    "belong to that circle.")
        else:
            recipients = [m for m in circle["member_ids"]
                          if m != owner_id]
        return recipients, circle_id, purpose.strip()
    # family scope: the whole directory, approved explicitly.
    if not recipients:
        recipients = [m for m in _store["members"] if m != owner_id]
    return recipients, None, purpose.strip()


def can_view(item: dict, viewer_id: str) -> bool:
    """The single visibility rule every read path goes through."""
    if viewer_id == item["owner_id"]:
        return True
    if item["revoked"]:
        return False
    if viewer_id in item["excluded_recipient_ids"]:
        return False
    scope = item["visibility_scope"]
    if scope == "private":
        return False
    if scope == "members":
        return viewer_id in item["approved_recipient_ids"]
    if scope == "circle":
        circle = _store["circles"].get(item["circle_id"] or "")
        return (
            circle is not None
            and viewer_id in circle["member_ids"]
            and viewer_id in item["approved_recipient_ids"]
        )
    if scope == "family":
        return viewer_id in _store["members"]
    return False


# --- Members & relationships ----------------------------------------------

def overview() -> dict:
    with _lock:
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "principle": PRINCIPLE, "equal_importance": True,
            "member_count": len(_store["members"]),
            "circle_count": len(_store["circles"]),
            "capability_count": len(CAPABILITIES),
            "visibility_scopes": list(VISIBILITY_SCOPES),
            "circles_are_optional": True,
            "private_items_visible_to_others": False,
        }


def list_members() -> list[dict]:
    """The family directory. Order is the seed/creation order and
    carries no importance — everyone listed matters equally."""
    with _lock:
        return copy.deepcopy(list(_store["members"].values()))


def get_member(member_id: str) -> dict:
    with _lock:
        return copy.deepcopy(_member_or_404(member_id))


def create_member(payload: MemberCreate) -> dict:
    with _lock:
        if payload.language_code not in LANGUAGE_NAMES:
            raise FamilyError(
                422, "That language is not supported yet. Choose "
                "one of: " + ", ".join(LANGUAGE_NAMES) + ".")
        slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")
        member_id = slug or f"member-{uuid4().hex[:8]}"
        if member_id in _store["members"]:
            member_id = f"{member_id}-{uuid4().hex[:6]}"
        member = _member(
            member_id, payload.name.strip(), payload.relation.strip(),
            payload.relation_group.strip() or "family",
            payload.city.strip(), payload.language_code,
            [i.strip() for i in payload.interests if i.strip()])
        _store["members"][member_id] = member
        return copy.deepcopy(member)


def list_relationships(member_id: str | None = None) -> list[dict]:
    with _lock:
        if member_id is not None:
            _member_or_404(member_id)
        rels = _store["relationships"]
        if member_id is not None:
            rels = [r for r in rels
                    if member_id in (r["from_member_id"],
                                     r["to_member_id"])]
        return copy.deepcopy(rels)


def create_relationship(payload: RelationshipCreate) -> dict:
    with _lock:
        _member_or_404(payload.from_member_id)
        _member_or_404(payload.to_member_id)
        if payload.from_member_id == payload.to_member_id:
            raise FamilyError(
                422, "A relationship needs two different members.")
        for rel in _store["relationships"]:
            if (rel["from_member_id"] == payload.from_member_id
                    and rel["to_member_id"] == payload.to_member_id
                    and rel["label"] == payload.label.strip()):
                return copy.deepcopy(rel)
        rel = {
            "id": f"rel-{uuid4().hex[:10]}",
            "from_member_id": payload.from_member_id,
            "to_member_id": payload.to_member_id,
            "label": payload.label.strip(), "note": payload.note,
        }
        _store["relationships"].append(rel)
        return copy.deepcopy(rel)


# --- Circles (optional, independent visibility) ----------------------------

def _circle_visible_to(circle: dict, viewer_id: str | None) -> bool:
    if viewer_id is None:
        return True  # demo directory listing; items stay protected
    if viewer_id in circle["member_ids"]:
        return True
    return circle["visibility"] == "family_visible_metadata"


def list_circles(viewer_id: str | None = None) -> list[dict]:
    with _lock:
        if viewer_id is not None:
            _member_or_404(viewer_id)
        return copy.deepcopy([
            c for c in _store["circles"].values()
            if _circle_visible_to(c, viewer_id)])


def get_circle(circle_id: str, viewer_id: str | None = None) -> dict:
    with _lock:
        if viewer_id is not None:
            _member_or_404(viewer_id)
        circle = _circle_or_404(circle_id)
        if not _circle_visible_to(circle, viewer_id):
            # Members-only circles do not reveal their existence.
            raise FamilyError(404, "That circle was not found.")
        result = copy.deepcopy(circle)
        if viewer_id is not None and viewer_id in circle["member_ids"]:
            result["items"] = copy.deepcopy([
                i for i in _store["items"].values()
                if i["circle_id"] == circle_id and can_view(i, viewer_id)])
        else:
            result["items"] = []
        return result


def create_circle(payload: CircleCreate) -> dict:
    with _lock:
        _member_or_404(payload.created_by)
        if payload.visibility not in CIRCLE_VISIBILITIES:
            raise FamilyError(
                422, "Circle visibility must be one of: "
                + ", ".join(CIRCLE_VISIBILITIES) + ".")
        member_ids: list[str] = []
        for mid in [payload.created_by, *payload.member_ids]:
            _member_or_404(mid)
            if mid not in member_ids:
                member_ids.append(mid)
        slug = re.sub(r"[^a-z0-9]+", "-",
                      payload.name.lower()).strip("-")
        circle_id = slug or f"circle-{uuid4().hex[:8]}"
        if circle_id in _store["circles"]:
            circle_id = f"{circle_id}-{uuid4().hex[:6]}"
        circle = {
            "id": circle_id, "name": payload.name.strip(),
            "purpose": payload.purpose.strip(),
            "created_by": payload.created_by,
            "member_ids": member_ids,
            "visibility": payload.visibility, "optional": True,
        }
        _store["circles"][circle_id] = circle
        return copy.deepcopy(circle)


def add_circle_member(circle_id: str, payload: CircleMemberAdd) -> dict:
    with _lock:
        circle = _circle_or_404(circle_id)
        _member_or_404(payload.member_id)
        _member_or_404(payload.added_by)
        if payload.added_by not in circle["member_ids"]:
            raise FamilyError(
                403, "Only a member of this circle can add someone.")
        if payload.member_id not in circle["member_ids"]:
            circle["member_ids"].append(payload.member_id)
        return copy.deepcopy(circle)


# --- Items: personal vs shared ---------------------------------------------

def list_items(viewer_id: str, context: str | None = None) -> list[dict]:
    """Items visible to the viewer. ``context=personal`` returns only
    the viewer's own private items; ``context=shared`` returns only
    shared items visible to them (their own shared items included,
    other people's private items never)."""
    with _lock:
        _member_or_404(viewer_id)
        if context not in (None, "personal", "shared"):
            raise FamilyError(
                422, "Context must be 'personal' or 'shared'.")
        visible = [i for i in _store["items"].values()
                   if can_view(i, viewer_id)]
        if context == "personal":
            visible = [i for i in visible
                       if i["owner_id"] == viewer_id
                       and i["visibility_scope"] == "private"]
        elif context == "shared":
            visible = [i for i in visible
                       if i["visibility_scope"] != "private"
                       and not (i["revoked"]
                                and i["owner_id"] != viewer_id)]
        return copy.deepcopy(visible)


def get_item(item_id: str, viewer_id: str) -> dict:
    with _lock:
        _member_or_404(viewer_id)
        item = _store["items"].get(item_id)
        if item is None or not can_view(item, viewer_id):
            # Identical answer for missing and not-visible items, so
            # private items never reveal that they exist.
            raise FamilyError(404, "That item was not found.")
        return copy.deepcopy(item)


def create_item(payload: ItemCreate) -> dict:
    with _lock:
        _member_or_404(payload.owner_id)
        recipients, circle_id, purpose = _validate_sharing(
            payload.owner_id, payload.visibility_scope,
            payload.approved_recipient_ids, payload.circle_id,
            payload.purpose)
        item = {
            "id": f"item-{uuid4().hex[:12]}",
            "owner_id": payload.owner_id,
            "kind": payload.kind.strip(),
            "title": payload.title.strip(), "body": payload.body,
            "visibility_scope": payload.visibility_scope,
            "approved_recipient_ids": recipients,
            "excluded_recipient_ids": [],
            "circle_id": circle_id, "purpose": purpose,
            "revoked": False, "revoked_at": None,
            "created_at": _now(), "fictional_demo": True,
        }
        _store["items"][item["id"]] = item
        return copy.deepcopy(item)


def _owned_item(item_id: str, owner_id: str) -> dict:
    _member_or_404(owner_id)
    item = _store["items"].get(item_id)
    if item is None:
        raise FamilyError(404, "That item was not found.")
    if item["owner_id"] != owner_id:
        raise FamilyError(
            403, "Only the owner can change how this item is shared.")
    return item


def share_item(item_id: str, payload: ItemShare) -> dict:
    """The owner's explicit choice to share (or re-share) an item.
    This is the only way a private item ever becomes visible."""
    with _lock:
        item = _owned_item(item_id, payload.owner_id)
        if payload.visibility_scope == "private":
            raise FamilyError(
                422, "To make an item private again, revoke its "
                "sharing instead.")
        recipients, circle_id, purpose = _validate_sharing(
            payload.owner_id, payload.visibility_scope,
            payload.approved_recipient_ids, payload.circle_id,
            payload.purpose)
        item.update({
            "visibility_scope": payload.visibility_scope,
            "approved_recipient_ids": recipients,
            "excluded_recipient_ids": [],
            "circle_id": circle_id, "purpose": purpose,
            "revoked": False, "revoked_at": None,
        })
        return copy.deepcopy(item)


def revoke_item(item_id: str, payload: ItemRevoke) -> dict:
    """Revoke sharing for everyone, or for one recipient. Takes
    effect immediately; the owner keeps their own item."""
    with _lock:
        item = _owned_item(item_id, payload.owner_id)
        if payload.recipient_id is None:
            item["revoked"] = True
            item["revoked_at"] = _now()
        else:
            _member_or_404(payload.recipient_id)
            if payload.recipient_id in item["approved_recipient_ids"]:
                item["approved_recipient_ids"].remove(
                    payload.recipient_id)
            if payload.recipient_id not in item["excluded_recipient_ids"]:
                item["excluded_recipient_ids"].append(
                    payload.recipient_id)
        return copy.deepcopy(item)


def member_context(member_id: str) -> dict:
    """Personal and shared context, kept strictly separate.

    Personal context holds only this member's own private items.
    Shared context holds shared items visible to them and their
    circles. No other member's private item can appear in either.
    """
    with _lock:
        member = _member_or_404(member_id)
        items = list(_store["items"].values())
        personal = [i for i in items
                    if i["owner_id"] == member_id
                    and i["visibility_scope"] == "private"]
        shared_with_me = [i for i in items
                          if i["owner_id"] != member_id
                          and can_view(i, member_id)]
        shared_by_me = [i for i in items
                        if i["owner_id"] == member_id
                        and i["visibility_scope"] != "private"]
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "principle": PRINCIPLE,
            "member": copy.deepcopy(member),
            "personal_context": {
                "owner_id": member_id,
                "private_items": copy.deepcopy(personal),
                "note": "Personal context is for this member only; "
                        "it is never shown to other members or "
                        "circles.",
            },
            "shared_context": {
                "items_shared_with_me": copy.deepcopy(shared_with_me),
                "items_i_shared": copy.deepcopy(shared_by_me),
                "my_circles": copy.deepcopy([
                    c for c in _store["circles"].values()
                    if member_id in c["member_ids"]]),
                "note": "Shared context contains only items their "
                        "owners approved for this member, directly, "
                        "through a circle, or family-wide.",
            },
        }


# --- Capabilities & companion suggestions ----------------------------------

def list_capabilities() -> list[dict]:
    return copy.deepcopy(CAPABILITIES)


def companion_suggestions(member_id: str = "sai") -> dict:
    """Relationship-aware invitations, offered as equals.

    Suggestions name kinds of connection (cousin–cousin, siblings'
    childhood, grandchild–grandparent story, uncle's tradition, a
    multi-city activity) without ordering people by importance and
    without any pressure: skipping every one of them is completely
    fine, and the user's own idea is always just as welcome.
    """
    with _lock:
        viewer = _member_or_404(member_id)
        members = list(_store["members"].values())
        others = [m for m in members if m["id"] != member_id]

        def group(name):
            return [m for m in others if m["relation_group"] == name]

        def names(group_members):
            return [m["name"] for m in group_members]

        def ids(group_members):
            return [m["id"] for m in group_members]

        suggestions = []

        cousins = group("cousin")
        # A cousin viewing also gets a cousin–cousin invitation,
        # naming the other cousins and siblings as equals.
        if viewer["relation_group"] == "cousin":
            cousins = cousins + group("sibling") + (
                [m for m in others if m["relation_group"] == "self"])
        if cousins:
            suggestions.append({
                "id": "cousin-cousin-moment",
                "kind": "cousin_cousin",
                "title": "A small moment with your cousins",
                "invitation": (
                    "If you would like, swap a photo or a favourite "
                    "song with " + ", ".join(names(cousins)) +
                    " — one of them, all of them, or none; each "
                    "choice is equally fine."),
                "member_ids": ids(cousins),
                "relationship_label": "cousin–cousin",
                "capability_id": "same_moment",
                "scope_options": ["members", "circle"],
            })

        siblings = group("sibling")
        if viewer["relation_group"] == "sibling":
            siblings = siblings + [
                m for m in others if m["relation_group"] == "self"]
        if siblings:
            suggestions.append({
                "id": "siblings-childhood-memory",
                "kind": "siblings_childhood",
                "title": "A childhood memory with your sibling",
                "invitation": (
                    "If a childhood moment comes to mind, you could "
                    "share it with " + ", ".join(names(siblings)) +
                    " and hear how they remember it."),
                "member_ids": ids(siblings),
                "relationship_label": "siblings",
                "capability_id": "time_capsule",
                "scope_options": ["private", "members"],
            })

        grandparents = group("grandparent")
        grandchildren = [
            m for m in others
            if m["relation_group"] in ("self", "sibling", "cousin")]
        story_people = grandparents or (
            grandchildren
            if viewer["relation_group"] == "grandparent" else [])
        if story_people:
            suggestions.append({
                "id": "grandchild-grandparent-story",
                "kind": "grandchild_grandparent_story",
                "title": "One story across generations",
                "invitation": (
                    "Whenever it feels right, one gentle question "
                    "for " + ", ".join(names(story_people)) +
                    " could keep a story safe for the family — "
                    "only with their consent, and only the parts "
                    "they choose to share."),
                "member_ids": ids(story_people),
                "relationship_label": "grandchild–grandparent",
                "capability_id": "one_question",
                "scope_options": ["members", "circle"],
            })

        uncles = group("uncle")
        if uncles:
            suggestions.append({
                "id": "uncle-tradition",
                "kind": "uncle_tradition",
                "title": "A tradition in your uncle's words",
                "invitation": (
                    "If you are curious, " +
                    ", ".join(names(uncles)) +
                    " could share how a family tradition began, in "
                    "their own words and language."),
                "member_ids": ids(uncles),
                "relationship_label": "nephew/niece–uncle",
                "capability_id": "time_capsule",
                "scope_options": ["members", "circle", "family"],
            })

        cities = sorted({m["city"] for m in members if m["city"]})
        if len(cities) > 1:
            suggestions.append({
                "id": "multi-city-activity",
                "kind": "multi_city_activity",
                "title": "The same small thing, in every city",
                "invitation": (
                    "Family is in " + ", ".join(cities) +
                    " just now. The same recipe, song or evening "
                    "walk in each city could be a gentle way to "
                    "feel together — join from anywhere, or simply "
                    "enjoy hearing about it later."),
                "member_ids": ids(others),
                "relationship_label": "whole family, many cities",
                "capability_id": "same_moment",
                "scope_options": ["circle", "family"],
                "cities": cities,
            })

        # Alphabetical by kind: a neutral order that implies no
        # importance. Every suggestion is optional.
        suggestions.sort(key=lambda s: s["kind"])
        for suggestion in suggestions:
            suggestion["optional"] = True
            suggestion["choice_note"] = (
                "Only if you would like — skipping is completely "
                "fine, and your own idea is just as welcome.")
        return {
            "demo": True, "demo_note": DEMO_NOTE,
            "principle": PRINCIPLE, "equal_importance": True,
            "for_member_id": member_id,
            "order_note": "Suggestions are listed alphabetically by "
                          "kind; the order carries no importance.",
            "suggestions": suggestions,
        }
