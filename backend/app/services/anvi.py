"""Anvi unified agent: family identification, retrieval, draft-confirm-send, tools.
Permission: sender-or-recipient only via family_ai. Drafts require explicit
confirm; sending uses real P0 create_message and returns its receipt."""
import secrets
from app.services import family_ai, p0
ALIASES={"amma":"mother","nanna":"father","thatha":"grandfather","peddamma":"aunt","annayya":"brother","akka":"sister"}
_drafts={}
TOOLS=[{"name":"family_search","approval":False},{"name":"latest_message","approval":False},
{"name":"family_summary","approval":False},{"name":"draft_message","approval":False},
{"name":"send_message","approval":True},{"name":"weekly_digest","approval":True}]
def identify(member,query):
    q=(query or "").strip().lower(); q=ALIASES.get(q,q)
    c=p0.connect(); matches=[]
    for r in family_ai._names(c,member).values():
        if r["id"]==member["id"]: continue
        if q and (q in r["name"].lower() or q in (r["relationship"] or "").lower()):
            matches.append(p0.member_dict(r))
    return {"matches":matches,"ambiguous":len(matches)>1,
            "clarification":"Which person do you mean?" if len(matches)>1 else None}
def latest(member,query):
    found=identify(member,query)
    if found["ambiguous"] or not found["matches"]:
        return {"found":False,**found}
    other=found["matches"][0]
    res=family_ai.search(member,"",other["name"],limit=1)
    return {"found":bool(res["results"]),"member":other,
            "message":res["results"][0] if res["results"] else None,
            "note":None if res["results"] else "No accessible message from them yet."}
def ask(member,question,api_key=None):
    q=(question or "").lower()
    for alias in list(ALIASES)+["mother","father","grandfather"]:
        if alias in q and ("message" in q or "pampinch" in q):
            return {"kind":"latest_message",**latest(member,alias)}
    return {"kind":"family_answer",**family_ai.ask(member,question,api_key)}
def draft(member,recipient_query,text):
    found=identify(member,recipient_query)
    if found["ambiguous"] or not found["matches"]:
        return {"draft":None,**found}
    if not (text or "").strip():
        return {"draft":None,"needs_content":True,"member":found["matches"][0]}
    did=secrets.token_urlsafe(12)
    _drafts[did]={"owner":member["id"],"recipient":found["matches"][0],"text":text.strip()}
    return {"draft":{"id":did,"recipient":found["matches"][0],"text":text.strip(),
                     "requires_confirmation":True,"sent":False}}
def confirm_send(member,draft_id,approved):
    d=_drafts.get(draft_id)
    if not d or d["owner"]!=member["id"]:
        raise p0.P0Error(404,"Draft not found.")
    if not approved:
        return {"sent":False,"note":"Not sent. Your approval is required."}
    msg=p0.create_message(member,d["recipient"]["id"],"text",body=d["text"])
    del _drafts[draft_id]
    return {"sent":True,"message":msg}

# --- Unified voice pipeline + audit (Phase2 master §6/§9) ---
import base64
from app.services import sarvam
_audit=[]
def _log(member,action,status):
    _audit.append({"member_id":member["id"],"action":action,"status":status})
    del _audit[:-200]
def audit(member): return {"audit":[a for a in _audit if a["member_id"]==member["id"]]}
def voice_turn(member,audio,filename,language="unknown",reply_language=None,api_key=None,speak=True):
    if not audio: raise p0.P0Error(422,"Audio needed","Please record your question first.")
    if not api_key:
        _log(member,"voice_turn","no_key")
        raise p0.P0Error(503,"Voice needs your Sarvam key","Connect your own key to use voice. Nothing was sent.")
    try:
        stt=sarvam.transcribe_with_saaras(audio,filename or "voice.webm",language,api_key)
    except Exception:
        _log(member,"voice_turn","stt_failed")
        raise p0.P0Error(502,"Could not hear that","Transcription failed. Please try again.")
    transcript=(stt.get("transcript") or "").strip()
    if not transcript: raise p0.P0Error(422,"No speech heard","Please speak again, a little closer.")
    result=ask(member,transcript,api_key)
    answer=result.get("answer") or result.get("note") or (
        f"{result['member']['name']} said: {(result.get('message') or {}).get('body') or (result.get('message') or {}).get('transcript') or ''}"
        if result.get("message") else "I could not find that in your family messages.")
    target=reply_language or stt.get("language_code") or "en-IN"
    spoken=None; audio_b64=None
    if speak:
        try:
            spoken=answer
            if target not in ("en-IN",) and not answer.startswith(target):
                spoken=sarvam.translate_with_mayura(answer,"en-IN",target,api_key).get("translated_text") or answer
            audio_b64=base64.b64encode(sarvam.read_aloud_with_bulbul(spoken,target,api_key)).decode()
        except Exception:
            spoken=None; audio_b64=None  # text answer still returned, honestly no audio
    _log(member,"voice_turn","ok")
    return {"transcript":transcript,"language_code":stt.get("language_code"),
            "answer":answer,"spoken_text":spoken,"audio_base64":audio_b64,
            "audio_mime":"audio/wav" if audio_b64 else None,"result":result}
