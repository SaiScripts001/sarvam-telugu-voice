"""Consent-based personal voice profile (Sarvam Instant Voice Cloning beta).
Docs checked: POST /voices/create, POST /voices/clone, DELETE /voices/delete/{id}
(existing sarvam.py adapters). Only metadata stored; sample audio never kept
locally, credentials never stored. Owner-only: nobody can enroll/use/delete
another member's voice. Fallback: Bulbul TTS or normal recording via P0."""
import base64, secrets, time, uuid
from app.services import anvi, p0, sarvam
CONSENT_VERSION="own-voice-v1"
_drafts={}
def _prune_drafts():
    now=time.time()
    for k in [k for k,v in _drafts.items() if v.get("expires",0)<now]: del _drafts[k]
    while len(_drafts)>=50: del _drafts[next(iter(_drafts))]
def _dict(r): return {"id":r["id"],"owner_id":r["owner_id"],"name":r["name"],"language_code":r["language_code"],"status":r["status"],"consent_version":r["consent_version"],"consent_at":r["consent_at"],"created_at":r["created_at"],"provider":"sarvam-voice-cloning-beta"}
def _own(member,pid):
    c=p0.connect(); r=c.execute("SELECT * FROM voice_profiles WHERE id=?",(pid,)).fetchone()
    if not r: raise p0.P0Error(404,"Not found","Voice profile not found.")
    if r["owner_id"]!=member["id"]: raise p0.P0Error(403,"Not your voice","Only the voice owner can use or change this profile.")
    return c,r
def enroll(member,audio,filename,name,language,consent,api_key,target_member_id=None):
    if target_member_id and target_member_id!=member["id"]:
        raise p0.P0Error(403,"Consent needed","You can only enroll your own voice. Another member must enroll theirs themselves.")
    if not consent: raise p0.P0Error(403,"Consent needed","Please confirm this is your own voice and you agree to create a profile.")
    if not audio: raise p0.P0Error(422,"Recording needed","Record 10-15 seconds of your voice first.")
    if (filename or "").rsplit(".",1)[-1].lower() not in ("wav","mp3","m4a","ogg","webm","aac","flac"):
        raise p0.P0Error(415,"Voice format not supported","Please upload a WAV, MP3, M4A, OGG, WebM, AAC or FLAC sample.")
    if (language or "en-IN") not in ("te-IN","hi-IN","en-IN","kn-IN","ta-IN","ml-IN","bn-IN","gu-IN","od-IN","or-IN"):
        raise p0.P0Error(422,"Language not supported","Own Voice is not available in that language yet.")
    if len(audio)>50*1024*1024: raise p0.P0Error(413,"Recording too large","Please keep the sample under 50 MB.")
    if not api_key: raise p0.P0Error(503,"Voice cloning needs your Sarvam key","Connect your own key, or use Bulbul / a normal recording instead. Nothing was created.")
    try: created=sarvam.create_own_voice(audio,filename or "voice.wav",name or member["name"],language or "en-IN",api_key)
    except Exception as e: raise p0.P0Error(502,"Could not create voice","Voice cloning is unavailable right now. Use Bulbul or a normal recording instead.")
    pid=uuid.uuid4().hex; c=p0.connect()
    c.execute("INSERT INTO voice_profiles VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",(pid,member["family_id"],member["id"],created["voice_id"],(name or member["name"])[:100],language or "en-IN","active",CONSENT_VERSION,p0._iso(),p0._iso())); c.commit()
    return {"profile":_dict(c.execute("SELECT * FROM voice_profiles WHERE id=?",(pid,)).fetchone()),"fallback":["bulbul","record"]}
def list_mine(member):
    c=p0.connect(); return {"profiles":[_dict(r) for r in c.execute("SELECT * FROM voice_profiles WHERE owner_id=? ORDER BY created_at DESC",(member["id"],))]}
def set_status(member,pid,status,api_key=None):
    if status not in ("active","disabled","revoked"): raise p0.P0Error(422,"Please check","Unknown status.")
    c,r=_own(member,pid)
    if r["status"]=="revoked" and status=="active": raise p0.P0Error(403,"Revoked","A revoked profile cannot be re-enabled. Enroll again with fresh consent.")
    c.execute("UPDATE voice_profiles SET status=?,revoked_at=? WHERE id=?",(status,p0._iso() if status=="revoked" else None,pid)); c.commit()
    provider_deleted=None
    if status=="revoked" and api_key:
        # Revocation takes effect locally immediately; also remove the
        # clone at the provider when a key is connected. Failure is
        # reported honestly, never hidden.
        try: sarvam.delete_own_voice(r["provider_voice_id"],api_key); provider_deleted=True
        except Exception: provider_deleted=False
    return {"profile":_dict(c.execute("SELECT * FROM voice_profiles WHERE id=?",(pid,)).fetchone()),"provider_deleted":provider_deleted}
def delete(member,pid,api_key):
    c,r=_own(member,pid)
    if api_key:
        try: sarvam.delete_own_voice(r["provider_voice_id"],api_key)
        except Exception: raise p0.P0Error(502,"Could not delete at Sarvam","Profile kept so you can retry deletion with your key connected.")
    c.execute("DELETE FROM voice_profiles WHERE id=?",(pid,)); c.commit()
    return {"deleted":True,"provider_deleted":bool(api_key)}
def _speak(member,text,language,mode,profile_id,api_key):
    if not (text or "").strip(): raise p0.P0Error(422,"Message needed","Write the message first.")
    if not api_key: raise p0.P0Error(503,"Needs your Sarvam key","Connect your own key, or record your voice normally instead.")
    if mode=="own":
        c,r=_own(member,profile_id)
        if r["status"]!="active": raise p0.P0Error(403,"Voice unavailable","This profile is disabled or revoked. Enable it or use Bulbul.")
        try: audio=sarvam.speak_own_voice(r["provider_voice_id"],text,language,api_key)
        except Exception: raise p0.P0Error(502,"Own voice unavailable","Try Bulbul or a normal recording instead.")
        return audio,"own_voice"
    try: return sarvam.read_aloud_with_bulbul(text,language,api_key),"bulbul"
    except Exception: raise p0.P0Error(502,"Bulbul unavailable","Please record your voice normally instead.")
def preview(member,pid,text,language,api_key):
    audio,mode=_speak(member,text,language,"own",pid,api_key)
    return {"audio_base64":base64.b64encode(audio).decode(),"audio_mime":"audio/wav","mode":mode}
def draft_voice(member,recipient_query,text,language,mode,profile_id,api_key):
    found=anvi.identify(member,recipient_query)
    if found["ambiguous"] or not found["matches"]: return {"draft":None,**found}
    audio,used=_speak(member,text,language,mode or "bulbul",profile_id,api_key)
    did=secrets.token_urlsafe(12); recip=found["matches"][0]
    _prune_drafts()
    _drafts[did]={"owner":member["id"],"recipient":recip,"text":text.strip(),"language":language,"audio":audio,"mode":used,"expires":time.time()+900}
    return {"draft":{"id":did,"recipient":recip,"text":text.strip(),"mode":used,"audio_base64":base64.b64encode(audio).decode(),"audio_mime":"audio/wav","requires_confirmation":True,"sent":False}}
def confirm_voice(member,draft_id,approved):
    _prune_drafts(); d=_drafts.get(draft_id)
    if not d or d["owner"]!=member["id"]: raise p0.P0Error(404,"Draft not found","That voice draft was not found.")
    if not approved: return {"sent":False,"note":"Not sent. Your final confirmation is required."}
    msg=p0.create_message(member,d["recipient"]["id"],"voice",body=d["text"],language=d["language"],audio=d["audio"],mime="audio/wav")
    del _drafts[draft_id]
    return {"sent":True,"message":msg,"mode":d["mode"]}
# Proactive digest scheduler (preview only, never auto-sends)
def set_schedule(member,weekday,time_local,enabled):
    c=p0.connect(); c.execute("INSERT INTO digest_schedules VALUES(?,?,?,?,?,NULL,?) ON CONFLICT(member_id) DO UPDATE SET weekday=excluded.weekday,time_local=excluded.time_local,enabled=excluded.enabled",(member["id"],member["family_id"],int(weekday)%7,str(time_local)[:5],1 if enabled else 0,p0._iso())); c.commit()
    return get_schedule(member)
def get_schedule(member):
    c=p0.connect(); r=c.execute("SELECT * FROM digest_schedules WHERE member_id=?",(member["id"],)).fetchone()
    return {"schedule":dict(r) if r else None,"auto_send":False,"note":"Digest is prepared as a preview; you approve before sharing."}
def run_due(member,api_key=None):
    from app.services import family_ai
    s=get_schedule(member)["schedule"]
    if not s or not s["enabled"]: return {"due":False,"note":"No enabled digest schedule."}
    prev=family_ai.digest_preview(member,api_key)
    c=p0.connect(); c.execute("UPDATE digest_schedules SET last_run=? WHERE member_id=?",(p0._iso(),member["id"])); c.commit()
    return {"due":True,"preview":prev,"sent":False,"note":"Preview only — approve before sharing."}
