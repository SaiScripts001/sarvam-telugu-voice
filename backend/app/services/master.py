"""Master upgrade: voice prefs, text-to-voice, everyday family, timeline.
All member/family scoped; Sarvam honest NOT CONFIGURED without key."""
import hashlib,json,uuid
from datetime import date,datetime,timezone
from urllib.parse import quote
from app.services import p0
from app.services.sarvam import read_aloud_with_bulbul,SarvamNotConfigured,SarvamLanguageUnsupported
def _now(): return datetime.now(timezone.utc).isoformat()
def _id(): return uuid.uuid4().hex
LANGS=[("en-IN","English"),("te-IN","Telugu"),("hi-IN","Hindi"),("ta-IN","Tamil"),("kn-IN","Kannada"),("ml-IN","Malayalam"),("bn-IN","Bengali"),("gu-IN","Gujarati"),("mr-IN","Marathi"),("pa-IN","Punjabi"),("od-IN","Odia"),("ur-IN","Urdu")]
def capability_matrix():
    out=[]
    for code,name in LANGS:
        out.append({"code":code,"name":name,"ui":code not in("mr-IN","pa-IN"),"stt_saaras":True,
          "tts_bulbul":code not in("ur-IN",),"translate_mayura":code!="ur-IN",
          "translate_sarvam":True,"note":"Urdu TTS browser fallback" if code=="ur-IN" else ("UI English fallback; voice/translate supported" if code in("mr-IN","pa-IN") else "")})
    return out
def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS member_voice_prefs(member_id TEXT PRIMARY KEY,family_id TEXT,speaking_voice TEXT DEFAULT 'female',anvi_voice TEXT DEFAULT 'female',ui_language TEXT DEFAULT 'en-IN',spoken_language TEXT DEFAULT 'en-IN',phone TEXT DEFAULT '',anvi_speak INTEGER DEFAULT 1,updated_at TEXT);
    CREATE TABLE IF NOT EXISTS family_checkins(id TEXT PRIMARY KEY,family_id TEXT,member_id TEXT,status TEXT,note TEXT DEFAULT '',created_at TEXT);
    CREATE TABLE IF NOT EXISTS shared_list_items(id TEXT PRIMARY KEY,family_id TEXT,created_by TEXT,title TEXT,category TEXT DEFAULT 'groceries',assignee_id TEXT,done INTEGER DEFAULT 0,created_at TEXT,completed_at TEXT,completed_by TEXT);
    CREATE TABLE IF NOT EXISTS daily_answers(id TEXT PRIMARY KEY,family_id TEXT,member_id TEXT,day TEXT,question TEXT,answer TEXT,save_memory INTEGER DEFAULT 0,created_at TEXT,UNIQUE(family_id,member_id,day));
    CREATE TABLE IF NOT EXISTS ideas_vault(id TEXT PRIMARY KEY,family_id TEXT,owner_id TEXT,title TEXT,body TEXT DEFAULT '',visibility TEXT DEFAULT 'private',created_at TEXT,deleted_at TEXT);
    CREATE TABLE IF NOT EXISTS master_audit(id TEXT PRIMARY KEY,family_id TEXT,member_id TEXT,action TEXT,created_at TEXT);
    """);c.commit()
    try:c.execute("ALTER TABLE messages ADD COLUMN ai_generated INTEGER DEFAULT 0");c.commit()
    except Exception:c.rollback()
def conn():
    c=p0.connect();init(c);return c
def audit(c,m,action):
    try:c.execute("INSERT INTO master_audit VALUES(?,?,?,?,?)",(_id(),m["family_id"],m["id"],action,_now()));c.commit()
    except Exception:c.rollback()
def prefs(m):
    c=conn();r=c.execute("SELECT * FROM member_voice_prefs WHERE member_id=?",(m["id"],)).fetchone()
    if not r:return {"speaking_voice":"female","anvi_voice":"female","ui_language":"en-IN","spoken_language":"en-IN","phone":"","anvi_speak":True}
    return {k:(bool(r[k]) if k=="anvi_speak" else r[k]) for k in("speaking_voice","anvi_voice","ui_language","spoken_language","phone","anvi_speak")}
def set_prefs(m,b):
    cur=prefs(m)
    for k in cur:
        if k in b:cur[k]=b[k]
    if cur["speaking_voice"] not in("male","female") or cur["anvi_voice"] not in("male","female"):raise p0.P0Error(422,"Please check","Voice must be male or female.")
    codes={x[0] for x in LANGS}|{"or-IN"}
    if cur["ui_language"] not in codes or cur["spoken_language"] not in codes:raise p0.P0Error(422,"Please check","Language not supported.")
    phone="".join(ch for ch in str(cur["phone"]) if ch.isdigit() or ch=="+")[:16]
    c=conn();c.execute("INSERT INTO member_voice_prefs VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(member_id) DO UPDATE SET speaking_voice=excluded.speaking_voice,anvi_voice=excluded.anvi_voice,ui_language=excluded.ui_language,spoken_language=excluded.spoken_language,phone=excluded.phone,anvi_speak=excluded.anvi_speak,updated_at=excluded.updated_at",
      (m["id"],m["family_id"],cur["speaking_voice"],cur["anvi_voice"],cur["ui_language"],cur["spoken_language"],phone,1 if cur["anvi_speak"] else 0,_now()));c.commit();audit(c,m,"voice_prefs");return prefs(m)
def preview(m,voice,language,key):
    if voice not in("male","female"):raise p0.P0Error(422,"Please check","Voice must be male or female.")
    try:audio=read_aloud_with_bulbul("Hello, I am your Anvaya voice.",language,key,voice=voice)
    except SarvamNotConfigured:raise p0.P0Error(503,"Voice preview not configured","Connect a Sarvam key to hear the real preview. Nothing was faked.",category="not_configured",retry=False)
    except SarvamLanguageUnsupported:raise p0.P0Error(422,"Language not supported for voice","Browser voice fallback can be used for this language.")
    import base64;return {"audio_base64":base64.b64encode(audio).decode(),"mime":"audio/wav","voice":voice,"language":language,"live":True}
def text_to_voice(m,recipient_id,text,language,scope,key,client_id=None,voice=None,reply_to=None):
    text=(text or "").strip()
    if not text:raise p0.P0Error(422,"Message needed","Write a message first.")
    if voice is not None and voice not in("male","female"):raise p0.P0Error(422,"Please check","Voice must be male or female.")
    try:audio=read_aloud_with_bulbul(text,language,key,voice=voice)
    except SarvamNotConfigured:raise p0.P0Error(503,"Voice not configured","Your text is preserved — send as text or connect a Sarvam key.",category="not_configured",retry=True)
    except SarvamLanguageUnsupported:raise p0.P0Error(422,"Language not supported for voice","Your text is preserved — send as text instead.")
    msg=p0.create_message(m,recipient_id=recipient_id,kind="voice",body=text,language=language,audio=audio,mime="audio/wav",scope=scope,client_id=client_id,reply_to=reply_to or None)
    c=conn();c.execute("UPDATE messages SET ai_generated=1,transcript=? WHERE id=?",(text,msg["id"]));c.commit();audit(c,m,"text_to_voice")
    msg["ai_generated"]=True;msg["transcript"]=text;msg["label"]="AI-generated speech (Bulbul)";msg["voice"]=voice;return msg
def connect_links(m,base=""):
    inv=p0.create_invite(m,72);code=inv.get("code") or inv.get("invite_code") or ""
    link=f"{base}/#/door/join?code={quote(code)}" if base else f"#/door/join?code={quote(code)}"
    msg=quote(f"Join our family on Anvaya: {link} (code {code})")
    return {"invite_code":code,"invite_link":link,"whatsapp_url":f"https://wa.me/?text={msg}","sms_url":f"sms:?&body={msg}","qr_payload":link,"expires_hours":72}
def call_link(m,member_id):
    c=conn();r=c.execute("SELECT p.phone,mem.name FROM members mem LEFT JOIN member_voice_prefs p ON p.member_id=mem.id WHERE mem.id=? AND mem.family_id=?",(member_id,m["family_id"])).fetchone()
    if not r:raise p0.P0Error(404,"Not found","That family member was not found.")
    if not r["phone"]:raise p0.P0Error(422,"No phone saved","They have not saved a phone number for calling.")
    return {"name":r["name"],"tel_url":"tel:"+r["phone"]}
def checkin(m,status,note=""):
    if status not in("home","reached_safely","fine","need_help"):raise p0.P0Error(422,"Please check","Unknown check-in status.")
    c=conn();i=_id();c.execute("INSERT INTO family_checkins VALUES(?,?,?,?,?,?)",(i,m["family_id"],m["id"],status,(note or "")[:500],_now()));c.commit();audit(c,m,"checkin")
    try:
        from app.services import notifications
        for mem in p0.members(m):
            if mem["id"]!=m["id"]:notifications.notify(mem,"messages",f"{m['name']} checked in",status.replace("_"," "),"/#/home",f"checkin:{i}:{mem['id']}",sender_id=m["id"],target_type="checkin",target_id=i)
    except Exception:pass
    return {"id":i,"status":status,"note":note}
def today(m):
    c=conn();out={"date":date.today().isoformat(),"checkins":[],"events":[],"unread":0,"question":daily_question(),"list_open":0}
    out["checkins"]=[dict(r) for r in c.execute("SELECT ch.*,mem.name FROM family_checkins ch JOIN members mem ON mem.id=ch.member_id WHERE ch.family_id=? ORDER BY ch.created_at DESC LIMIT 20",(m["family_id"],))]
    try:out["events"]=[dict(r) for r in c.execute("SELECT id,title,starts_at,kind FROM family_events WHERE family_id=? AND deleted_at IS NULL ORDER BY starts_at LIMIT 20",(m["family_id"],))]
    except Exception:c.rollback()
    try:out["unread"]=p0.unread(m).get("total",0)
    except Exception:pass
    out["list_open"]=c.execute("SELECT COUNT(*) n FROM shared_list_items WHERE family_id=? AND done=0",(m["family_id"],)).fetchone()["n"]
    return out
def list_items(m):
    c=conn();return [dict(r) for r in c.execute("SELECT * FROM shared_list_items WHERE family_id=? ORDER BY done,created_at DESC",(m["family_id"],))]
def list_add(m,title,category="groceries",assignee_id=None):
    if not (title or "").strip():raise p0.P0Error(422,"Please check","Write the item first.")
    c=conn();i=_id();c.execute("INSERT INTO shared_list_items(id,family_id,created_by,title,category,assignee_id,created_at) VALUES(?,?,?,?,?,?,?)",(i,m["family_id"],m["id"],title.strip()[:200],category or "groceries",assignee_id or None,_now()));c.commit();return {"id":i}
def list_toggle(m,iid,done):
    c=conn();cur=c.execute("UPDATE shared_list_items SET done=?,completed_at=?,completed_by=? WHERE id=? AND family_id=?",(1 if done else 0,_now() if done else None,m["id"] if done else None,iid,m["family_id"]));c.commit()
    if not cur.rowcount:raise p0.P0Error(404,"Not found","That item was not found.")
    return {"id":iid,"done":bool(done)}
QUESTIONS=["What made you happy today?","What is one childhood memory you still remember?","What should we do together this weekend?","Whose voice do you miss hearing?","What small thing at home do you love most?","What are you grateful for today?","Which family story should we keep forever?"]
def daily_question(day=None):
    d=day or date.today();return {"date":d.isoformat(),"question":QUESTIONS[int(hashlib.sha256(d.isoformat().encode()).hexdigest(),16)%len(QUESTIONS)]}
def answer_question(m,answer,save_memory=False):
    if not (answer or "").strip():raise p0.P0Error(422,"Please check","Write your answer first.")
    q=daily_question();c=conn();i=_id()
    c.execute("INSERT INTO daily_answers VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(family_id,member_id,day) DO UPDATE SET answer=excluded.answer,save_memory=excluded.save_memory",(i,m["family_id"],m["id"],q["date"],q["question"],answer.strip()[:2000],1 if save_memory else 0,_now()));c.commit();return {"saved":True,"question":q["question"],"save_memory":bool(save_memory)}
def answers(m):
    c=conn();return [dict(r) for r in c.execute("SELECT a.*,mem.name FROM daily_answers a JOIN members mem ON mem.id=a.member_id WHERE a.family_id=? AND a.day=?",(m["family_id"],date.today().isoformat()))]
def ideas(m):
    c=conn();return [dict(r) for r in c.execute("SELECT * FROM ideas_vault WHERE family_id=? AND deleted_at IS NULL AND (visibility='family' OR owner_id=?) ORDER BY created_at DESC",(m["family_id"],m["id"]))]
def idea_add(m,title,body="",visibility="private"):
    if visibility not in("private","family"):raise p0.P0Error(422,"Please check","Visibility must be private or family.")
    if not (title or "").strip():raise p0.P0Error(422,"Please check","Give the idea a title.")
    c=conn();i=_id();c.execute("INSERT INTO ideas_vault VALUES(?,?,?,?,?,?,?,NULL)",(i,m["family_id"],m["id"],title.strip()[:200],(body or "")[:2000],visibility,_now()));c.commit();return {"id":i}
def idea_delete(m,iid):
    c=conn();cur=c.execute("UPDATE ideas_vault SET deleted_at=? WHERE id=? AND owner_id=?",(_now(),iid,m["id"]));c.commit()
    if not cur.rowcount:raise p0.P0Error(404,"Not found","That idea was not found.")
    return {"deleted":True}
def timeline(m,limit=100):
    c=conn();items=[]
    for r in c.execute("SELECT id,body,kind,created_at,sender_id FROM messages WHERE family_id=? AND deleted_at IS NULL AND (scope='circle' OR sender_id=? OR recipient_id=?) ORDER BY created_at DESC LIMIT ?",(m["family_id"],m["id"],m["id"],limit)):
        items.append({"type":"voice" if r["kind"]=="voice" else "message","id":r["id"],"title":(r["body"] or "Voice message")[:120],"at":r["created_at"],"owner_id":r["sender_id"]})
    for tbl,typ,title in (("family_checkins","checkin","status"),("family_experiences","experience","title"),("ideas_vault","idea","title")):
        try:
            q=f"SELECT id,{title} t,created_at FROM {tbl} WHERE family_id=? ORDER BY created_at DESC LIMIT 30"
            for r in c.execute(q,(m["family_id"],)):items.append({"type":typ,"id":r["id"],"title":r["t"],"at":r["created_at"]})
        except Exception:c.rollback()
    try:
        for r in c.execute("SELECT id,title,starts_at FROM family_events WHERE family_id=? ORDER BY starts_at DESC LIMIT 30",(m["family_id"],)):items.append({"type":"event","id":r["id"],"title":r["title"],"at":r["starts_at"]})
    except Exception:c.rollback()
    items.sort(key=lambda x:x["at"] or "",reverse=True);return items[:limit]
