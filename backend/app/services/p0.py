"""P0 real two-device family voice communication.

Persistent SQLite identity + local media storage for hackathon /
self-host use. Production should move to Postgres + object storage
(Supabase or equivalent) — see docs/P0-REAL-VOICE.md. Auth tokens and
invitation codes are stored only as SHA-256 hashes. Sarvam keys are
never stored here.
"""
import hashlib, os, secrets, uuid
from app.services import db as _db, storage as _storage
from datetime import datetime, timedelta, timezone
from pathlib import Path

def _now(): return datetime.now(timezone.utc)
def _iso(dt=None): return (dt or _now()).isoformat()
def _hash(v): return hashlib.sha256(v.encode()).hexdigest()
def db_path(): return _db.sqlite_path()
def media_dir(): return _storage.media_dir()
def connect():
    c=_db.connect(); init(c); return c
def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS families(id TEXT PRIMARY KEY,name TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS members(id TEXT PRIMARY KEY,family_id TEXT NOT NULL REFERENCES families(id),name TEXT NOT NULL,relationship TEXT DEFAULT '',language_code TEXT DEFAULT 'en-IN',created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,member_id TEXT NOT NULL REFERENCES members(id),device_label TEXT DEFAULT '',expires_at TEXT NOT NULL,revoked INTEGER DEFAULT 0,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS invitations(id TEXT PRIMARY KEY,family_id TEXT NOT NULL REFERENCES families(id),code_hash TEXT UNIQUE NOT NULL,created_by TEXT NOT NULL,expires_at TEXT NOT NULL,revoked INTEGER DEFAULT 0,used_by TEXT,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,sender_id TEXT NOT NULL,recipient_id TEXT NOT NULL,kind TEXT NOT NULL,body TEXT DEFAULT '',language_code TEXT DEFAULT 'en-IN',audio_name TEXT,audio_mime TEXT,transcript TEXT,transcript_language TEXT,translation TEXT,translation_language TEXT,reply_to TEXT,created_at TEXT NOT NULL,read_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_msg_recipient ON messages(recipient_id,created_at);
    CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(sender_id,recipient_id,created_at);

    CREATE TABLE IF NOT EXISTS family_memories(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,owner_id TEXT NOT NULL,message_id TEXT NOT NULL,title TEXT DEFAULT '',visibility TEXT DEFAULT 'private',created_at TEXT NOT NULL,deleted_at TEXT);
    CREATE TABLE IF NOT EXISTS memory_shares(memory_id TEXT NOT NULL,member_id TEXT NOT NULL,granted_by TEXT NOT NULL,created_at TEXT NOT NULL,revoked_at TEXT,PRIMARY KEY(memory_id,member_id));
    CREATE TABLE IF NOT EXISTS memory_collections(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,owner_id TEXT NOT NULL,name TEXT NOT NULL,created_at TEXT NOT NULL,deleted_at TEXT);
    CREATE TABLE IF NOT EXISTS collection_memories(collection_id TEXT NOT NULL,memory_id TEXT NOT NULL,PRIMARY KEY(collection_id,memory_id));
    CREATE TABLE IF NOT EXISTS voice_profiles(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,owner_id TEXT NOT NULL,provider_voice_id TEXT NOT NULL,name TEXT NOT NULL,language_code TEXT DEFAULT 'en-IN',status TEXT DEFAULT 'active',consent_version TEXT NOT NULL,consent_at TEXT NOT NULL,created_at TEXT NOT NULL,revoked_at TEXT);
    CREATE TABLE IF NOT EXISTS push_subscriptions(id TEXT PRIMARY KEY,member_id TEXT NOT NULL,family_id TEXT NOT NULL,endpoint TEXT NOT NULL,endpoint_hash TEXT UNIQUE NOT NULL,p256dh TEXT NOT NULL,auth TEXT NOT NULL,created_at TEXT NOT NULL,revoked_at TEXT,last_error TEXT);
    CREATE TABLE IF NOT EXISTS notification_prefs(member_id TEXT PRIMARY KEY,messages INTEGER DEFAULT 1,reminders INTEGER DEFAULT 1,digest INTEGER DEFAULT 1,task_updates INTEGER DEFAULT 1,show_preview INTEGER DEFAULT 0,updated_at TEXT);
    CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,recipient_id TEXT NOT NULL,category TEXT NOT NULL,title TEXT NOT NULL,body TEXT DEFAULT '',url TEXT DEFAULT '/',dedupe_key TEXT UNIQUE,created_at TEXT NOT NULL,read_at TEXT,delivery_status TEXT DEFAULT 'recorded');
    CREATE INDEX IF NOT EXISTS idx_notif_recipient ON notifications(recipient_id,created_at);
    CREATE INDEX IF NOT EXISTS idx_members_family ON members(family_id);
    CREATE INDEX IF NOT EXISTS idx_tokens_member ON tokens(member_id);
    CREATE INDEX IF NOT EXISTS idx_msg_family_created ON messages(family_id,created_at);
    CREATE INDEX IF NOT EXISTS idx_mem_owner ON family_memories(owner_id,deleted_at);
    CREATE INDEX IF NOT EXISTS idx_voice_owner ON voice_profiles(owner_id,status);
    CREATE TABLE IF NOT EXISTS family_experiences(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,author_id TEXT NOT NULL,kind TEXT NOT NULL,title TEXT DEFAULT '',body TEXT DEFAULT '',visibility TEXT DEFAULT 'family',recipient_id TEXT,meta TEXT DEFAULT '{}',created_at TEXT NOT NULL,deleted_at TEXT);
    CREATE TABLE IF NOT EXISTS experience_responses(id TEXT PRIMARY KEY,experience_id TEXT NOT NULL,family_id TEXT NOT NULL,author_id TEXT NOT NULL,body TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_exp_family ON family_experiences(family_id,kind,created_at);
    CREATE TABLE IF NOT EXISTS message_reads(message_id TEXT NOT NULL,member_id TEXT NOT NULL,read_at TEXT NOT NULL,PRIMARY KEY(message_id,member_id));
    CREATE TABLE IF NOT EXISTS digest_schedules(member_id TEXT PRIMARY KEY,family_id TEXT NOT NULL,weekday INTEGER DEFAULT 6,time_local TEXT DEFAULT '09:00',enabled INTEGER DEFAULT 1,last_run TEXT,created_at TEXT NOT NULL);
    """); c.commit()
    # Additive cross-modal / Family Circle columns (backward-compatible).
    for _col,_ddl in (("scope","TEXT DEFAULT 'direct'"),("client_id","TEXT"),
                      ("duration_ms","INTEGER"),("deleted_at","TEXT"),("delivered_at","TEXT")):
        try: c.execute(f"ALTER TABLE messages ADD COLUMN {_col} {_ddl}"); c.commit()
        except Exception: c.rollback()
    for _col,_ddl in (("sender_id","TEXT"),("target_type","TEXT"),("target_id","TEXT"),
                      ("message_id","TEXT"),("reply_to","TEXT"),("scope","TEXT"),
                      ("conversation_id","TEXT")):
        try: c.execute(f"ALTER TABLE notifications ADD COLUMN {_col} {_ddl}"); c.commit()
        except Exception: c.rollback()
    try:
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_msg_client ON messages(sender_id,client_id) WHERE client_id IS NOT NULL")
        c.execute("CREATE INDEX IF NOT EXISTS idx_msg_scope ON messages(family_id,scope,created_at)")
        c.commit()
    except Exception: c.rollback()

class P0Error(Exception):
    def __init__(self, status, title, message, category=None, retry=None):
        self.status=status; self.title=title; self.message=message
        self.category=category
        self.retry=(status>=500 or status==429) if retry is None else retry
    def payload(self):
        out={"error":{"title":self.title,"message":self.message,"retry":self.retry}}
        if self.category: out["category"]=self.category
        return out

def _token(c, member_id, device=""):
    raw = secrets.token_urlsafe(32)
    exp = _now()+timedelta(days=int(os.environ.get("ANVAYA_TOKEN_DAYS","30")))
    c.execute("INSERT INTO tokens VALUES(?,?,?,?,0,?)",(_hash(raw),member_id,device[:80],_iso(exp),_iso())); c.commit()
    return raw, _iso(exp)
def member_dict(r): return {"id":r["id"],"family_id":r["family_id"],"name":r["name"],"relationship":r["relationship"],"language_code":r["language_code"]}
def create_family(family_name, name, relationship="", language="en-IN", device=""):
    if not family_name.strip() or not name.strip(): raise P0Error(422,"Please check","Family name and your name are needed.")
    c=connect(); fid=uuid.uuid4().hex; mid=uuid.uuid4().hex
    c.execute("INSERT INTO families VALUES(?,?,?)",(fid,family_name.strip()[:100],_iso()))
    c.execute("INSERT INTO members VALUES(?,?,?,?,?,?)",(mid,fid,name.strip()[:80],relationship[:60],language,_iso())); c.commit()
    tok,exp=_token(c,mid,device); m=c.execute("SELECT * FROM members WHERE id=?",(mid,)).fetchone()
    return {"family":{"id":fid,"name":family_name.strip()},"member":member_dict(m),"token":tok,"expires_at":exp,"demo":False}
def auth(token):
    if not token: raise P0Error(401,"Please sign in","Your family session is needed.")
    c=connect(); r=c.execute("SELECT m.*,t.expires_at,t.revoked FROM tokens t JOIN members m ON m.id=t.member_id WHERE t.hash=?",(_hash(token),)).fetchone()
    if not r or r["revoked"] or r["expires_at"]<_iso(): raise P0Error(401,"Please sign in again","Your family session has ended.")
    return r
def logout(token):
    c=connect(); c.execute("UPDATE tokens SET revoked=1 WHERE hash=?",(_hash(token or ""),)); c.commit(); return {"signed_out":True}
def rotate_token(token):
    """Revoke presented token, issue fresh one (limits stolen-token window)."""
    m=auth(token); c=connect()
    c.execute("UPDATE tokens SET revoked=1 WHERE hash=?",(_hash(token),)); c.commit()
    tok,exp=_token(c,m["id"],"rotated")
    return {"token":tok,"expires_at":exp,"member":member_dict(m),"demo":False}
def revoke_all_tokens(token):
    m=auth(token); c=connect()
    cur=c.execute("UPDATE tokens SET revoked=1 WHERE member_id=? AND revoked=0",(m["id"],)); c.commit()
    return {"signed_out_everywhere":True,"revoked":cur.rowcount}
def sessions(token):
    m=auth(token); c=connect(); cur=_hash(token)
    rows=c.execute("SELECT hash,device_label,created_at,expires_at FROM tokens WHERE member_id=? AND revoked=0 AND expires_at>? ORDER BY created_at",(m["id"],_iso())).fetchall()
    return [{"device_label":r["device_label"],"created_at":r["created_at"],"expires_at":r["expires_at"],"current":r["hash"]==cur} for r in rows]
def create_invite(member, hours=72):
    c=connect(); code="-".join(secrets.token_hex(2).upper() for _ in range(3)); iid=uuid.uuid4().hex
    exp=_now()+timedelta(hours=max(1,min(hours,720)))
    c.execute("INSERT INTO invitations VALUES(?,?,?,?,?,0,NULL,?)",(iid,member["family_id"],_hash(code),member["id"],_iso(exp),_iso())); c.commit()
    return {"invitation_id":iid,"code":code,"expires_at":_iso(exp),"demo":False}
def revoke_invite(member, iid):
    c=connect(); cur=c.execute("UPDATE invitations SET revoked=1 WHERE id=? AND family_id=?",(iid,member["family_id"])); c.commit()
    if not cur.rowcount: raise P0Error(404,"Not found","That invitation was not found.")
    return {"revoked":True}
def join(code,name,relationship="",language="en-IN",device=""):
    if not name.strip(): raise P0Error(422,"Please check","Your name is needed.")
    c=connect(); inv=c.execute("SELECT * FROM invitations WHERE code_hash=?",(_hash((code or "").strip().upper()),)).fetchone()
    if not inv or inv["revoked"] or inv["used_by"] or inv["expires_at"]<_iso():
        raise P0Error(410,"Invitation not available","That invitation has expired, was used, or was taken back. Please ask your family for a new one.")
    mid=uuid.uuid4().hex
    # Atomic claim: only one join can win a single-use invitation,
    # even if two devices submit the same code at the same moment.
    cur=c.execute("UPDATE invitations SET used_by=? WHERE id=? AND used_by IS NULL AND revoked=0",(mid,inv["id"]))
    if not cur.rowcount:
        c.rollback(); raise P0Error(410,"Invitation not available","That invitation has expired, was used, or was taken back. Please ask your family for a new one.")
    c.execute("INSERT INTO members VALUES(?,?,?,?,?,?)",(mid,inv["family_id"],name.strip()[:80],relationship[:60],language,_iso())); c.commit()
    tok,exp=_token(c,mid,device); m=c.execute("SELECT * FROM members WHERE id=?",(mid,)).fetchone()
    fam=c.execute("SELECT * FROM families WHERE id=?",(inv["family_id"],)).fetchone()
    return {"family":{"id":fam["id"],"name":fam["name"]},"member":member_dict(m),"token":tok,"expires_at":exp,"demo":False}
def members(member):
    c=connect(); return [member_dict(r) for r in c.execute("SELECT * FROM members WHERE family_id=? ORDER BY created_at",(member["family_id"],))]
def _recipient(c,member,rid):
    r=c.execute("SELECT * FROM members WHERE id=? AND family_id=?",(rid,member["family_id"])).fetchone()
    if not r: raise P0Error(404,"Not found","That family member was not found.")
    return r
def _visible_sql(alias=""):
    a=alias+"." if alias else ""
    return f"({a}sender_id=? OR {a}recipient_id=? OR ({a}scope='circle' AND {a}family_id=?))"
def _preview(r):
    if r is None: return None
    deleted=bool(r.get("deleted_at")) if isinstance(r,dict) else bool(r["deleted_at"])
    return {"id":r["id"],"sender_id":r["sender_id"],"kind":r["kind"],
            "scope":r["scope"] or "direct","deleted":deleted,"ai_generated":bool(r["ai_generated"]) if "ai_generated" in r.keys() else False,
            "body":"" if deleted else (r["body"] or "")[:200],
            "has_audio":bool(r["audio_name"]) and not deleted,
            "audio_url":f"/p0/messages/{r['id']}/audio" if r["audio_name"] and not deleted else None,
            "transcript":None if deleted else r["transcript"],
            "created_at":r["created_at"]}
def msg_dict(r, reply=None, read_by=None):
    deleted=bool(r["deleted_at"])
    out={"id":r["id"],"family_id":r["family_id"],"sender_id":r["sender_id"],"recipient_id":r["recipient_id"],
    "scope":r["scope"] or "direct","kind":r["kind"],"body":"" if deleted else r["body"],
    "language_code":r["language_code"],"has_audio":bool(r["audio_name"]) and not deleted,
    "audio_url":f"/p0/messages/{r['id']}/audio" if r["audio_name"] and not deleted else None,
    "audio_mime":r["audio_mime"],"duration_ms":r["duration_ms"],
    "transcript":None if deleted else r["transcript"],"transcript_language":r["transcript_language"],
    "translation":None if deleted else r["translation"],"translation_language":r["translation_language"],
    "reply_to":r["reply_to"],"reply_to_message":reply,"client_id":r["client_id"],
    "deleted":deleted,"ai_generated":bool(r["ai_generated"]) if "ai_generated" in r.keys() else False,"created_at":r["created_at"],"read_at":r["read_at"],
    "delivered_at":r["delivered_at"],"status":"read" if r["read_at"] else ("delivered" if r["delivered_at"] else "sent"),"demo":False}
    if read_by is not None: out["read_by"]=read_by
    return out
def _enrich(c, member, rows):
    """Attach quoted-original previews + circle read_by, permission-safe:
    a preview is only attached when the original is visible to member."""
    out=[]
    for r in rows:
        reply=None
        if r["reply_to"]:
            o=c.execute("SELECT * FROM messages WHERE id=? AND family_id=? AND "+_visible_sql(),
                        (r["reply_to"],member["family_id"],member["id"],member["id"],member["family_id"])).fetchone()
            reply=_preview(o) if o else {"id":r["reply_to"],"deleted":True,"body":"","has_audio":False,"kind":"text","sender_id":"","scope":r["scope"] or "direct","transcript":None,"audio_url":None,"created_at":""}
        read_by=None
        if (r["scope"] or "direct")=="circle":
            read_by=[x["member_id"] for x in c.execute("SELECT member_id FROM message_reads WHERE message_id=?",(r["id"],))]
        out.append(msg_dict(r,reply,read_by))
    return out
def create_message(member,recipient_id="",kind="text",body="",language="en-IN",audio=None,mime=None,reply_to=None,scope="direct",client_id=None,duration_ms=None):
    """Direct or Family Circle message; any kind may reply to any kind
    (text<->voice cross-modal). Reply scope must match the original;
    direct replies must go to the other participant."""
    c=connect(); scope=(scope or "direct").strip().lower()
    if scope not in ("direct","circle"): raise P0Error(422,"Please check","Conversation type is not supported.")
    client_id=(str(client_id).strip()[:80] or None) if client_id else None
    if client_id:  # idempotent retry / duplicate-send prevention
        prev=c.execute("SELECT * FROM messages WHERE sender_id=? AND client_id=?",(member["id"],client_id)).fetchone()
        if prev: return _enrich(c,member,[prev])[0]
    orig=None
    if reply_to:
        orig=c.execute("SELECT * FROM messages WHERE id=? AND family_id=? AND "+_visible_sql(),
                       (reply_to,member["family_id"],member["id"],member["id"],member["family_id"])).fetchone()
        if not orig: raise P0Error(404,"Not found","That message was not found.")
        if (orig["scope"] or "direct")!=scope:
            raise P0Error(422,"Reply in the same conversation","Please reply where the original message was shared.")
    if scope=="circle":
        recipient_id=""
    else:
        if orig:
            other=orig["recipient_id"] if orig["sender_id"]==member["id"] else orig["sender_id"]
            if recipient_id and recipient_id!=other:
                raise P0Error(422,"Reply to the sender","A reply goes back to the person in this conversation.")
            recipient_id=other
        _recipient(c,member,recipient_id)
    if len((body or "").strip())>4000: raise P0Error(422,"Message too long","Please keep it under 4000 characters — send it in two parts if needed.")
    mid=uuid.uuid4().hex; audio_name=None
    if kind=="voice":
        if not audio: raise P0Error(422,"Recording needed","Please record your voice first.")
        ext={ "audio/webm":".webm","audio/ogg":".ogg","audio/mpeg":".mp3","audio/wav":".wav","audio/x-wav":".wav","audio/mp4":".m4a","audio/aac":".aac"}.get((mime or "").split(";")[0].strip())
        if not ext: raise P0Error(415,"Voice format not supported","Please record again in this browser.")
        if len(audio)>25*1024*1024: raise P0Error(413,"Recording too long","Please keep it under a few minutes.")
        audio_name=mid+ext; _storage.put(audio_name,audio,mime)
    elif kind=="text":
        if not body.strip(): raise P0Error(422,"Message needed","Please write your message first.")
    else: raise P0Error(422,"Please check","Message type is not supported.")
    try:
        c.execute("INSERT INTO messages(id,family_id,sender_id,recipient_id,kind,body,language_code,audio_name,audio_mime,reply_to,created_at,scope,client_id,duration_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
          (mid,member["family_id"],member["id"],recipient_id,kind,body.strip(),language,audio_name,mime,reply_to,_iso(),scope,client_id,
           int(duration_ms) if duration_ms else None)); c.commit()
    except Exception:
        c.rollback()
        if client_id:  # concurrent duplicate retry won the race
            prev=c.execute("SELECT * FROM messages WHERE sender_id=? AND client_id=?",(member["id"],client_id)).fetchone()
            if prev: return _enrich(c,member,[prev])[0]
        raise
    msg=_enrich(c,member,[c.execute("SELECT * FROM messages WHERE id=?",(mid,)).fetchone()])[0]
    try:
        from app.services import notifications; notifications.notify_message(member,msg)
    except Exception: pass  # notifications never break messaging
    try:
        from app.services import personalisation
        personalisation.record_action(member,"voice_sent" if kind=="voice" else "message_sent",language)
    except Exception: pass  # action context never breaks messaging
    return msg
def _mark_delivered(c,member,rows):
    """Delivered = recipient device actually fetched it (sync/inbox/
    history/circle). Never set at send time; push is not delivery."""
    now=_iso(); changed=False
    for r in rows:
        if r["sender_id"]!=member["id"] and not r["delivered_at"]:
            c.execute("UPDATE messages SET delivered_at=? WHERE id=? AND delivered_at IS NULL",(now,r["id"])); changed=True
    if changed: c.commit()
def _page(rows,limit):
    """Rows fetched DESC limit+1 -> (chronological page, has_more, next_cursor)."""
    has=len(rows)>limit; rows=rows[:limit]
    cur=(rows[-1]["created_at"]+"|"+rows[-1]["id"]) if has and rows else ""
    return list(reversed(rows)),has,cur
def _before_clause(before):
    ts,_,lid=(before or "").partition("|"); ts=ts.replace(" ","+")  # URL-decoded +00:00
    if not ts: return "",()
    return " AND (created_at<? OR (created_at=? AND id<?))",(ts,ts,lid)

def circle_history(member,limit=200,before="",peek=False):
    """Family Circle, chronological page; before=cursor for older."""
    c=connect(); limit=max(1,min(int(limit or 200),500))
    bc,bp=_before_clause(before)
    rows=c.execute("SELECT * FROM messages WHERE family_id=? AND scope='circle'"+bc+" ORDER BY created_at DESC,id DESC LIMIT ?",
                   (member["family_id"],*bp,limit+1)).fetchall()
    rows,has,cur=_page(rows,limit); circle_history.page={"has_more":has,"next_cursor":cur}
    _mark_delivered(c,member,rows)
    rows=[c.execute("SELECT * FROM messages WHERE id=?",(r["id"],)).fetchone() for r in rows]
    if not peek:  # peek = notification arrival view; not yet read
        now=_iso()
        for r in rows:
            if r["sender_id"]!=member["id"]:
                try: c.execute("INSERT OR IGNORE INTO message_reads VALUES(?,?,?)",(r["id"],member["id"],now))
                except Exception: c.rollback()
        c.commit()
    return _enrich(c,member,rows)
def delete_message(member,mid):
    """Sender-only soft delete: replies keep a 'deleted' quoted preview,
    audio is removed from storage, other members see it as deleted."""
    c=connect(); r=c.execute("SELECT * FROM messages WHERE id=? AND family_id=?",(mid,member["family_id"])).fetchone()
    if not r or not (r["sender_id"]==member["id"] or r["recipient_id"]==member["id"] or (r["scope"] or "direct")=="circle"):
        raise P0Error(404,"Not found","That message was not found.")
    if r["sender_id"]!=member["id"]: raise P0Error(403,"Only the sender can delete","You can only delete your own messages.")
    if r["audio_name"]:
        try: _storage.delete(r["audio_name"])
        except Exception: pass
    c.execute("UPDATE messages SET deleted_at=?,body='',transcript=NULL,translation=NULL,audio_name=NULL WHERE id=?",(_iso(),mid)); c.commit()
    return _enrich(c,member,[c.execute("SELECT * FROM messages WHERE id=?",(mid,)).fetchone()])[0]
def unread(member):
    """Unread counts per sender + total, from real read_at state."""
    c=connect()
    rows=c.execute("SELECT sender_id,COUNT(*) n FROM messages WHERE recipient_id=? AND read_at IS NULL GROUP BY sender_id",(member["id"],)).fetchall()
    by={r["sender_id"]:r["n"] for r in rows}
    circle=c.execute("SELECT COUNT(*) n FROM messages m WHERE m.family_id=? AND m.scope='circle' AND m.sender_id<>? "
                     "AND NOT EXISTS(SELECT 1 FROM message_reads mr WHERE mr.message_id=m.id AND mr.member_id=?)",
                     (member["family_id"],member["id"],member["id"])).fetchone()["n"]
    return {"total":sum(by.values())+circle,"by_sender":by,"circle":circle,"demo":False}
def mark_read(member,other_id=None,message_ids=None):
    c=connect(); now=_iso()
    if message_ids:
        ids=[str(i) for i in list(message_ids)[:200]]
        if not ids: return {"marked":0,**unread(member)}
        cur=c.execute("UPDATE messages SET read_at=? WHERE recipient_id=? AND read_at IS NULL AND id IN (%s)"%",".join("?"*len(ids)),(now,member["id"],*ids))
        for i in ids:
            try: c.execute("INSERT OR IGNORE INTO message_reads SELECT id,?,? FROM messages WHERE id=? AND family_id=? AND scope='circle'",(member["id"],now,i,member["family_id"]))
            except Exception: c.rollback()
    elif other_id:
        _recipient(c,member,other_id)
        cur=c.execute("UPDATE messages SET read_at=? WHERE recipient_id=? AND sender_id=? AND read_at IS NULL",(now,member["id"],other_id))
    else:
        cur=c.execute("UPDATE messages SET read_at=? WHERE recipient_id=? AND read_at IS NULL",(now,member["id"],))
        try: c.execute("INSERT OR IGNORE INTO message_reads SELECT id,?,? FROM messages WHERE family_id=? AND scope='circle' AND sender_id<>?",(member["id"],now,member["family_id"],member["id"]))
        except Exception: c.rollback()
    c.commit(); return {"marked":cur.rowcount,**unread(member)}
def sync(member,since="",limit=200):
    """Incremental cross-device sync: messages involving this member
    created after the cursor (ISO timestamp), oldest first, plus the
    next cursor and live unread counts. Poll-based; no fake realtime."""
    c=connect(); limit=max(1,min(int(limit or 200),500))
    ts,_,last_id=(since or "").partition("|"); ts=ts.replace(" ","+")
    rows=c.execute("SELECT * FROM messages WHERE "+_visible_sql()+
                   " AND (created_at>? OR (created_at=? AND id>?)) ORDER BY created_at,id LIMIT ?",
                   (member["id"],member["id"],member["family_id"],ts,ts,last_id,limit)).fetchall()
    _mark_delivered(c,member,rows)
    rows=[c.execute("SELECT * FROM messages WHERE id=?",(r["id"],)).fetchone() for r in rows]
    msgs=_enrich(c,member,rows)
    return {"messages":msgs,"cursor":(msgs[-1]["created_at"]+"|"+msgs[-1]["id"]) if msgs else (since or ""),
            "has_more":len(msgs)==limit,"unread":unread(member),"demo":False}
def inbox(member,limit=200,before=""):
    c=connect(); limit=max(1,min(int(limit or 200),500)); bc,bp=_before_clause(before)
    rows=c.execute("SELECT * FROM messages WHERE "+_visible_sql()+bc+" ORDER BY created_at DESC,id DESC LIMIT ?",
                   (member["id"],member["id"],member["family_id"],*bp,limit+1)).fetchall()
    rows,has,cur=_page(rows,limit); inbox.page={"has_more":has,"next_cursor":cur}
    _mark_delivered(c,member,rows)
    return _enrich(c,member,[c.execute("SELECT * FROM messages WHERE id=?",(r["id"],)).fetchone() for r in rows])
def history(member,other_id,limit=200,before="",peek=False):
    c=connect(); _recipient(c,member,other_id); limit=max(1,min(int(limit or 200),500)); bc,bp=_before_clause(before)
    rows=c.execute("SELECT * FROM messages WHERE family_id=? AND scope='direct' AND ((sender_id=? AND recipient_id=?) OR (sender_id=? AND recipient_id=?))"+bc+" ORDER BY created_at DESC,id DESC LIMIT ?",
                   (member["family_id"],member["id"],other_id,other_id,member["id"],*bp,limit+1)).fetchall()
    rows,has,cur=_page(rows,limit); history.page={"has_more":has,"next_cursor":cur}
    _mark_delivered(c,member,rows)
    if not peek:  # peek = notification arrival view; not yet read
        c.execute("UPDATE messages SET read_at=?,delivered_at=COALESCE(delivered_at,?) WHERE recipient_id=? AND sender_id=? AND read_at IS NULL",(_iso(),_iso(),member["id"],other_id)); c.commit()
    return _enrich(c,member,[c.execute("SELECT * FROM messages WHERE id=?",(r["id"],)).fetchone() for r in rows])
def get_message(member,mid):
    c=connect(); r=c.execute("SELECT * FROM messages WHERE id=? AND family_id=? AND "+_visible_sql(),(mid,member["family_id"],member["id"],member["id"],member["family_id"])).fetchone()
    if not r: raise P0Error(404,"Not found","That message was not found.")
    return r
def audio_path(member,mid):
    r=get_message(member,mid)
    if not r["audio_name"]: raise P0Error(404,"No recording","That message has no voice recording.")
    if not _storage.exists(r["audio_name"]): raise P0Error(404,"Recording unavailable","The original recording could not be found.")
    return media_dir()/Path(r["audio_name"]).name, r["audio_mime"] or "audio/webm", r
def audio_bytes(member,mid):
    r=get_message(member,mid)
    if not r["audio_name"]: raise P0Error(404,"No recording","That message has no voice recording.")
    try: data=_storage.get(r["audio_name"])
    except Exception: raise P0Error(404,"Recording unavailable","The original recording could not be found.")
    return data, r["audio_mime"] or "audio/webm", r
def update_message(member,mid,**fields):
    get_message(member,mid); c=connect()
    allowed={k:v for k,v in fields.items() if k in ("transcript","transcript_language","translation","translation_language")}
    if allowed:
        c.execute("UPDATE messages SET "+",".join(f"{k}=?" for k in allowed)+" WHERE id=?",(*allowed.values(),mid)); c.commit()
    msg=msg_dict(c.execute("SELECT * FROM messages WHERE id=?",(mid,)).fetchone())
    try:
        from app.services import notifications; notifications.notify_message(member,msg)
    except Exception: pass  # notifications never break messaging
    return msg
