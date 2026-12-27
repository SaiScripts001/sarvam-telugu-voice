"""P0 real two-device family voice communication.

Persistent SQLite identity + local media storage for hackathon /
self-host use. Production should move to Postgres + object storage
(Supabase or equivalent) — see docs/P0-REAL-VOICE.md. Auth tokens and
invitation codes are stored only as SHA-256 hashes. Sarvam keys are
never stored here.
"""
import hashlib, os, secrets, sqlite3, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

def _now(): return datetime.now(timezone.utc)
def _iso(dt=None): return (dt or _now()).isoformat()
def _hash(v): return hashlib.sha256(v.encode()).hexdigest()
def db_path():
    p = Path(os.environ.get("ANVAYA_DB_PATH") or Path(__file__).resolve().parents[2] / "data" / "anvaya.db")
    p.parent.mkdir(parents=True, exist_ok=True); return p
def media_dir():
    p = Path(os.environ.get("ANVAYA_MEDIA_DIR") or Path(__file__).resolve().parents[2] / "data" / "media")
    p.mkdir(parents=True, exist_ok=True); return p
def connect():
    c = sqlite3.connect(db_path()); c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA journal_mode=WAL")
    init(c); return c
def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS families(id TEXT PRIMARY KEY,name TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS members(id TEXT PRIMARY KEY,family_id TEXT NOT NULL REFERENCES families(id),name TEXT NOT NULL,relationship TEXT DEFAULT '',language_code TEXT DEFAULT 'en-IN',created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,member_id TEXT NOT NULL REFERENCES members(id),device_label TEXT DEFAULT '',expires_at TEXT NOT NULL,revoked INTEGER DEFAULT 0,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS invitations(id TEXT PRIMARY KEY,family_id TEXT NOT NULL REFERENCES families(id),code_hash TEXT UNIQUE NOT NULL,created_by TEXT NOT NULL,expires_at TEXT NOT NULL,revoked INTEGER DEFAULT 0,used_by TEXT,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,sender_id TEXT NOT NULL,recipient_id TEXT NOT NULL,kind TEXT NOT NULL,body TEXT DEFAULT '',language_code TEXT DEFAULT 'en-IN',audio_name TEXT,audio_mime TEXT,transcript TEXT,transcript_language TEXT,translation TEXT,translation_language TEXT,reply_to TEXT,created_at TEXT NOT NULL,read_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_msg_recipient ON messages(recipient_id,created_at);
    CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(sender_id,recipient_id,created_at);
    """); c.commit()

class P0Error(Exception):
    def __init__(self, status, title, message):
        self.status=status; self.title=title; self.message=message
    def payload(self): return {"error":{"title":self.title,"message":self.message,"retry":self.status<500}}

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
    c.execute("INSERT INTO members VALUES(?,?,?,?,?,?)",(mid,inv["family_id"],name.strip()[:80],relationship[:60],language,_iso()))
    c.execute("UPDATE invitations SET used_by=? WHERE id=?",(mid,inv["id"])); c.commit()
    tok,exp=_token(c,mid,device); m=c.execute("SELECT * FROM members WHERE id=?",(mid,)).fetchone()
    fam=c.execute("SELECT * FROM families WHERE id=?",(inv["family_id"],)).fetchone()
    return {"family":{"id":fam["id"],"name":fam["name"]},"member":member_dict(m),"token":tok,"expires_at":exp,"demo":False}
def members(member):
    c=connect(); return [member_dict(r) for r in c.execute("SELECT * FROM members WHERE family_id=? ORDER BY created_at",(member["family_id"],))]
def _recipient(c,member,rid):
    r=c.execute("SELECT * FROM members WHERE id=? AND family_id=?",(rid,member["family_id"])).fetchone()
    if not r: raise P0Error(404,"Not found","That family member was not found.")
    return r
def msg_dict(r):
    return {"id":r["id"],"family_id":r["family_id"],"sender_id":r["sender_id"],"recipient_id":r["recipient_id"],"kind":r["kind"],"body":r["body"],"language_code":r["language_code"],"has_audio":bool(r["audio_name"]),"audio_url":f"/p0/messages/{r['id']}/audio" if r["audio_name"] else None,"transcript":r["transcript"],"transcript_language":r["transcript_language"],"translation":r["translation"],"translation_language":r["translation_language"],"reply_to":r["reply_to"],"created_at":r["created_at"],"read_at":r["read_at"],"demo":False}
def create_message(member,recipient_id,kind,body="",language="en-IN",audio=None,mime=None,reply_to=None):
    c=connect(); _recipient(c,member,recipient_id)
    if reply_to:
        r=c.execute("SELECT * FROM messages WHERE id=? AND family_id=?",(reply_to,member["family_id"])).fetchone()
        if not r: raise P0Error(404,"Not found","That message was not found.")
    mid=uuid.uuid4().hex; audio_name=None
    if kind=="voice":
        if not audio: raise P0Error(422,"Recording needed","Please record your voice first.")
        ext={ "audio/webm":".webm","audio/ogg":".ogg","audio/mpeg":".mp3","audio/wav":".wav","audio/x-wav":".wav","audio/mp4":".m4a","audio/aac":".aac"}.get((mime or "").split(";")[0].strip())
        if not ext: raise P0Error(415,"Voice format not supported","Please record again in this browser.")
        if len(audio)>25*1024*1024: raise P0Error(413,"Recording too long","Please keep it under a few minutes.")
        audio_name=mid+ext; (media_dir()/audio_name).write_bytes(audio)
    elif kind=="text":
        if not body.strip(): raise P0Error(422,"Message needed","Please write your message first.")
    else: raise P0Error(422,"Please check","Message type is not supported.")
    c.execute("INSERT INTO messages(id,family_id,sender_id,recipient_id,kind,body,language_code,audio_name,audio_mime,reply_to,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
      (mid,member["family_id"],member["id"],recipient_id,kind,body.strip()[:4000],language,audio_name,mime,reply_to,_iso())); c.commit()
    return msg_dict(c.execute("SELECT * FROM messages WHERE id=?",(mid,)).fetchone())
def inbox(member):
    c=connect(); rows=c.execute("SELECT * FROM messages WHERE recipient_id=? OR sender_id=? ORDER BY created_at DESC LIMIT 200",(member["id"],member["id"])).fetchall()
    return [msg_dict(r) for r in rows]
def history(member,other_id):
    c=connect(); _recipient(c,member,other_id)
    rows=c.execute("SELECT * FROM messages WHERE family_id=? AND ((sender_id=? AND recipient_id=?) OR (sender_id=? AND recipient_id=?)) ORDER BY created_at",(member["family_id"],member["id"],other_id,other_id,member["id"])).fetchall()
    c.execute("UPDATE messages SET read_at=? WHERE recipient_id=? AND sender_id=? AND read_at IS NULL",(_iso(),member["id"],other_id)); c.commit()
    return [msg_dict(r) for r in rows]
def get_message(member,mid):
    c=connect(); r=c.execute("SELECT * FROM messages WHERE id=? AND family_id=? AND (sender_id=? OR recipient_id=?)",(mid,member["family_id"],member["id"],member["id"])).fetchone()
    if not r: raise P0Error(404,"Not found","That message was not found.")
    return r
def audio_path(member,mid):
    r=get_message(member,mid)
    if not r["audio_name"]: raise P0Error(404,"No recording","That message has no voice recording.")
    p=media_dir()/Path(r["audio_name"]).name
    if not p.exists(): raise P0Error(404,"Recording unavailable","The original recording could not be found.")
    return p, r["audio_mime"] or "audio/webm", r
def update_message(member,mid,**fields):
    get_message(member,mid); c=connect()
    allowed={k:v for k,v in fields.items() if k in ("transcript","transcript_language","translation","translation_language")}
    if allowed:
        c.execute("UPDATE messages SET "+",".join(f"{k}=?" for k in allowed)+" WHERE id=?",(*allowed.values(),mid)); c.commit()
    return msg_dict(c.execute("SELECT * FROM messages WHERE id=?",(mid,)).fetchone())
