"""Anvi unified agent: family identification, retrieval, draft-confirm-send, tools.
Permission: sender-or-recipient only via family_ai. Drafts require explicit
confirm; sending uses real P0 create_message and returns its receipt."""
import secrets, time
from app.services import family_ai, p0
ALIASES={"amma":"mother","nanna":"father","thatha":"grandfather","peddamma":"aunt","annayya":"brother","akka":"sister"}
_drafts={}
def _prune_drafts():
    now=time.time()
    for k in [k for k,v in _drafts.items() if v.get("expires",0)<now]: del _drafts[k]
    while len(_drafts)>=50: del _drafts[next(iter(_drafts))]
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
    if len((question or "").strip())>2000: raise p0.P0Error(422,"Question too long","Please shorten your question.")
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
    _prune_drafts()
    _drafts[did]={"owner":member["id"],"recipient":found["matches"][0],"text":text.strip(),"expires":time.time()+900}
    return {"draft":{"id":did,"recipient":found["matches"][0],"text":text.strip(),
                     "requires_confirmation":True,"sent":False}}
def confirm_send(member,draft_id,approved):
    _prune_drafts(); d=_drafts.get(draft_id)
    if not d or d["owner"]!=member["id"]:
        raise p0.P0Error(404,"Draft not found","That draft expired or was not found. Please prepare it again.")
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
def _stage_error(member,stage,exc,title):
    cat=sarvam.categorize_sarvam_error(exc)
    _log(member,"voice_turn",stage+"_failed:"+cat)
    status=503 if cat=="not_configured" else 429 if cat=="quota" else 502
    raise p0.P0Error(status,title,sarvam.CATEGORY_MESSAGES.get(cat,"Please retry."),
                     category=cat,retry=cat in sarvam.RETRYABLE_CATEGORIES or cat=="malformed")
def voice_turn(member,audio,filename,language="unknown",reply_language=None,api_key=None,speak=True):
    if not audio: raise p0.P0Error(422,"Audio needed","Please record your question first.",retry=False)
    if len(audio)>25*1024*1024: raise p0.P0Error(413,"Recording too long","Please keep it under a few minutes.",retry=False)
    if not api_key:
        _log(member,"voice_turn","no_key")
        raise p0.P0Error(503,"Voice needs your Sarvam key",sarvam.CATEGORY_MESSAGES["not_configured"],category="not_configured",retry=False)
    try:
        stt=sarvam.transcribe_with_saaras(audio,filename or "voice.webm",language,api_key)
    except Exception as exc:
        _stage_error(member,"saaras",exc,"Could not hear that")
    transcript=(stt.get("transcript") or "").strip()
    if not transcript: raise p0.P0Error(422,"No speech heard","Please speak again, a little closer.",retry=True)
    family_words=("amma","nanna","thatha","peddamma","family","message","pampinch","intlo","memory","memories","digest")
    if any(w in transcript.lower() for w in family_words):
        try: result=ask(member,transcript,api_key)
        except p0.P0Error: raise
        except Exception as exc: _stage_error(member,"family_ai",exc,"Anvi could not answer")
        kind="family"
    else:
        from app.services import ai, personalisation
        try:
            r=ai.chat(ai.owner_id(member=member),None,transcript,api_key,
                      personal_context=personalisation.context_prompt(member,transcript))
            result={"kind":"general","answer":r["reply"],"conversation_id":r["conversation_id"],"model":r.get("model")}
        except Exception as exc:
            _stage_error(member,"sarvam_105b",exc,"Anvi could not answer")
        kind="general"
    answer=result.get("answer") or result.get("note") or (
        f"{result['member']['name']} said: {(result.get('message') or {}).get('body') or (result.get('message') or {}).get('transcript') or ''}"
        if result.get("message") else "I could not find that in your family messages.")
    target=reply_language or stt.get("language_code") or "en-IN"
    spoken=None; audio_b64=None; mayura_stage="not_needed"; bulbul_stage="not_requested"
    if speak:
        src="te-IN" if any("\u0c00"<=ch<="\u0c7f" for ch in answer) else "en-IN"
        spoken, speak_lang = answer, src
        if target!=src:
            try:
                spoken=sarvam.translate_with_mayura(answer,src,target,api_key).get("translated_text") or answer
                speak_lang=target; mayura_stage="ok" if spoken!=answer else "not_needed"
            except Exception as exc:
                # Mayura failed: still speak the original answer in its
                # own language instead of losing audio entirely.
                _log(member,"voice_turn","mayura_failed:"+sarvam.categorize_sarvam_error(exc))
                spoken, speak_lang, mayura_stage = answer, src, "failed_fallback_original"
        try:
            audio_b64=base64.b64encode(sarvam.read_aloud_with_bulbul(spoken,speak_lang,api_key)).decode()
            bulbul_stage="ok"
        except Exception as exc:
            _log(member,"voice_turn","bulbul_failed:"+sarvam.categorize_sarvam_error(exc))
            spoken=None; audio_b64=None; bulbul_stage="text_fallback"
    _log(member,"voice_turn","ok")
    return {"transcript":transcript,"language_code":stt.get("language_code"),
            "answer":answer,"spoken_text":spoken,"audio_base64":audio_b64,
            "audio_mime":"audio/wav" if audio_b64 else None,"result":result,"kind":kind,
            "stages":{"saaras":"ok","sarvam_105b":"ok" if kind=="general" or result.get("live_ai") else "not_needed",
                      "mayura":mayura_stage,"bulbul":bulbul_stage},
            "retry":bool(speak and not audio_b64)}
