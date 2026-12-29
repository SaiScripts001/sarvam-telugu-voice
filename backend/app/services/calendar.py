"""Family calendar & togetherness: birthdays, anniversaries, homecoming,
plans, festivals, reminders — shared family events with participants.

Rules:
- Events belong to one family; visibility is family (all members),
  participants (creator + invited), or private (creator only).
- Nobody is invited automatically: participant_ids are explicit, and
  inviting other members requires confirm_invite=True from the creator
  (preview -> explicit confirmation). Notifications go only to those
  explicitly invited members and respect their reminder preferences.
- Yearly recurrence (birthdays/anniversaries) computes the next
  occurrence; nothing is auto-created or auto-sent.
- Days to Home integration: homecoming events expose days_until.
"""
import uuid
from datetime import date, datetime
from app.services import p0

KINDS = {"birthday": "Birthday", "anniversary": "Anniversary",
         "homecoming": "Days to Home — homecoming", "plan": "Family plan",
         "festival": "Festival", "reminder": "Reminder", "other": "Family event"}
VISIBILITIES = ("family", "participants", "private")
RECURRENCES = ("none", "yearly")
RSVP = ("invited", "going", "maybe", "declined")

def _init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS family_events(
      id TEXT PRIMARY KEY,family_id TEXT NOT NULL,creator_id TEXT NOT NULL,
      kind TEXT NOT NULL,title TEXT NOT NULL,description TEXT DEFAULT '',
      starts_at TEXT NOT NULL,all_day INTEGER DEFAULT 1,
      recurrence TEXT DEFAULT 'none',visibility TEXT DEFAULT 'family',
      created_at TEXT NOT NULL,updated_at TEXT NOT NULL,deleted_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_events_family ON family_events(family_id,starts_at,deleted_at);
    CREATE TABLE IF NOT EXISTS event_participants(
      event_id TEXT NOT NULL,member_id TEXT NOT NULL,
      status TEXT DEFAULT 'invited',responded_at TEXT,
      PRIMARY KEY(event_id,member_id));
    CREATE INDEX IF NOT EXISTS idx_event_part_member ON event_participants(member_id,status);
    """); c.commit()

def _parse_start(value, all_day):
    """Accept YYYY-MM-DD or ISO datetime; return normalized string."""
    v = (value or "").strip()
    if not v:
        raise p0.P0Error(422, "Date needed", "Please choose a date for this event.", retry=False)
    try:
        if len(v) == 10:
            return date.fromisoformat(v).isoformat(), True
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if all_day:
            return dt.date().isoformat(), True
        return dt.isoformat(), False
    except ValueError:
        raise p0.P0Error(422, "Date not understood",
                         "Please use a date like 2026-12-30.", retry=False)

def _start_date(starts_at):
    try:
        return date.fromisoformat(str(starts_at)[:10])
    except ValueError:
        return None

def next_occurrence(starts_at, recurrence, today=None):
    """Next date this event occurs (yearly rolls forward; Feb 29 -> Feb 28)."""
    d = _start_date(starts_at)
    if not d:
        return None
    today = today or date.today()
    if recurrence != "yearly" or d >= today:
        return d
    for year in (today.year, today.year + 1):
        try:
            occ = date(year, d.month, d.day)
        except ValueError:  # Feb 29 on a non-leap year
            occ = date(year, d.month, 28)
        if occ >= today:
            return occ
    return d

def _participants(c, event_id):
    names = {r["id"]: r["name"] for r in c.execute(
        "SELECT id,name FROM members WHERE family_id="
        "(SELECT family_id FROM family_events WHERE id=?)", (event_id,))}
    return [{"member_id": r["member_id"],
             "name": names.get(r["member_id"], "Family"),
             "status": r["status"], "responded_at": r["responded_at"]}
            for r in c.execute(
                "SELECT * FROM event_participants WHERE event_id=? ORDER BY member_id",
                (event_id,))]

def _visible(c, member, r):
    if r["family_id"] != member["family_id"]:
        return False
    if r["visibility"] == "family" or r["creator_id"] == member["id"]:
        return True
    return bool(c.execute(
        "SELECT 1 FROM event_participants WHERE event_id=? AND member_id=?",
        (r["id"], member["id"])).fetchone())

def _dict(c, member, r, today=None):
    occ = next_occurrence(r["starts_at"], r["recurrence"], today)
    today = today or date.today()
    parts = _participants(c, r["id"])
    mine = next((p["status"] for p in parts if p["member_id"] == member["id"]), None)
    return {"id": r["id"], "kind": r["kind"], "kind_label": KINDS.get(r["kind"], r["kind"]),
            "title": r["title"], "description": r["description"] or "",
            "starts_at": r["starts_at"], "all_day": bool(r["all_day"]),
            "recurrence": r["recurrence"], "visibility": r["visibility"],
            "creator_id": r["creator_id"], "is_creator": r["creator_id"] == member["id"],
            "participants": parts, "my_status": mine,
            "next_occurrence": occ.isoformat() if occ else None,
            "days_until": (occ - today).days if occ else None,
            "created_at": r["created_at"], "demo": False}

def _get(c, member, eid):
    r = c.execute("SELECT * FROM family_events WHERE id=? AND deleted_at IS NULL",
                  (eid,)).fetchone()
    if not r or not _visible(c, member, r):
        raise p0.P0Error(404, "Not found", "That family event was not found.", retry=False)
    return r

def create(member, kind="plan", title="", description="", starts_at="",
           all_day=True, recurrence="none", visibility="family",
           participant_ids=None, confirm_invite=False):
    kind = (kind or "plan").strip().lower()
    if kind not in KINDS:
        raise p0.P0Error(422, "Please check", "That event type is not supported.", retry=False)
    if visibility not in VISIBILITIES:
        raise p0.P0Error(422, "Please check", "Visibility is not supported.", retry=False)
    if recurrence not in RECURRENCES:
        raise p0.P0Error(422, "Please check", "Recurrence must be none or yearly.", retry=False)
    title = (title or "").strip()[:160]
    if not title:
        raise p0.P0Error(422, "Title needed", "Please give this event a title.", retry=False)
    description = (description or "").strip()[:2000]
    starts, all_day = _parse_start(starts_at, bool(all_day))
    # Explicit participants only, de-duplicated, creator excluded.
    invited = []
    for pid in (participant_ids or [])[:50]:
        pid = str(pid)
        if pid and pid != member["id"] and pid not in invited:
            invited.append(pid)
    if invited and not confirm_invite:
        raise p0.P0Error(403, "Confirmation needed",
                         "Please preview and confirm before inviting family members.",
                         retry=False)
    if visibility == "private" and invited:
        raise p0.P0Error(422, "Please check",
                         "A private event cannot invite other members.", retry=False)
    c = p0.connect(); _init(c)
    invited_rows = [p0._recipient(c, member, pid) for pid in invited]  # same-family only
    eid = uuid.uuid4().hex; now = p0._iso()
    c.execute("INSERT INTO family_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
              (eid, member["family_id"], member["id"], kind, title, description,
               starts, 1 if all_day else 0, recurrence, visibility, now, now))
    c.execute("INSERT INTO event_participants VALUES(?,?,?,?)",
              (eid, member["id"], "going", now))
    for pid in invited:
        c.execute("INSERT OR IGNORE INTO event_participants VALUES(?,?,?,NULL)",
                  (eid, pid, "invited"))
    c.commit()
    # Notify only explicitly invited members; respect reminder prefs,
    # dedupe per event+member, never expose more than the event title
    # the creator chose to share with them.
    try:
        from app.services import notifications
        for row in invited_rows:
            notifications.notify(
                row, "reminders", f"Family event: {title}",
                f"{member['name']} invited you to a family event on {starts[:10]}.",
                url="./#/home", dedupe_key=f"event:{eid}:{row['id']}", sender_id=member["id"], target_type="event", target_id=eid)
    except Exception:
        pass  # event creation never fails because notification failed
    return _dict(c, member, _get(c, member, eid))

def list_events(member, kind=None, upcoming_only=False, within_days=None,
                limit=100, today=None):
    c = p0.connect(); _init(c)
    q = "SELECT * FROM family_events WHERE family_id=? AND deleted_at IS NULL"
    args = [member["family_id"]]
    if kind:
        if kind not in KINDS:
            raise p0.P0Error(422, "Please check", "That event type is not supported.", retry=False)
        q += " AND kind=?"; args.append(kind)
    rows = c.execute(q, args).fetchall()
    today = today or date.today()
    out = [_dict(c, member, r, today) for r in rows if _visible(c, member, r)]
    if upcoming_only:
        out = [e for e in out if e["days_until"] is not None and e["days_until"] >= 0]
    if within_days is not None:
        within = max(0, min(int(within_days), 3660))
        out = [e for e in out if e["days_until"] is not None and 0 <= e["days_until"] <= within]
    out.sort(key=lambda e: (e["next_occurrence"] or "9999", e["created_at"]))
    return {"events": out[:max(1, min(int(limit or 100), 500))],
            "kinds": KINDS, "demo": False}

def upcoming(member, within_days=60, today=None):
    """Calendar -> reminder view: soon events, soonest first. Nothing sent."""
    res = list_events(member, upcoming_only=True, within_days=within_days, today=today)
    return {"upcoming": res["events"], "auto_send": False,
            "note": "Upcoming family events you can see. Nothing is sent automatically.",
            "demo": False}

def rsvp(member, eid, status):
    status = (status or "").strip().lower()
    if status not in RSVP or status == "invited":
        raise p0.P0Error(422, "Please check",
                         "Reply going, maybe or declined.", retry=False)
    c = p0.connect(); _init(c); r = _get(c, member, eid)
    mine = c.execute("SELECT * FROM event_participants WHERE event_id=? AND member_id=?",
                     (eid, member["id"])).fetchone()
    if not mine and r["visibility"] != "family":
        raise p0.P0Error(403, "Not invited",
                         "Only invited members can reply to this event.", retry=False)
    if mine:
        c.execute("UPDATE event_participants SET status=?,responded_at=? "
                  "WHERE event_id=? AND member_id=?",
                  (status, p0._iso(), eid, member["id"]))
    else:  # family-visibility event: a member may join by replying
        c.execute("INSERT INTO event_participants VALUES(?,?,?,?)",
                  (eid, member["id"], status, p0._iso()))
    c.commit()
    return _dict(c, member, r)

def update(member, eid, title=None, description=None, starts_at=None,
           recurrence=None, visibility=None):
    c = p0.connect(); _init(c); r = _get(c, member, eid)
    if r["creator_id"] != member["id"]:
        raise p0.P0Error(403, "Creator only",
                         "Only the person who created this event can change it.", retry=False)
    sets, args = [], []
    if title is not None:
        title = str(title).strip()[:160]
        if not title:
            raise p0.P0Error(422, "Title needed", "Please give this event a title.", retry=False)
        sets.append("title=?"); args.append(title)
    if description is not None:
        sets.append("description=?"); args.append(str(description).strip()[:2000])
    if starts_at is not None:
        starts, all_day = _parse_start(str(starts_at), bool(r["all_day"]))
        sets += ["starts_at=?", "all_day=?"]; args += [starts, 1 if all_day else 0]
    if recurrence is not None:
        if recurrence not in RECURRENCES:
            raise p0.P0Error(422, "Please check", "Recurrence must be none or yearly.", retry=False)
        sets.append("recurrence=?"); args.append(recurrence)
    if visibility is not None:
        if visibility not in VISIBILITIES:
            raise p0.P0Error(422, "Please check", "Visibility is not supported.", retry=False)
        sets.append("visibility=?"); args.append(visibility)
    if sets:
        sets.append("updated_at=?"); args.append(p0._iso()); args.append(eid)
        c.execute(f"UPDATE family_events SET {','.join(sets)} WHERE id=?", args)
        c.commit()
    return _dict(c, member, _get(c, member, eid))

def delete(member, eid):
    c = p0.connect(); _init(c); r = _get(c, member, eid)
    if r["creator_id"] != member["id"]:
        raise p0.P0Error(403, "Creator only",
                         "Only the person who created this event can remove it.", retry=False)
    c.execute("UPDATE family_events SET deleted_at=? WHERE id=?", (p0._iso(), eid))
    c.commit()
    return {"deleted": True, "id": eid}
