"""Final experience layer: distance-aware connection, family storytelling,
Trust & Privacy Centre (export/delete), and user-controlled proactive Anvi.

Honesty rules:
- Distance/availability uses ONLY what a member explicitly shares; nobody
  is monitored, no presence/location is inferred.
- Stories quote original memories verbatim and label the arranged
  narrative as AI-arranged; no facts are invented (deterministic
  composition from authorised memories only, no provider call).
- Proactive suggestions are opt-in, capped, quiet-hours aware and
  dismissible; nothing is ever sent automatically.
- Export contains only data the member may access; deletion requires
  explicit confirmation and never deletes other members' data.
"""
import json, os, uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from app.services import p0, personalisation as pers

STORY_KINDS = {"story", "letter", "memory_book"}
CONTACT_PREFS = {"voice", "text", "either"}
PROACTIVE_CATS = {"reminders", "milestones", "family_activity", "suggestions"}

def _init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS distance_profiles(
      member_id TEXT PRIMARY KEY,family_id TEXT NOT NULL,
      timezone TEXT DEFAULT 'Asia/Kolkata',home_timezone TEXT DEFAULT '',
      availability TEXT DEFAULT '',preferred_contact TEXT DEFAULT 'either',
      share_availability INTEGER DEFAULT 0,updated_at TEXT);
    CREATE TABLE IF NOT EXISTS family_stories(
      id TEXT PRIMARY KEY,family_id TEXT NOT NULL,author_id TEXT NOT NULL,
      kind TEXT NOT NULL,title TEXT NOT NULL,visibility TEXT DEFAULT 'private',
      memory_ids TEXT DEFAULT '[]',originals TEXT DEFAULT '[]',
      narrative TEXT DEFAULT '',created_at TEXT NOT NULL,deleted_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_stories_family ON family_stories(family_id,deleted_at);
    CREATE TABLE IF NOT EXISTS proactive_prefs(
      member_id TEXT PRIMARY KEY,enabled INTEGER DEFAULT 0,
      categories TEXT DEFAULT 'reminders,milestones',
      quiet_start INTEGER DEFAULT 22,quiet_end INTEGER DEFAULT 7,
      max_per_day INTEGER DEFAULT 3,updated_at TEXT);
    CREATE TABLE IF NOT EXISTS proactive_dismissals(
      member_id TEXT NOT NULL,suggestion_id TEXT NOT NULL,
      dismissed_at TEXT NOT NULL,PRIMARY KEY(member_id,suggestion_id));
    """); c.commit()

def _tz(name):
    try:
        return ZoneInfo((name or "").strip())
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise p0.P0Error(422, "Please check",
            "That time zone is not recognised. Use a name like Asia/Kolkata or America/New_York.",
            retry=False)

def _err422(msg):
    return p0.P0Error(422, "Please check", msg, retry=False)

# --- 1. Distance-aware connection ----------------------------------------
def set_distance(member, timezone_name="", home_timezone="", availability="",
                 preferred_contact="either", share_availability=False):
    tz = (timezone_name or "Asia/Kolkata").strip(); _tz(tz)
    home = (home_timezone or "").strip()
    if home: _tz(home)
    pref = (preferred_contact or "either").strip().lower()
    if pref not in CONTACT_PREFS:
        raise _err422("Preferred contact must be voice, text or either.")
    c = p0.connect(); _init(c)
    c.execute("INSERT INTO distance_profiles VALUES(?,?,?,?,?,?,?,?) "
              "ON CONFLICT(member_id) DO UPDATE SET timezone=excluded.timezone,"
              "home_timezone=excluded.home_timezone,availability=excluded.availability,"
              "preferred_contact=excluded.preferred_contact,"
              "share_availability=excluded.share_availability,updated_at=excluded.updated_at",
              (member["id"], member["family_id"], tz, home,
               (availability or "")[:200], pref,
               1 if share_availability else 0, p0._iso())); c.commit()
    pers.audit(member, "distance_profile_updated", "distance", tz)
    return get_distance(member)

def _profile(c, member_id):
    r = c.execute("SELECT * FROM distance_profiles WHERE member_id=?",
                  (member_id,)).fetchone()
    return dict(r) if r else None

def get_distance(member):
    c = p0.connect(); _init(c)
    p = _profile(c, member["id"])
    return {"profile": p,
            "note": "Only what you choose to share is used. Anvi never monitors "
                    "your location or online status."}

def _local_hour(tz_name, now):
    return now.astimezone(_tz(tz_name)).hour

def distance_suggestions(member, now=None):
    """Meaningful connection suggestions from explicitly shared info."""
    now = now or datetime.now(timezone.utc)
    c = p0.connect(); _init(c)
    mine = _profile(c, member["id"])
    out = []
    if not mine:
        return {"suggestions": [], "profile_set": False, "auto_send": False,
                "note": "Add your time zone and availability to get distance-aware suggestions."}
    my_hour = _local_hour(mine["timezone"], now)
    members = {r["id"]: r for r in c.execute(
        "SELECT * FROM members WHERE family_id=?", (member["family_id"],))}
    for mid, m in members.items():
        if mid == member["id"]:
            continue
        p = _profile(c, mid)
        if not p or not p["share_availability"]:
            continue  # never use unshared info
        their_hour = _local_hour(p["timezone"], now)
        quiet = their_hour >= 22 or their_hour < 7
        pref = p["preferred_contact"]
        if quiet:
            text = (f"It is night for {m['name']} ({their_hour:02d}:00 there). "
                    f"A {pref if pref != 'either' else 'voice'} note they can hear "
                    "in the morning may mean more than a call now.")
            kind = "async_note"
        else:
            text = (f"{m['name']} is likely awake ({their_hour:02d}:00 there, "
                    f"{my_hour:02d}:00 for you)"
                    + (f"; they shared: {p['availability']}" if p["availability"] else "")
                    + f". A short {pref if pref != 'either' else 'voice or text'} "
                      "message could brighten their day.")
            kind = "reach_out"
        out.append({"id": f"distance_{mid}", "member_id": mid, "member_name": m["name"],
                    "kind": kind, "suggestion": text,
                    "their_local_hour": their_hour, "my_local_hour": my_hour,
                    "requires_confirmation": True})
    # Homecoming countdown from the family calendar, if any.
    try:
        from app.services import calendar as cal
        for e in cal.upcoming(member, within_days=90)["upcoming"]:
            if e["kind"] == "homecoming":
                out.append({"id": "homecoming_" + e["id"], "kind": "homecoming",
                            "suggestion": f"🏠 {e['title']} — "
                                          f"{'today' if e['days_until'] == 0 else 'in ' + str(e['days_until']) + ' days'}. "
                                          "A small countdown wish could keep everyone close.",
                            "days_until": e["days_until"],
                            "requires_confirmation": True})
    except Exception:
        pass
    return {"suggestions": out, "profile_set": True, "auto_send": False,
            "note": "Suggestions use only time zones and availability members chose "
                    "to share. Nothing is sent without your confirmation."}

# --- 2. Family storytelling ------------------------------------------------
def _authorised_memories(member, memory_ids):
    from app.services import family_ai
    viewable = {m["id"]: m for m in family_ai.list_memories(member)["memories"]}
    chosen = []
    for mid in (memory_ids or [])[:50]:
        if mid not in viewable:
            raise p0.P0Error(404, "Not found",
                "One of those memories is not available to you.", retry=False)
        chosen.append(viewable[mid])
    return chosen

def create_story(member, kind="story", title="", memory_ids=None,
                 visibility="private"):
    kind = (kind or "story").strip().lower()
    if kind not in STORY_KINDS:
        raise _err422("Choose story, letter or memory_book.")
    if visibility not in ("private", "family"):
        raise _err422("Visibility must be private or family.")
    title = (title or "").strip()[:160]
    if not title:
        raise _err422("Please give it a title.")
    mems = _authorised_memories(member, memory_ids)
    if not mems:
        raise _err422("Choose at least one authorised family memory.")
    originals = []
    for m in mems:
        src = m.get("source") or {}
        originals.append({"memory_id": m["id"], "title": m["title"],
                          "category": m.get("category"), "occurred_on": m.get("occurred_on"),
                          "description": m.get("description") or "",
                          "sender": src.get("sender"), "recipient": src.get("recipient"),
                          "excerpt": src.get("excerpt") or "",
                          "created_at": src.get("created_at") or m["created_at"],
                          "has_audio": bool(src.get("has_audio"))})
    # Deterministic arrangement of ONLY the originals above. The narrative
    # adds connective framing, never new facts, and is labelled as such.
    lines = []
    if kind == "letter":
        lines.append("Dear family,")
    for o in originals:
        when = o["occurred_on"] or (o["created_at"] or "")[:10]
        head = o["title"] or "A family moment"
        lines.append(f"{head} ({when})" + (f" — {o['description']}" if o["description"] else ""))
        if o["excerpt"]:
            lines.append(f"“{o['excerpt']}”" +
                         (f" — {o['sender']}" if o["sender"] else ""))
    if kind == "letter":
        lines.append("With love, always.")
    narrative = "\n\n".join(lines)
    sid = uuid.uuid4().hex
    c = p0.connect(); _init(c)
    c.execute("INSERT INTO family_stories VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
              (sid, member["family_id"], member["id"], kind, title, visibility,
               json.dumps([m["id"] for m in mems]), json.dumps(originals),
               narrative, p0._iso())); c.commit()
    pers.audit(member, "story_created", "family_story", kind)
    return get_story(member, sid)

def _story_dict(r, member):
    return {"id": r["id"], "kind": r["kind"], "title": r["title"],
            "visibility": r["visibility"], "author_id": r["author_id"],
            "is_author": r["author_id"] == member["id"],
            "created_at": r["created_at"],
            "original_memories": json.loads(r["originals"] or "[]"),
            "originals_label": "Original family memories, quoted as saved.",
            "narrative": r["narrative"],
            "narrative_label": "AI-arranged from the originals above — "
                               "no details were added or invented."}

def _story_row(c, member, sid):
    r = c.execute("SELECT * FROM family_stories WHERE id=? AND family_id=? "
                  "AND deleted_at IS NULL", (sid, member["family_id"])).fetchone()
    if not r or (r["author_id"] != member["id"] and r["visibility"] != "family"):
        raise p0.P0Error(404, "Not found", "That story was not found.", retry=False)
    return r

def list_stories(member):
    c = p0.connect(); _init(c)
    rows = c.execute("SELECT * FROM family_stories WHERE family_id=? "
                     "AND deleted_at IS NULL AND (author_id=? OR visibility='family') "
                     "ORDER BY created_at DESC", (member["family_id"], member["id"]))
    return {"stories": [_story_dict(r, member) for r in rows]}

def get_story(member, sid):
    c = p0.connect(); _init(c)
    return _story_dict(_story_row(c, member, sid), member)

def delete_story(member, sid):
    c = p0.connect(); _init(c); r = _story_row(c, member, sid)
    if r["author_id"] != member["id"]:
        raise p0.P0Error(403, "Author only", "Only the author can delete this.", retry=False)
    c.execute("UPDATE family_stories SET deleted_at=? WHERE id=?", (p0._iso(), sid))
    c.commit(); pers.audit(member, "story_deleted", "family_story", sid)
    return {"deleted": True, "id": sid}

# --- 3. Trust & Privacy Centre ---------------------------------------------
def _count(c, sql, args):
    try:
        r = c.execute(sql, args).fetchone()
        return int(list(dict(r).values())[0]) if r else 0
    except Exception:
        return 0

def trust_centre(member):
    c = p0.connect(); _init(c)
    from app.services import notifications
    voice = []
    try:
        from app.services import voice_profile
        voice = [{"name": v["name"], "status": v["status"],
                  "consent_at": v["consent_at"]} for v in voice_profile.list_mine(member)]
    except Exception:
        voice = []
    return {
        "personalisation_enabled": pers.is_enabled(member),
        "personal_memories": _count(c, "SELECT COUNT(*) n FROM personal_memories "
            "WHERE owner_id=? AND deleted_at IS NULL", (member["id"],)),
        "approved_memories": _count(c, "SELECT COUNT(*) n FROM personal_memories "
            "WHERE owner_id=? AND status='approved' AND deleted_at IS NULL", (member["id"],)),
        "family_memories_saved_by_me": _count(c, "SELECT COUNT(*) n FROM family_memories "
            "WHERE owner_id=? AND deleted_at IS NULL", (member["id"],)),
        "messages_with_me": _count(c, "SELECT COUNT(*) n FROM messages "
            "WHERE family_id=? AND (sender_id=? OR recipient_id=?)",
            (member["family_id"], member["id"], member["id"])),
        "stories_by_me": _count(c, "SELECT COUNT(*) n FROM family_stories "
            "WHERE author_id=? AND deleted_at IS NULL", (member["id"],)),
        "voice_profiles": voice,
        "notification_preferences": notifications.get_prefs(member)["preferences"],
        "distance_profile_shared": bool((_profile(c, member["id"]) or {})
                                        .get("share_availability")),
        "storage": {"database": "postgresql" if os.environ.get("DATABASE_URL") else "sqlite",
                    "media": "s3" if os.environ.get("ANVAYA_S3_BUCKET") else "local",
                    "production_safe": bool(os.environ.get("DATABASE_URL")
                                            and os.environ.get("ANVAYA_S3_BUCKET")),
                    "note": "Local/SQLite storage on free hosting is temporary "
                            "and can reset on restart."},
        "anvi_can_access": [
            "Memories you approved for personalisation",
            "Family memories and messages you are part of, when you ask",
            "Time zone/availability only if you choose to share them"],
        "anvi_cannot_access": [
            "Other members' private memories or conversations",
            "Your location or online status (never monitored)",
            "Sensitive details like passwords or bank information (never stored)",
            "Your voice for cloning without your explicit consent"],
        "controls": ["Export my data", "Delete my personal memories",
                     "Delete all Anvi chats", "Turn personalisation off",
                     "Revoke voice consent", "Notification preferences"],
    }

def export_data(member):
    """Everything the member may access, as one JSON document."""
    c = p0.connect(); _init(c)
    msgs = []
    for r in c.execute("SELECT * FROM messages WHERE family_id=? "
                       "AND (sender_id=? OR recipient_id=?) ORDER BY created_at",
                       (member["family_id"], member["id"], member["id"])):
        d = p0.msg_dict(r)
        d.pop("audio_url", None)
        d["audio_note"] = ("Voice audio stays in Anvaya; play it in the app."
                           if d["has_audio"] else None)
        msgs.append(d)
    from app.services import family_ai
    chats = []
    try:
        for r in c.execute("SELECT * FROM ai_conversations WHERE owner_id=? "
                           "ORDER BY created_at", (member["id"],)):
            chats.append({"title": r["title"], "created_at": r["created_at"],
                          "messages": [{"role": m["role"], "content": m["content"],
                                        "created_at": m["created_at"]}
                                       for m in c.execute(
                                           "SELECT * FROM ai_messages WHERE conversation_id=? "
                                           "ORDER BY created_at", (r["id"],))]})
    except Exception:
        chats = []
    data = {"exported_at": p0._iso(),
            "member": {"name": member["name"], "relationship": member["relationship"],
                       "language_code": member["language_code"]},
            "personal_memories": pers.list_mine(member),
            "personalisation_enabled": pers.is_enabled(member),
            "distance_profile": _profile(c, member["id"]),
            "messages": msgs,
            "family_memories_i_can_see": family_ai.list_memories(member)["memories"],
            "stories": list_stories(member)["stories"],
            "anvi_chats": chats,
            "audit_history": pers.audit_history(member, 500)["events"],
            "note": "Only data you may access is included. Other members' "
                    "private data, passwords and API keys are never exported."}
    pers.audit(member, "data_exported", "trust_centre", "")
    return data

def delete_my_data(member, scope="personal", confirm=False):
    if not confirm:
        raise p0.P0Error(403, "Confirmation needed",
            "Please confirm deletion. This cannot be undone.", retry=False)
    scope = (scope or "personal").strip().lower()
    if scope not in ("personal", "chats", "all_personal"):
        raise _err422("Scope must be personal, chats or all_personal.")
    result = {"scope": scope}
    if scope in ("personal", "all_personal"):
        result["personal_memories_deleted"] = pers.delete_all(member)["deleted"]
        c = p0.connect(); _init(c)
        c.execute("DELETE FROM action_events WHERE member_id=?", (member["id"],))
        c.execute("DELETE FROM distance_profiles WHERE member_id=?", (member["id"],))
        c.execute("DELETE FROM proactive_dismissals WHERE member_id=?", (member["id"],))
        c.commit()
    if scope in ("chats", "all_personal"):
        c = p0.connect()
        try:
            ids = [r["id"] for r in c.execute(
                "SELECT id FROM ai_conversations WHERE owner_id=?", (member["id"],))]
            for cid in ids:
                c.execute("DELETE FROM ai_messages WHERE conversation_id=?", (cid,))
            c.execute("DELETE FROM ai_conversations WHERE owner_id=?", (member["id"],))
            c.commit(); result["chats_deleted"] = len(ids)
        except Exception:
            result["chats_deleted"] = 0
    pers.audit(member, "data_deleted", "trust_centre", scope)
    result["note"] = ("Family messages and shared memories other members rely on "
                      "were not deleted; delete those individually as their owner.")
    return result

# --- 4. Proactive Anvi (opt-in, capped, quiet hours) -----------------------
def _proactive_row(c, member_id):
    r = c.execute("SELECT * FROM proactive_prefs WHERE member_id=?",
                  (member_id,)).fetchone()
    if not r:
        return {"enabled": False, "categories": ["reminders", "milestones"],
                "quiet_start": 22, "quiet_end": 7, "max_per_day": 3}
    return {"enabled": bool(r["enabled"]),
            "categories": [x for x in (r["categories"] or "").split(",") if x],
            "quiet_start": r["quiet_start"], "quiet_end": r["quiet_end"],
            "max_per_day": r["max_per_day"]}

def get_proactive(member):
    c = p0.connect(); _init(c)
    return {"proactive": _proactive_row(c, member["id"]),
            "note": "Proactive Anvi is off unless you turn it on. Suggestions "
                    "appear here only — nothing is sent automatically."}

def set_proactive(member, enabled=None, categories=None, quiet_start=None,
                  quiet_end=None, max_per_day=None):
    c = p0.connect(); _init(c); cur = _proactive_row(c, member["id"])
    if enabled is not None: cur["enabled"] = bool(enabled)
    if categories is not None:
        cats = [str(x).strip().lower() for x in categories]
        if any(x not in PROACTIVE_CATS for x in cats):
            raise _err422("Unknown proactive category.")
        cur["categories"] = cats
    for key, val in (("quiet_start", quiet_start), ("quiet_end", quiet_end)):
        if val is not None:
            if not (0 <= int(val) <= 23):
                raise _err422("Quiet hours must be hours of the day (0–23).")
            cur[key] = int(val)
    if max_per_day is not None:
        cur["max_per_day"] = max(1, min(int(max_per_day), 10))
    c.execute("INSERT INTO proactive_prefs VALUES(?,?,?,?,?,?,?) "
              "ON CONFLICT(member_id) DO UPDATE SET enabled=excluded.enabled,"
              "categories=excluded.categories,quiet_start=excluded.quiet_start,"
              "quiet_end=excluded.quiet_end,max_per_day=excluded.max_per_day,"
              "updated_at=excluded.updated_at",
              (member["id"], 1 if cur["enabled"] else 0, ",".join(cur["categories"]),
               cur["quiet_start"], cur["quiet_end"], cur["max_per_day"], p0._iso()))
    c.commit()
    pers.audit(member, "proactive_updated", "proactive",
               "on" if cur["enabled"] else "off")
    return get_proactive(member)

def _in_quiet(hour, start, end):
    return hour >= start or hour < end if start > end else start <= hour < end

def proactive_suggestions(member, now=None):
    now = now or datetime.now(timezone.utc)
    prefs = get_proactive(member)["proactive"]
    if not prefs["enabled"]:
        return {"suggestions": [], "enabled": False, "auto_send": False,
                "note": "Proactive Anvi is off. Turn it on in the Trust Centre."}
    c = p0.connect(); _init(c)
    profile = _profile(c, member["id"])
    tz_name = (profile or {}).get("timezone") or "Asia/Kolkata"
    hour = _local_hour(tz_name, now)
    if _in_quiet(hour, prefs["quiet_start"], prefs["quiet_end"]):
        return {"suggestions": [], "enabled": True, "quiet_hours": True,
                "auto_send": False,
                "note": "Quiet hours — Anvi will not interrupt you now."}
    dismissed = {r["suggestion_id"] for r in c.execute(
        "SELECT suggestion_id FROM proactive_dismissals WHERE member_id=?",
        (member["id"],))}
    out = []
    cats = set(prefs["categories"])
    if "reminders" in cats:
        for r in pers.reminders(member, within_days=14)["reminders"]:
            if r.get("parseable"):
                out.append({"id": "reminder_" + r["memory_id"] + "_" + str(r["occurrence"]),
                            "category": "reminders", "title": r["title"],
                            "reason": "From a date you approved.",
                            "requires_confirmation": True})
    if "milestones" in cats:
        try:
            from app.services import calendar as cal
            for e in cal.upcoming(member, within_days=14)["upcoming"]:
                if e["kind"] in ("birthday", "anniversary", "homecoming", "festival"):
                    out.append({"id": "milestone_" + e["id"] + "_" + str(e["next_occurrence"]),
                                "category": "milestones",
                                "title": f"{e['title']} — {'today' if e['days_until'] == 0 else 'in ' + str(e['days_until']) + ' days'}",
                                "reason": "A family milestone on your calendar.",
                                "requires_confirmation": True})
        except Exception:
            pass
    if "family_activity" in cats:
        unread = _count(c, "SELECT COUNT(*) n FROM messages WHERE family_id=? "
                           "AND recipient_id=? AND read_at IS NULL",
                        (member["family_id"], member["id"]))
        if unread:
            out.append({"id": "unread_messages", "category": "family_activity",
                        "title": f"{unread} unread family message(s) waiting",
                        "reason": "From your real family inbox.",
                        "requires_confirmation": True})
    if "suggestions" in cats and pers.is_enabled(member):
        for s in pers.suggestions(member)["suggestions"]:
            out.append({"id": "pers_" + s["id"], "category": "suggestions",
                        "title": s["title"], "reason": s["reason"],
                        "requires_confirmation": True})
    out = [s for s in out if s["id"] not in dismissed][:prefs["max_per_day"]]
    return {"suggestions": out, "enabled": True, "quiet_hours": False,
            "auto_send": False,
            "note": "Gentle suggestions only. Dismiss any you do not want; "
                    "nothing is sent without your confirmation."}

def dismiss_proactive(member, suggestion_id):
    sid = (suggestion_id or "").strip()[:160]
    if not sid:
        raise _err422("Which suggestion should be dismissed?")
    c = p0.connect(); _init(c)
    c.execute("INSERT OR IGNORE INTO proactive_dismissals VALUES(?,?,?)",
              (member["id"], sid, p0._iso())); c.commit()
    return {"dismissed": True, "id": sid}
