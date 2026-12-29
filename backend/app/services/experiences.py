"""Eight family experiences: persisted, permission-checked, member-to-member.
Kinds map 1:1 to the Family World experiences. Visibility: family (all
members), private (author only, e.g. Unspoken draft), member (author +
named recipient). Responses only from members who can see the item."""
import json, uuid
from app.services import p0
KINDS={"one_question":"One Question, One Family","unspoken":"Unspoken — Things I Never Said",
"time_machine":"Family Time Machine","same_moment":"Same Moment, Different Places",
"how_was_your_day":"How Was Your Day?","family_missions":"Family Missions",
"generations_connect":"Generations Connect","days_to_home":"Days to Home"}
def _visible(member,r):
    return r["family_id"]==member["family_id"] and (r["visibility"]=="family" or r["author_id"]==member["id"] or r["recipient_id"]==member["id"])
def _dict(c,r):
    resp=[{"id":x["id"],"author_id":x["author_id"],"body":x["body"],"created_at":x["created_at"]}
          for x in c.execute("SELECT * FROM experience_responses WHERE experience_id=? ORDER BY created_at",(r["id"],))]
    try: meta=json.loads(r["meta"] or "{}")
    except Exception: meta={}
    return {"id":r["id"],"kind":r["kind"],"kind_label":KINDS.get(r["kind"],r["kind"]),"title":r["title"],
      "body":r["body"],"visibility":r["visibility"],"author_id":r["author_id"],"recipient_id":r["recipient_id"],
      "meta":meta,"created_at":r["created_at"],"responses":resp,"demo":False}
def create(member,kind,title="",body="",visibility="family",recipient_id=None,meta=None):
    if kind not in KINDS: raise p0.P0Error(422,"Please check","That family experience is not known.")
    if visibility not in ("family","private","member"): raise p0.P0Error(422,"Please check","Visibility is not supported.")
    if not (title.strip() or body.strip()): raise p0.P0Error(422,"Please check","Write a little something first.")
    if len(body)>4000 or len(title)>200: raise p0.P0Error(422,"Too long","Please keep it shorter.")
    c=p0.connect()
    if visibility=="member":
        if not recipient_id: raise p0.P0Error(422,"Please check","Choose who this is for.")
        p0._recipient(c,member,recipient_id)
    eid=uuid.uuid4().hex
    c.execute("INSERT INTO family_experiences(id,family_id,author_id,kind,title,body,visibility,recipient_id,meta,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
      (eid,member["family_id"],member["id"],kind,title.strip(),body.strip(),visibility,recipient_id if visibility=="member" else None,
       json.dumps(meta or {})[:2000],p0._iso())); c.commit()
    if visibility != "private":  # notify only members who may see it
        try:
            from app.services import notifications as _n
            if visibility == "member":
                rows = c.execute("SELECT * FROM members WHERE id=?", (recipient_id,)).fetchall()
            else:
                rows = c.execute("SELECT * FROM members WHERE family_id=? AND id<>?", (member["family_id"], member["id"])).fetchall()
            for row in rows:
                _n.notify(row, "messages", f"{member['name']} shared {KINDS[kind]}",
                          "A new family moment is waiting in Anvaya.", url="./#/home",
                          dedupe_key=f"exp:{eid}:{row['id']}", sender_id=member["id"],
                          target_type="experience", target_id=eid)
        except Exception: pass
    return _dict(c,c.execute("SELECT * FROM family_experiences WHERE id=?",(eid,)).fetchone())
def list_items(member,kind=None):
    c=p0.connect(); q="SELECT * FROM family_experiences WHERE family_id=? AND deleted_at IS NULL"; a=[member["family_id"]]
    if kind:
        if kind not in KINDS: raise p0.P0Error(422,"Please check","That family experience is not known.")
        q+=" AND kind=?"; a.append(kind)
    rows=c.execute(q+" ORDER BY created_at DESC LIMIT 200",a).fetchall()
    return [_dict(c,r) for r in rows if _visible(member,r)]
def _get(member,eid):
    c=p0.connect(); r=c.execute("SELECT * FROM family_experiences WHERE id=? AND deleted_at IS NULL",(eid,)).fetchone()
    if not r or not _visible(member,r): raise p0.P0Error(404,"Not found","That family moment was not found.")
    return c,r
def respond(member,eid,body):
    if not body.strip(): raise p0.P0Error(422,"Please check","Write your reply first.")
    if len(body)>2000: raise p0.P0Error(422,"Too long","Please keep it under 2000 characters.")
    c,r=_get(member,eid); rid=uuid.uuid4().hex
    c.execute("INSERT INTO experience_responses VALUES(?,?,?,?,?,?)",(rid,eid,member["family_id"],member["id"],body.strip(),p0._iso())); c.commit()
    if r["author_id"] != member["id"]:
        try:
            from app.services import notifications as _n
            row = c.execute("SELECT * FROM members WHERE id=?", (r["author_id"],)).fetchone()
            if row: _n.notify(row, "messages", f"{member['name']} answered {KINDS.get(r['kind'],'a family moment')}",
                              "A reply is waiting in your family experience.", url="./#/home",
                              dedupe_key=f"expresp:{rid}", sender_id=member["id"],
                              target_type="experience", target_id=eid)
        except Exception: pass
    return _dict(c,r)
def delete(member,eid):
    c,r=_get(member,eid)
    if r["author_id"]!=member["id"]: raise p0.P0Error(403,"Only yours","Only the person who created this can remove it.")
    c.execute("UPDATE family_experiences SET deleted_at=? WHERE id=?",(p0._iso(),eid)); c.commit()
    return {"deleted":True}
ACTIVITY_TYPES=("message","experience","memory","event")
def activity(member,limit=50,types=None,kind=None,cursor=""):
    """Main Family World feed from real family data only.

    Types: message (only conversations this member is part of — private
    messages never enter a shared feed), experience, memory, event.
    Filter by types/kind; cursor pagination (created_at|id), newest
    first, duplicates suppressed by (type,id)."""
    limit=max(1,min(int(limit or 50),200))
    wanted=None
    if types:
        wanted={t.strip() for t in str(types).split(",") if t.strip()}
        bad=wanted-set(ACTIVITY_TYPES)
        if bad: raise p0.P0Error(422,"Please check","That activity type is not known.")
    fetch=500
    c=p0.connect(); out=[]; seen=set()
    def add(item):
        key=(item["type"],item["id"])
        if key in seen: return
        if wanted and item["type"] not in wanted: return
        if kind and item.get("kind")!=kind: return
        seen.add(key); out.append(item)
    if not wanted or "message" in wanted:
        for r in c.execute("SELECT * FROM messages WHERE family_id=? AND (sender_id=? OR recipient_id=?) ORDER BY created_at DESC LIMIT ?",(member["family_id"],member["id"],member["id"],fetch)):
            add({"type":"message","id":r["id"],"kind":r["kind"],"sender_id":r["sender_id"],"created_at":r["created_at"],"preview":(r["body"] or r["transcript"] or "")[:120],"read":bool(r["read_at"]) if r["recipient_id"]==member["id"] else True})
    if not wanted or "experience" in wanted:
        for it in list_items(member)[:fetch]:
            add({"type":"experience","id":it["id"],"kind":it["kind"],"sender_id":it["author_id"],"created_at":it["created_at"],"preview":(it["title"] or it["body"])[:120],"responses":len(it["responses"])})
    if not wanted or "memory" in wanted:
        for r in c.execute("SELECT * FROM family_memories WHERE family_id=? AND deleted_at IS NULL AND (owner_id=? OR visibility='family') ORDER BY created_at DESC LIMIT ?",(member["family_id"],member["id"],fetch)):
            add({"type":"memory","id":r["id"],"kind":"memory","sender_id":r["owner_id"],"created_at":r["created_at"],"preview":(r["title"] or "")[:120]})
    if not wanted or "event" in wanted:
        try:
            from app.services import calendar as _cal
            for e in _cal.list_events(member,limit=fetch)["events"]:
                add({"type":"event","id":e["id"],"kind":e["kind"],"sender_id":e["creator_id"],"created_at":e["created_at"],"preview":e["title"][:120],"next_occurrence":e["next_occurrence"],"days_until":e["days_until"]})
        except Exception:
            pass  # feed still works if calendar tables are not ready
    out.sort(key=lambda x:(x["created_at"],x["id"]),reverse=True)
    if cursor:
        ts,_,cid=str(cursor).partition("|")
        out=[x for x in out if (x["created_at"],x["id"])<(ts,cid)]
    page=out[:limit]
    return {"activity":page,"types":list(ACTIVITY_TYPES),
      "next_cursor":(page[-1]["created_at"]+"|"+page[-1]["id"]) if len(out)>limit and page else None,
      "has_more":len(out)>limit,"unread_messages":p0.unread(member)["total"],"demo":False}
