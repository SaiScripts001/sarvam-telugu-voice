"""Phase 2 Family Intelligence.

Permission rule (strict): a member only ever sees messages where they
are sender or recipient, inside their own family. No other member's
private conversations are searched, summarised or cited. General AI
memory (ai_* tables) is never read here. Answers cite source message
ids; with no AI key, extractive answers list the actual sources —
nothing is fabricated.
"""
import re
from datetime import timedelta
from app.services import p0

def _visible(member):
    # Deleted saved memories are immediately excluded from search/AI/digest.
    return ("family_id=? AND (sender_id=? OR recipient_id=?) AND NOT EXISTS "
            "(SELECT 1 FROM family_memories fm WHERE fm.message_id=messages.id AND fm.deleted_at IS NOT NULL)"), (member["family_id"], member["id"], member["id"])

def _names(c, member):
    return {r["id"]: r for r in c.execute("SELECT * FROM members WHERE family_id=?", (member["family_id"],))}

def _cite(r, names):
    s = names.get(r["sender_id"]); t = names.get(r["recipient_id"])
    text = r["transcript"] or r["body"] or r["translation"] or ""
    return {"message_id": r["id"], "sender": s["name"] if s else "Family",
            "sender_relationship": s["relationship"] if s else "",
            "recipient": t["name"] if t else "Family", "kind": r["kind"],
            "created_at": r["created_at"], "excerpt": text[:240],
            "has_audio": bool(r["audio_name"]),
            "audio_url": f"/p0/messages/{r['id']}/audio" if r["audio_name"] else None,
            "transcript": r["transcript"], "translation": r["translation"]}

def resolve_member(member, query):
    """Relationship/name-aware: 'amma', 'mother', a name -> member row."""
    q = (query or "").strip().lower()
    if not q: return None
    c = p0.connect()
    for r in _names(c, member).values():
        if r["id"] == member["id"]: continue
        if q in (r["name"].lower(), (r["relationship"] or "").lower()) or \
           q in r["name"].lower().split() or q in (r["relationship"] or "").lower().split():
            return r
    return None

def search(member, query="", member_query="", limit=50):
    c = p0.connect(); where, args = _visible(member)
    sql = f"SELECT * FROM messages WHERE {where}"; args = list(args)
    other = resolve_member(member, member_query) if member_query else None
    if member_query and not other:
        return {"results": [], "note": "That family member was not found in your family.", "demo": False}
    if other:
        sql += " AND (sender_id=? OR recipient_id=?)"; args += [other["id"], other["id"]]
    terms = [t for t in re.split(r"\W+", (query or "").lower()) if len(t) > 2]
    for t in terms:
        sql += " AND (lower(body) LIKE ? OR lower(coalesce(transcript,'')) LIKE ? OR lower(coalesce(translation,'')) LIKE ?)"
        args += [f"%{t}%"] * 3
    sql += " ORDER BY created_at DESC LIMIT ?"; args.append(max(1, min(limit, 100)))
    names = _names(c, member)
    return {"results": [_cite(r, names) for r in c.execute(sql, args)], "demo": False}

def _recent(member, days=7, other=None):
    c = p0.connect(); where, args = _visible(member)
    since = p0._iso(p0._now() - timedelta(days=days))
    sql = f"SELECT * FROM messages WHERE {where} AND created_at>=?"; args = [*args, since]
    if other:
        sql += " AND (sender_id=? OR recipient_id=?)"; args += [other["id"], other["id"]]
    rows = list(c.execute(sql + " ORDER BY created_at", args))
    return rows, _names(c, member)

def _extractive(rows, names, heading):
    if not rows:
        return heading + "\nNo family messages you can see in this period yet."
    lines = [heading]
    for r in rows[-20:]:
        cite = _cite(r, names)
        lines.append(f"- {cite['sender']} ({r['created_at'][:10]}): {cite['excerpt'] or '[voice message]'} [source:{r['id']}]")
    return "\n".join(lines)

def _ai_answer(prompt, api_key):
    """Use Phase 1 orchestrator provider; None if unavailable."""
    try:
        from app.services import ai
        return ai.get_provider().complete(
            [{"role": "user", "content": prompt}], api_key)["reply"]
    except Exception:
        return None

def summary(member, days=7, member_query="", api_key=None):
    other = resolve_member(member, member_query) if member_query else None
    if member_query and not other:
        raise p0.P0Error(404, "Not found", "That family member was not found in your family.")
    rows, names = _recent(member, days, other)
    cites = [_cite(r, names) for r in rows]
    text = _extractive(rows, names, f"Family summary — last {days} days")
    live = False
    if rows and api_key:
        ans = _ai_answer("Summarise only these family messages. Cite [source:id] "
                         "for every point. Invent nothing.\n" + text, api_key)
        if ans: text, live = ans, True
    return {"summary": text, "sources": cites, "live_ai": live, "demo": False}

def ask(member, question, api_key=None):
    q = (question or "").strip()
    if not q: raise p0.P0Error(422, "Ask something first", "Please write your family question.")
    if len(q)>2000: raise p0.P0Error(422, "Question too long", "Please shorten your question.")
    # relationship-aware: find a mentioned member, else keyword search
    other = None
    c = p0.connect()
    for r in _names(c, member).values():
        if r["id"] != member["id"] and ((r["relationship"] or "").lower() in q.lower() and r["relationship"]
                                        or r["name"].lower() in q.lower()):
            other = r; break
    found = search(member, query=q, member_query=(other["name"] if other else ""), limit=20)["results"]
    if not found and other:  # fall back to recent with that member
        rows, names = _recent(member, 30, other)
        found = [_cite(r, names) for r in rows[-10:]]
    if not found:
        return {"answer": "I could not find that in the family messages you can see. "
                          "Nothing was invented — try different words.",
                "sources": [], "live_ai": False, "demo": False}
    evidence = "\n".join(f"- {s['sender']} ({s['created_at'][:10]}): {s['excerpt'] or '[voice]'} [source:{s['message_id']}]" for s in found)
    answer, live = None, False
    if api_key:
        answer = _ai_answer("Answer using ONLY these family messages, cite "
                            "[source:id] for each fact, invent nothing.\n"
                            f"Question: {q}\n{evidence}", api_key)
        live = bool(answer)
    if not answer:
        answer = "From your family messages:\n" + evidence
    return {"answer": answer, "sources": found, "live_ai": live, "demo": False}

def digest_preview(member, api_key=None):
    s = summary(member, days=7, api_key=api_key)
    return {"digest": "🌿 Our family week\n" + s["summary"], "sources": s["sources"],
            "live_ai": s["live_ai"], "preview_only": True,
            "note": "Preview only — nothing is shared until you approve.", "demo": False}

def digest_share(member, recipient_id, text, approved):
    if not approved:
        raise p0.P0Error(403, "Approval needed", "Please preview and approve the digest before sharing.")
    if not (text or "").strip():
        raise p0.P0Error(422, "Digest needed", "Preview the digest first.")
    return p0.create_message(member, recipient_id, "text", body=text[:4000],
                             language=member["language_code"] or "en-IN")


# ---- Family Memory Management + Collections ----
import uuid as _uuid
def _mem_row(c, member, mid):
    r=c.execute("SELECT * FROM family_memories WHERE id=? AND family_id=? AND deleted_at IS NULL",(mid,member["family_id"])).fetchone()
    if not r: raise p0.P0Error(404,"Not found","That memory was not found.")
    return r
def _can_view(c, member, r):
    if r["owner_id"]==member["id"] or r["visibility"]=="family": return True
    return bool(c.execute("SELECT 1 FROM memory_shares WHERE memory_id=? AND member_id=? AND revoked_at IS NULL",(r["id"],member["id"])).fetchone())
def _mem_dict(c, member, r):
    msg=c.execute("SELECT * FROM messages WHERE id=?",(r["message_id"],)).fetchone()
    names=_names(c,member)
    shares=[{"member_id":x["member_id"],"name":names[x["member_id"]]["name"] if x["member_id"] in names else "Family"}
            for x in c.execute("SELECT * FROM memory_shares WHERE memory_id=? AND revoked_at IS NULL",(r["id"],))]
    cols=[x["collection_id"] for x in c.execute("SELECT collection_id FROM collection_memories WHERE memory_id=?",(r["id"],))]
    meta=_mem_meta(c,r["id"])
    return {"id":r["id"],"title":r["title"],"visibility":r["visibility"],"owner_id":r["owner_id"],
            "is_owner":r["owner_id"]==member["id"],"created_at":r["created_at"],"shares":shares,
            "category":meta["category"],"description":meta["description"],
            "occurred_on":meta["occurred_on"],
            "collection_ids":cols,"source":_cite(msg,names) if msg else None,"demo":False}
def save_memory(member, message_id, title="", visibility="private", category=None, description="", occurred_on=None):
    msg=p0.get_message(member, message_id)  # sender/recipient only, backend-enforced
    if visibility not in ("private","family"): raise p0.P0Error(422,"Please check","Visibility must be private or family.")
    c=p0.connect(); mid=_uuid.uuid4().hex
    c.execute("INSERT INTO family_memories VALUES(?,?,?,?,?,?,?,NULL)",
              (mid,member["family_id"],member["id"],msg["id"],(title or "")[:120],visibility,p0._iso())); c.commit()
    if category or description or occurred_on:
        _set_mem_meta(c,mid,category,description,occurred_on)
    return _mem_dict(c,member,_mem_row(c,member,mid))
def list_memories(member):
    c=p0.connect()
    rows=c.execute("SELECT * FROM family_memories WHERE family_id=? AND deleted_at IS NULL ORDER BY created_at DESC",(member["family_id"],))
    return {"memories":[_mem_dict(c,member,r) for r in rows if _can_view(c,member,r)],"demo":False}
def delete_memory(member, mid):
    c=p0.connect(); r=_mem_row(c,member,mid)
    if r["owner_id"]!=member["id"]: raise p0.P0Error(403,"Owner only","Only the memory owner can delete it.")
    c.execute("UPDATE family_memories SET deleted_at=? WHERE id=?",(p0._iso(),mid))
    c.execute("DELETE FROM collection_memories WHERE memory_id=?",(mid,)); c.commit()
    return {"deleted":True,"id":mid}
def share_memory(member, mid, member_id):
    c=p0.connect(); r=_mem_row(c,member,mid)
    if r["owner_id"]!=member["id"]: raise p0.P0Error(403,"Owner only","Only the memory owner can share it.")
    p0._recipient(c,member,member_id)
    c.execute("INSERT OR REPLACE INTO memory_shares VALUES(?,?,?,?,NULL)",(mid,member_id,member["id"],p0._iso())); c.commit()
    if member_id != member["id"]:
        try:
            from app.services import notifications as _n
            row=c.execute("SELECT * FROM members WHERE id=?",(member_id,)).fetchone()
            if row: _n.notify(row,"messages",f"{member['name']} shared a family memory with you",
                "A memory from home is waiting in Anvaya.",url="./#/home",
                dedupe_key=f"memshare:{mid}:{member_id}:{p0._iso()[:16]}",sender_id=member["id"],
                target_type="memory",target_id=mid)
        except Exception: pass
    return _mem_dict(c,member,r)
def revoke_share(member, mid, member_id=None):
    """Revoke a member share, or (no member_id) revoke family visibility."""
    c=p0.connect(); r=_mem_row(c,member,mid)
    if r["owner_id"]!=member["id"]: raise p0.P0Error(403,"Owner only","Only the memory owner can revoke sharing.")
    if member_id:
        cur=c.execute("UPDATE memory_shares SET revoked_at=? WHERE memory_id=? AND member_id=? AND revoked_at IS NULL",(p0._iso(),mid,member_id))
        if not cur.rowcount: raise p0.P0Error(404,"Not found","That share was not found.")
    else:
        c.execute("UPDATE family_memories SET visibility='private' WHERE id=?",(mid,))
        c.execute("UPDATE memory_shares SET revoked_at=? WHERE memory_id=? AND revoked_at IS NULL",(p0._iso(),mid))
    c.commit(); return {"revoked":True,"id":mid}
def create_collection(member, name):
    if not (name or "").strip(): raise p0.P0Error(422,"Name needed","Please name the collection.")
    c=p0.connect(); cid=_uuid.uuid4().hex
    c.execute("INSERT INTO memory_collections VALUES(?,?,?,?,?,NULL)",(cid,member["family_id"],member["id"],name.strip()[:80],p0._iso())); c.commit()
    return {"id":cid,"name":name.strip()[:80],"owner_id":member["id"],"memories":[],"demo":False}
def _collection(c, member, cid, owner=False):
    r=c.execute("SELECT * FROM memory_collections WHERE id=? AND family_id=? AND deleted_at IS NULL",(cid,member["family_id"])).fetchone()
    if not r: raise p0.P0Error(404,"Not found","That collection was not found.")
    if owner and r["owner_id"]!=member["id"]: raise p0.P0Error(403,"Owner only","Only the collection owner can change it.")
    return r
def list_collections(member):
    c=p0.connect(); out=[]
    for r in c.execute("SELECT * FROM memory_collections WHERE family_id=? AND deleted_at IS NULL ORDER BY created_at DESC",(member["family_id"],)):
        mems=[]
        for x in c.execute("SELECT fm.* FROM collection_memories cm JOIN family_memories fm ON fm.id=cm.memory_id WHERE cm.collection_id=? AND fm.deleted_at IS NULL",(r["id"],)):
            if _can_view(c,member,x): mems.append(_mem_dict(c,member,x))
        if r["owner_id"]==member["id"] or mems:
            out.append({"id":r["id"],"name":r["name"],"owner_id":r["owner_id"],"is_owner":r["owner_id"]==member["id"],"memories":mems})
    return {"collections":out,"demo":False}
def collection_add(member, cid, mid):
    c=p0.connect(); _collection(c,member,cid,owner=True); r=_mem_row(c,member,mid)
    if not _can_view(c,member,r): raise p0.P0Error(403,"No access","You cannot add a memory you cannot see.")
    c.execute("INSERT OR IGNORE INTO collection_memories VALUES(?,?)",(cid,mid)); c.commit()
    return {"added":True}
def collection_remove(member, cid, mid):
    c=p0.connect(); _collection(c,member,cid,owner=True)
    c.execute("DELETE FROM collection_memories WHERE collection_id=? AND memory_id=?",(cid,mid)); c.commit()
    return {"removed":True}
def delete_collection(member, cid):
    c=p0.connect(); _collection(c,member,cid,owner=True)
    c.execute("UPDATE memory_collections SET deleted_at=? WHERE id=?",(p0._iso(),cid))
    c.execute("DELETE FROM collection_memories WHERE collection_id=?",(cid,)); c.commit()
    return {"deleted":True,"id":cid}


# ---- Memory Universe: timeline, search, categories, editing ----
MEMORY_CATEGORIES={"moment":"Moment","voice":"Voice note","story":"Story",
 "photo":"Photo","festival":"Festival","milestone":"Milestone",
 "tradition":"Tradition","homecoming":"Homecoming","other":"Other"}
def _meta_init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS memory_meta(
      memory_id TEXT PRIMARY KEY,category TEXT DEFAULT 'moment',
      description TEXT DEFAULT '',occurred_on TEXT,updated_at TEXT);
    """); c.commit()
def _mem_meta(c,mid):
    _meta_init(c)
    r=c.execute("SELECT * FROM memory_meta WHERE memory_id=?",(mid,)).fetchone()
    if not r: return {"category":"moment","description":"","occurred_on":None}
    return {"category":r["category"] or "moment","description":r["description"] or "",
            "occurred_on":r["occurred_on"]}
def _check_category(category):
    cat=(category or "moment").strip().lower()
    if cat not in MEMORY_CATEGORIES:
        raise p0.P0Error(422,"Please check","That memory category is not supported.",retry=False)
    return cat
def _check_occurred(value):
    if value in (None,""): return None
    from datetime import date as _date
    try: return _date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        raise p0.P0Error(422,"Date not understood","Please use a date like 2026-12-30.",retry=False)
def _set_mem_meta(c,mid,category=None,description=None,occurred_on=None):
    _meta_init(c); cur=_mem_meta(c,mid)
    cat=_check_category(category) if category else cur["category"]
    desc=(str(description).strip()[:1000] if description is not None else cur["description"])
    occ=_check_occurred(occurred_on) if occurred_on is not None else cur["occurred_on"]
    c.execute("INSERT INTO memory_meta VALUES(?,?,?,?,?) "
              "ON CONFLICT(memory_id) DO UPDATE SET category=excluded.category,"
              "description=excluded.description,occurred_on=excluded.occurred_on,"
              "updated_at=excluded.updated_at",(mid,cat,desc,occ,p0._iso()))
    c.commit()
def update_memory(member,mid,title=None,category=None,description=None,
                  occurred_on=None,visibility=None):
    """Owner-only memory editing. Nothing is invented or re-shared."""
    c=p0.connect(); r=_mem_row(c,member,mid)
    if r["owner_id"]!=member["id"]:
        raise p0.P0Error(403,"Owner only","Only the memory owner can edit it.",retry=False)
    if title is not None:
        c.execute("UPDATE family_memories SET title=? WHERE id=?",
                  (str(title).strip()[:120],mid))
    if visibility is not None:
        if visibility not in ("private","family"):
            raise p0.P0Error(422,"Please check","Visibility must be private or family.",retry=False)
        c.execute("UPDATE family_memories SET visibility=? WHERE id=?",(visibility,mid))
    c.commit()
    if category is not None or description is not None or occurred_on is not None:
        _set_mem_meta(c,mid,category,description,occurred_on)
    return _mem_dict(c,member,_mem_row(c,member,mid))
def timeline(member,query="",category=None,year=None,month=None,limit=50,cursor=""):
    """Memory timeline: only memories this member may view, grouped by
    month (occurred_on when set, else saved date), searchable across
    title/description/source text, filterable by category and date.
    Cursor pagination, newest first. Deleted/revoked stay excluded."""
    if category: category=_check_category(category)
    limit=max(1,min(int(limit or 50),200))
    c=p0.connect(); _meta_init(c)
    rows=c.execute("SELECT * FROM family_memories WHERE family_id=? AND deleted_at IS NULL "
                   "ORDER BY created_at DESC,id DESC",(member["family_id"],)).fetchall()
    items=[_mem_dict(c,member,r) for r in rows if _can_view(c,member,r)]
    counts={}
    for it in items: counts[it["category"]]=counts.get(it["category"],0)+1
    terms=[t for t in re.split(r"\W+",(query or "").lower()) if len(t)>2]
    def _when(it): return it["occurred_on"] or it["created_at"][:10]
    def _match(it):
        if category and it["category"]!=category: return False
        when=_when(it)
        if year and not when.startswith(f"{int(year):04d}-"): return False
        if month and when[5:7]!=f"{int(month):02d}": return False
        if terms:
            src=it.get("source") or {}
            hay=" ".join([it["title"] or "",it["description"] or "",
                          src.get("excerpt") or "",src.get("sender") or ""]).lower()
            if not all(t in hay for t in terms): return False
        return True
    items=[it for it in items if _match(it)]
    items.sort(key=lambda it:(_when(it),it["created_at"],it["id"]),reverse=True)
    if cursor:
        ts,_,cid=str(cursor).partition("|")
        items=[it for it in items if (_when(it),it["id"])<(ts,cid)]
    page=items[:limit]
    groups=[]
    for it in page:
        key=_when(it)[:7]
        if not groups or groups[-1]["month"]!=key:
            groups.append({"month":key,"memories":[]})
        groups[-1]["memories"].append(it)
    return {"groups":groups,"categories":MEMORY_CATEGORIES,"category_counts":counts,
      "next_cursor":(_when(page[-1])+"|"+page[-1]["id"]) if len(items)>limit and page else None,
      "has_more":len(items)>limit,"total_visible":len(items),"demo":False,
      "note":"Only memories you may view. Nothing is invented."}
