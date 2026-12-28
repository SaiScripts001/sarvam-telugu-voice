"""General AI foundation (Phase 1).

Separate from Family Memory: ai_* tables hold only general-AI chats,
never family messages/memories. Provider abstraction lets Sarvam be
swapped later. Keys are passed per-request (visitor session or server
env) and never stored or logged.
"""
import hashlib, os, uuid
from abc import ABC, abstractmethod
from app.services import p0
from app.services.sarvam import SarvamNotConfigured, _client, LLM_MODEL, retry_call

SYSTEM = ("You are Anvaya AI, a helpful general assistant for reasoning, "
 "writing, coding, learning and problem-solving. Reply in the user's "
 "language. Never invent family memories or claim you sent messages or "
 "performed actions; actions need the user's approval in the app.")

class AIError(Exception):
    def __init__(self,status,title,message):
        self.status=status;self.title=title;self.message=message
    def payload(self): return {"error":{"title":self.title,"message":self.message,"retry":self.status>=500 or self.status==429},"live":False}

class Provider(ABC):
    name="abstract"; model=None
    @abstractmethod
    def complete(self,messages,api_key): ...
    def stream(self,messages,api_key):
        # Default: chunk a completed reply. Providers with native
        # streaming can override; UI still receives SSE deltas.
        text=self.complete(messages,api_key)["reply"]
        for i in range(0,len(text),24): yield text[i:i+24]

class SarvamProvider(Provider):
    name="sarvam"; model=LLM_MODEL
    def complete(self,messages,api_key):
        if not (api_key or os.environ.get("SARVAM_API_KEY")):
            raise SarvamNotConfigured("No Sarvam key configured")
        r=retry_call(lambda: _client(api_key).chat.completions_v2(model=LLM_MODEL,
            messages=[{"role":"system","content":SYSTEM},*messages],temperature=0.6))
        reply=r.choices[0].message.content
        if not reply: raise RuntimeError("Empty AI reply")
        return {"reply":reply,"model":LLM_MODEL,"provider":self.name}

_provider=SarvamProvider()
def set_provider(p):  # tests / future providers
    global _provider; _provider=p
def get_provider(): return _provider

def _init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS ai_conversations(id TEXT PRIMARY KEY,owner_id TEXT NOT NULL,title TEXT DEFAULT 'New chat',created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ai_messages(id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL REFERENCES ai_conversations(id),role TEXT NOT NULL,content TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_ai_owner ON ai_conversations(owner_id,updated_at);
    CREATE INDEX IF NOT EXISTS idx_ai_msgs ON ai_messages(conversation_id,created_at);
    """);c.commit()

def owner_id(member=None,session=None):
    if member is not None: return "member:"+member["id"]
    if session: return "guest:"+hashlib.sha256(session.encode()).hexdigest()[:32]
    raise AIError(401,"Please connect first","Create or join your family, or connect your own Sarvam key, to use Anvaya AI.")

def create_conversation(owner,title="New chat"):
    c=p0.connect();_init(c);cid=uuid.uuid4().hex;now=p0._iso()
    c.execute("INSERT INTO ai_conversations VALUES(?,?,?,?,?)",(cid,owner,(title or "New chat")[:80],now,now));c.commit()
    return {"id":cid,"title":(title or "New chat")[:80],"created_at":now,"updated_at":now}

def list_conversations(owner):
    c=p0.connect();_init(c)
    return [dict(r) for r in c.execute("SELECT id,title,created_at,updated_at FROM ai_conversations WHERE owner_id=? ORDER BY updated_at DESC LIMIT 100",(owner,))]

def _conv(c,owner,cid):
    r=c.execute("SELECT * FROM ai_conversations WHERE id=? AND owner_id=?",(cid,owner)).fetchone()
    if not r: raise AIError(404,"Chat not found","That chat was not found.")
    return r

def get_conversation(owner,cid):
    c=p0.connect();_init(c);r=_conv(c,owner,cid)
    msgs=[dict(m) for m in c.execute("SELECT id,role,content,created_at FROM ai_messages WHERE conversation_id=? ORDER BY created_at",(cid,))]
    return {"id":r["id"],"title":r["title"],"messages":msgs}

def delete_conversation(owner,cid):
    c=p0.connect();_init(c);_conv(c,owner,cid)
    c.execute("DELETE FROM ai_messages WHERE conversation_id=?",(cid,))
    c.execute("DELETE FROM ai_conversations WHERE id=?",(cid,));c.commit()
    return {"deleted":True}

def delete_all_conversations(owner):
    c=p0.connect();_init(c)
    ids=[r["id"] for r in c.execute("SELECT id FROM ai_conversations WHERE owner_id=?",(owner,))]
    for cid in ids: c.execute("DELETE FROM ai_messages WHERE conversation_id=?",(cid,))
    cur=c.execute("DELETE FROM ai_conversations WHERE owner_id=?",(owner,));c.commit()
    return {"deleted":cur.rowcount}

def _history(c,cid):
    return [{"role":m["role"],"content":m["content"]} for m in
      c.execute("SELECT role,content FROM ai_messages WHERE conversation_id=? ORDER BY created_at DESC LIMIT 20",(cid,))][::-1]

def _save(c,cid,role,content):
    c.execute("INSERT INTO ai_messages VALUES(?,?,?,?,?)",(uuid.uuid4().hex,cid,role,content,p0._iso()))
    c.execute("UPDATE ai_conversations SET updated_at=? WHERE id=?",(p0._iso(),cid));c.commit()

def prepare(owner,cid,message):
    message=(message or "").strip()
    if not message: raise AIError(422,"Write something first","Please type your question.")
    if len(message)>8000: raise AIError(422,"Too long","Please shorten your message.")
    c=p0.connect();_init(c)
    if not cid: cid=create_conversation(owner,message[:60])["id"]
    else: _conv(c,owner,cid)
    _save(c,cid,"user",message)
    return cid,_history(c,cid)

def finish(cid,reply):
    c=p0.connect();_init(c);_save(c,cid,"assistant",reply)

def _rollback_user(cid):
    # Provider failed: remove the just-saved user turn so a retry
    # does not duplicate it in history.
    c=p0.connect();_init(c)
    row=c.execute("SELECT id FROM ai_messages WHERE conversation_id=? AND role='user' ORDER BY created_at DESC,rowid DESC LIMIT 1",(cid,)).fetchone()
    if row: c.execute("DELETE FROM ai_messages WHERE id=?",(row["id"],));c.commit()
def chat(owner,cid,message,api_key,personal_context=None):
    cid,history=prepare(owner,cid,message)
    if personal_context:
        # Approved personal memory only; never family/private data.
        history=[{"role":"system","content":personal_context},*history]
    try: result=get_provider().complete(history,api_key)
    except Exception: _rollback_user(cid); raise
    finish(cid,result["reply"])
    return {"conversation_id":cid,**result,"live":True,"demo":False}

def stream_chat(owner,cid,message,api_key,personal_context=None):
    cid,history=prepare(owner,cid,message)
    if personal_context:
        history=[{"role":"system","content":personal_context},*history]
    yield {"type":"meta","conversation_id":cid,"provider":get_provider().name,"model":get_provider().model}
    parts=[]
    try:
        for delta in get_provider().stream(history,api_key):
            parts.append(delta); yield {"type":"delta","text":delta}
    except Exception: _rollback_user(cid); raise
    reply="".join(parts)
    if not reply: _rollback_user(cid); raise RuntimeError("Empty AI reply")
    finish(cid,reply)
    yield {"type":"done","conversation_id":cid,"live":True}
