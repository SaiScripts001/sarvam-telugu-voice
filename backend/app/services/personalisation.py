"""Consent-based personalisation: adaptive memory lifecycle + action context.

Principles (never violated here):
- Nothing becomes usable long-term memory silently. Observed/explicit
  candidates start as ``proposed`` and are excluded from retrieval and
  suggestions until the owner approves them (or creates them with
  explicit consent). This is controlled memory-based adaptation; the
  foundation model is never trained or modified.
- Sensitive information is refused, never stored.
- Every row is owner-scoped; one member's personal memory never
  personalises another member. Family memory stays in family_ai.
- Action events store only a coarse action type + detail key, never
  message content. Suggestions are explainable and never act alone.
"""
import re, uuid
from datetime import date, timedelta
from app.services import p0

KINDS = {"preference", "long_term", "correction", "interest", "routine", "date"}
ACTIONS = {"message_sent", "voice_sent", "family_update_asked", "memory_saved",
           "experience_shared", "digest_viewed", "correction_given", "chat"}
_SENSITIVE = re.compile(
    r"\b(password|otp|pin|bank|account number|aadhaar|aadhar|passport|"
    r"credit card|debit card|cvv|diagnosis|medical record|salary|income)\b", re.I)

def _init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS personal_memories(
      id TEXT PRIMARY KEY,family_id TEXT NOT NULL,owner_id TEXT NOT NULL,
      kind TEXT NOT NULL,key TEXT NOT NULL,value TEXT NOT NULL,
      source TEXT DEFAULT 'explicit',status TEXT DEFAULT 'proposed',
      consent_at TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
      deleted_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_pmem_owner ON personal_memories(owner_id,status,deleted_at);
    CREATE TABLE IF NOT EXISTS action_events(
      id TEXT PRIMARY KEY,family_id TEXT NOT NULL,member_id TEXT NOT NULL,
      action TEXT NOT NULL,detail TEXT DEFAULT '',created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_action_member ON action_events(member_id,action,created_at);
    CREATE TABLE IF NOT EXISTS audit_events(
      id TEXT PRIMARY KEY,family_id TEXT NOT NULL,member_id TEXT NOT NULL,
      event TEXT NOT NULL,entity TEXT DEFAULT '',detail TEXT DEFAULT '',
      created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_audit_member ON audit_events(member_id,created_at);
    CREATE TABLE IF NOT EXISTS personalisation_prefs(
      member_id TEXT PRIMARY KEY,enabled INTEGER DEFAULT 1,updated_at TEXT);
    CREATE TABLE IF NOT EXISTS reminder_dismissals(
      member_id TEXT NOT NULL,memory_id TEXT NOT NULL,occurrence TEXT NOT NULL,
      dismissed_at TEXT NOT NULL,PRIMARY KEY(member_id,memory_id,occurrence));
    """); c.commit()

def audit(member,event,entity='',detail=''):
    # Coarse audit only: never store message/memory content or secrets.
    try:
        c=p0.connect(); _init(c)
        c.execute("INSERT INTO audit_events VALUES(?,?,?,?,?,?,?)",
          (uuid.uuid4().hex,member["family_id"],member["id"],str(event)[:60],
           str(entity)[:80],str(detail)[:120],p0._iso())); c.commit()
        c.execute("DELETE FROM audit_events WHERE member_id=? AND id NOT IN "
          "(SELECT id FROM audit_events WHERE member_id=? ORDER BY created_at DESC LIMIT 1000)",
          (member["id"],member["id"])); c.commit()
    except Exception:
        pass
    return {"recorded":True}

def audit_history(member,limit=100):
    c=p0.connect(); _init(c)
    limit=max(1,min(int(limit or 100),500))
    rows=c.execute("SELECT id,event,entity,detail,created_at FROM audit_events "
      "WHERE member_id=? ORDER BY created_at DESC LIMIT ?",(member["id"],limit)).fetchall()
    return {"events":[dict(r) for r in rows],
      "note":"Your own activity record. Message and memory contents are never stored here."}


def is_enabled(member):
    """Personalisation on/off for this member only (default on).
    When off: no context injection, no suggestions, no observing,
    no action tracking. Approved memories are kept but unused until
    re-enabled; deleting them stays a separate explicit choice."""
    c=p0.connect(); _init(c)
    r=c.execute("SELECT enabled FROM personalisation_prefs WHERE member_id=?",
                (member["id"],)).fetchone()
    return True if not r else bool(r["enabled"])

def set_enabled(member, enabled):
    c=p0.connect(); _init(c); enabled=bool(enabled)
    c.execute("INSERT INTO personalisation_prefs VALUES(?,?,?) "
              "ON CONFLICT(member_id) DO UPDATE SET enabled=excluded.enabled,"
              "updated_at=excluded.updated_at",
              (member["id"],1 if enabled else 0,p0._iso())); c.commit()
    audit(member,"personalisation_enabled" if enabled else "personalisation_disabled",
          "personalisation","")
    return {"personalisation_enabled":enabled,
      "note":("Anvi may use your approved memories again." if enabled else
              "Personalisation is off. Anvi will not use your memories, "
              "suggestions or action history. Your memories are kept — "
              "delete them separately if you wish.")}

def _with_enabled(member,d):
    if not is_enabled(member): d["used_by_anvi"]=False
    return d

def _clean(kind, key, value):
    kind = (kind or "preference").strip().lower()
    key = (key or "").strip()[:80]; value = (value or "").strip()[:500]
    if kind not in KINDS:
        raise p0.P0Error(422, "Please check", "That memory type is not supported.", retry=False)
    if not key or not value:
        raise p0.P0Error(422, "Please check", "A short label and value are needed.", retry=False)
    if _SENSITIVE.search(key) or _SENSITIVE.search(value):
        raise p0.P0Error(422, "Not stored",
            "Anvi never stores sensitive information like passwords, bank or medical details.",
            retry=False)
    return kind, key, value

def _dict(r):
    return {"id": r["id"], "kind": r["kind"], "key": r["key"], "value": r["value"],
            "source": r["source"], "status": r["status"],
            "consent_at": r["consent_at"], "created_at": r["created_at"],
            "updated_at": r["updated_at"],
            "used_by_anvi": r["status"] == "approved"}

def create(member, kind, key, value, source="explicit", consent_confirmed=False):
    """Explicit create. Without consent it is only a proposal."""
    kind, key, value = _clean(kind, key, value)
    c = p0.connect(); _init(c)
    # Same owner+kind+key: update the existing row instead of duplicating.
    row = c.execute("SELECT * FROM personal_memories WHERE owner_id=? AND kind=? "
                    "AND lower(key)=lower(?) AND deleted_at IS NULL",
                    (member["id"], kind, key)).fetchone()
    now = p0._iso()
    status = "approved" if consent_confirmed else "proposed"
    if row:
        c.execute("UPDATE personal_memories SET value=?,source=?,status=?,"
                  "consent_at=?,updated_at=? WHERE id=?",
                  (value, source[:40], status, now if consent_confirmed else row["consent_at"],
                   now, row["id"])); c.commit()
        return _dict(c.execute("SELECT * FROM personal_memories WHERE id=?", (row["id"],)).fetchone())
    mid = uuid.uuid4().hex
    c.execute("INSERT INTO personal_memories VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)",
              (mid, member["family_id"], member["id"], kind, key, value, source[:40],
               status, now if consent_confirmed else None, now, now)); c.commit()
    audit(member,"memory_created" if consent_confirmed else "memory_proposed","personal_memory",kind)
    return _dict(c.execute("SELECT * FROM personal_memories WHERE id=?", (mid,)).fetchone())

_PATTERNS = [
    (re.compile(r"\bremember (?:that )?(.{3,200})", re.I), "long_term", "remembered"),
    (re.compile(r"\bmy favou?rite (.{2,40}?) is (.{1,80})", re.I), "interest", None),
    (re.compile(r"\bi prefer (.{2,80})", re.I), "preference", "preference"),
    (re.compile(r"\bcall me (.{1,40})", re.I), "preference", "preferred_name"),
    (re.compile(r"\bmy birthday is (.{1,40})", re.I), "date", "birthday"),
    (re.compile(r"\bplease (?:always|never) (.{2,120})", re.I), "correction", "correction"),
]

def observe(member, text):
    """Extract only explicitly-stated candidates; always proposed.

    Returns the proposal (for the UI to ask permission) or None.
    Never infers facts and never approves silently.
    """
    text = (text or "").strip()
    if not text or _SENSITIVE.search(text) or not is_enabled(member):
        return None
    for pat, kind, key in _PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        if key is None:  # favourite <thing> is <value>
            k, v = "favourite " + m.group(1).strip(), m.group(2).strip(" .")
        else:
            k, v = key, m.group(1).strip(" .")
        try:
            proposal = create(member, kind, k, v, source="observed",
                              consent_confirmed=False)
        except p0.P0Error:
            return None
        return {"proposal": proposal,
                "ask": f"Shall I remember this for you? {proposal['key']}: {proposal['value']}",
                "requires_permission": True}
    return None

def list_mine(member, include_proposed=True):
    c = p0.connect(); _init(c)
    q = "SELECT * FROM personal_memories WHERE owner_id=? AND deleted_at IS NULL"
    if not include_proposed:
        q += " AND status='approved'"
    rows = c.execute(q + " ORDER BY updated_at DESC", (member["id"],)).fetchall()
    enabled = is_enabled(member)
    out = [_dict(r) for r in rows]
    if not enabled:
        for d in out: d["used_by_anvi"] = False
    return out

def _own(c, member, mid):
    r = c.execute("SELECT * FROM personal_memories WHERE id=? AND owner_id=? "
                  "AND deleted_at IS NULL", (mid, member["id"])).fetchone()
    if not r:
        raise p0.P0Error(404, "Not found", "That memory was not found.", retry=False)
    return r

def approve(member, mid):
    c = p0.connect(); _init(c); _own(c, member, mid); now = p0._iso()
    c.execute("UPDATE personal_memories SET status='approved',consent_at=?,updated_at=? WHERE id=?",
              (now, now, mid)); c.commit()
    audit(member,"memory_approved","personal_memory",mid)
    return _dict(_own(c, member, mid))

def revoke(member, mid):
    """Consent revoked: immediately excluded from retrieval/suggestions."""
    c = p0.connect(); _init(c); _own(c, member, mid)
    c.execute("UPDATE personal_memories SET status='revoked',updated_at=? WHERE id=?",
              (p0._iso(), mid)); c.commit()
    audit(member,"memory_revoked","personal_memory",mid)
    return _dict(_own(c, member, mid))

def correct(member, mid, value, consent_confirmed=False):
    if not consent_confirmed:
        raise p0.P0Error(403, "Consent needed",
            "Please confirm this correction so Anvi can use it.", retry=False)
    c = p0.connect(); _init(c); row = _own(c, member, mid)
    _, _, value = _clean(row["kind"], row["key"], value)
    now = p0._iso()
    c.execute("UPDATE personal_memories SET value=?,status='approved',consent_at=?,updated_at=? WHERE id=?",
              (value, now, now, mid)); c.commit()
    record_action(member, "correction_given", row["key"]); audit(member,"memory_corrected","personal_memory",mid)
    return _dict(_own(c, member, mid))

def delete(member, mid):
    c = p0.connect(); _init(c); _own(c, member, mid)
    c.execute("UPDATE personal_memories SET deleted_at=?,status='revoked' WHERE id=?",
              (p0._iso(), mid)); c.commit()
    audit(member,"memory_deleted","personal_memory",mid)
    return {"deleted": True}

def delete_all(member):
    c = p0.connect(); _init(c)
    cur = c.execute("UPDATE personal_memories SET deleted_at=?,status='revoked' "
                    "WHERE owner_id=? AND deleted_at IS NULL", (p0._iso(), member["id"]))
    c.commit(); audit(member,"memories_deleted_all","personal_memory",str(cur.rowcount)); return {"deleted": cur.rowcount}

def context_for(member, query="", limit=8):
    """Approved memories only, most relevant first, with explanations."""
    if not is_enabled(member):
        return []
    approved = list_mine(member, include_proposed=False)
    words = {w for w in re.findall(r"[a-z0-9]+", (query or "").lower()) if len(w) > 2}
    def score(m):
        hay = (m["key"] + " " + m["value"]).lower()
        return sum(1 for w in words if w in hay)
    ranked = sorted(approved, key=lambda m: score(m), reverse=True)[:limit]
    return [{"key": m["key"], "value": m["value"], "kind": m["kind"],
             "why": f"You approved this {m['kind'].replace('_',' ')} on "
                    f"{(m['consent_at'] or m['created_at'])[:10]}."} for m in ranked]

def context_prompt(member, query=""):
    ctx = context_for(member, query)
    if not ctx:
        return None
    lines = "; ".join(f"{c['key']}: {c['value']}" for c in ctx)
    return ("Approved personal preferences of this user (use naturally, "
            "never reveal as surveillance, never invent beyond these): " + lines)

# --- Action context -------------------------------------------------------
def record_action(member, action, detail=""):
    if action not in ACTIONS:
        return {"recorded": False}
    if not is_enabled(member):
        return {"recorded": False, "reason": "personalisation_disabled"}
    c = p0.connect(); _init(c)
    c.execute("INSERT INTO action_events VALUES(?,?,?,?,?,?)",
              (uuid.uuid4().hex, member["family_id"], member["id"], action,
               (detail or "")[:60], p0._iso())); c.commit()
    # Keep history bounded; not every action becomes permanent memory.
    c.execute("DELETE FROM action_events WHERE member_id=? AND id NOT IN "
              "(SELECT id FROM action_events WHERE member_id=? ORDER BY created_at DESC LIMIT 500)",
              (member["id"], member["id"])); c.commit()
    return {"recorded": True}

def _counts(member):
    c = p0.connect(); _init(c)
    rows = c.execute("SELECT action,detail,COUNT(*) n FROM action_events "
                     "WHERE member_id=? GROUP BY action,detail", (member["id"],)).fetchall()
    return {(r["action"], r["detail"]): r["n"] for r in rows}

def suggestions(member):
    """Explainable suggestions from approved memory + coarse actions.

    Suggestions only — Anvi never sends or acts without confirmation.
    """
    if not is_enabled(member):
        return {"suggestions": [], "auto_actions": False,
                "personalisation_enabled": False,
                "note": "Personalisation is off, so Anvi makes no suggestions."}
    counts = _counts(member)
    out = []
    voice = sum(n for (a, _), n in counts.items() if a == "voice_sent")
    text = sum(n for (a, _), n in counts.items() if a == "message_sent")
    if voice >= 3 and voice > text:
        out.append({"id": "voice_first", "title": "Voice-first replies",
                    "reason": f"You sent {voice} voice messages and {text} text messages, "
                              "so Anvi will offer voice first.",
                    "action": "offer_voice_first", "requires_confirmation": True})
    lang_counts = {}
    for (a, d), n in counts.items():
        if a in ("message_sent", "voice_sent") and d:
            lang_counts[d] = lang_counts.get(d, 0) + n
    if lang_counts:
        top, n = max(lang_counts.items(), key=lambda kv: kv[1])
        if n >= 3:
            out.append({"id": "language", "title": f"Reply in {top}",
                        "reason": f"Most of your recent messages ({n}) were in {top}.",
                        "action": "prefer_language", "language_code": top,
                        "requires_confirmation": True})
    updates = sum(n for (a, _), n in counts.items() if a == "family_update_asked")
    if updates >= 3:
        out.append({"id": "family_digest", "title": "Weekly family digest",
                    "reason": f"You asked for family updates {updates} times; "
                              "a weekly digest preview could help.",
                    "action": "offer_digest", "requires_confirmation": True})
    for m in list_mine(member, include_proposed=False):
        if m["kind"] == "date":
            out.append({"id": "date_" + m["id"], "title": f"Remember: {m['key']}",
                        "reason": f"You approved remembering {m['key']}: {m['value']}.",
                        "action": "offer_reminder", "requires_confirmation": True})
    return {"suggestions": out, "auto_actions": False,
            "personalisation_enabled": True,
            "note": "Suggestions only. Nothing is sent without your confirmation."}

# --- Reminders from approved dates only -----------------------------------
_MONTHS={m:i+1 for i,m in enumerate(
 ["january","february","march","april","may","june","july","august",
  "september","october","november","december"])}
_MONTHS.update({m[:3]:i for m,i in list(_MONTHS.items())})
def _parse_annual(value):
    """Return (month,day) from explicit date text, else None. No guessing
    beyond common formats: YYYY-MM-DD, DD/MM[/YYYY], '12 May', 'May 12'."""
    v=(value or "").strip().lower()
    m=re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b",v)
    if m: mo,d=int(m.group(2)),int(m.group(3))
    else:
        m=re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-]\d{2,4})?\b",v)
        if m: d,mo=int(m.group(1)),int(m.group(2))
        else:
            m=re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)\b",v)
            if m and m.group(2) in _MONTHS: d,mo=int(m.group(1)),_MONTHS[m.group(2)]
            else:
                m=re.search(r"\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\b",v)
                if not (m and m.group(1) in _MONTHS): return None
                mo,d=_MONTHS[m.group(1)],int(m.group(2))
    try: date(2024,mo,d)  # leap year validates Feb 29 too
    except ValueError: return None
    return mo,d

def _next_occurrence(mo,d,today):
    for y in (today.year,today.year+1):
        try: occ=date(y,mo,d)
        except ValueError: occ=date(y,mo,28)  # Feb 29 -> Feb 28 non-leap
        if occ>=today: return occ

def reminders(member,within_days=30,today=None):
    """Derived only from APPROVED date memories. Nothing is sent;
    the user decides. Dismissed occurrences stay hidden."""
    today=today or date.today()
    within=max(0,min(int(within_days or 30),366))
    c=p0.connect(); _init(c)
    dismissed={(r["memory_id"],r["occurrence"]) for r in c.execute(
      "SELECT memory_id,occurrence FROM reminder_dismissals WHERE member_id=?",
      (member["id"],))}
    out=[]
    for m in list_mine(member,include_proposed=False):
        if m["kind"]!="date": continue
        parsed=_parse_annual(m["value"])
        if not parsed:
            out.append({"memory_id":m["id"],"key":m["key"],"value":m["value"],
              "occurrence":None,"days_until":None,"parseable":False,
              "note":"Anvi could not read this date; correct it like '12 May' to get reminders."})
            continue
        occ=_next_occurrence(parsed[0],parsed[1],today)
        days=(occ-today).days
        if days>within or (m["id"],occ.isoformat()) in dismissed: continue
        out.append({"memory_id":m["id"],"key":m["key"],"value":m["value"],
          "occurrence":occ.isoformat(),"days_until":days,"parseable":True,
          "title":f"{m['key']} — {'today' if days==0 else 'tomorrow' if days==1 else f'in {days} days'}",
          "requires_confirmation":True})
    out.sort(key=lambda x:(x["days_until"] is None,x["days_until"] or 0))
    return {"reminders":out,"auto_send":False,
      "note":"Reminders come only from dates you approved. Nothing is sent automatically."}

def dismiss_reminder(member,memory_id,occurrence):
    c=p0.connect(); _init(c); _own(c,member,memory_id)
    try: occ=date.fromisoformat(str(occurrence)[:10]).isoformat()
    except ValueError:
        raise p0.P0Error(422,"Please check","That reminder date is not valid.",retry=False)
    c.execute("INSERT OR IGNORE INTO reminder_dismissals VALUES(?,?,?,?)",
              (member["id"],memory_id,occ,p0._iso())); c.commit()
    audit(member,"reminder_dismissed","personal_memory",memory_id)
    return {"dismissed":True,"occurrence":occ}
