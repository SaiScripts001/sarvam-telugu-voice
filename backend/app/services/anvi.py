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

# --- Contextual intelligence (P1): minimum authorised screen context only ---
CONTEXT_TYPES=("memory","message","event","experience")
def _names(member):
    c=p0.connect(); return {r["id"]:r["name"] for r in c.execute("SELECT id,name FROM members WHERE family_id=?",(member["family_id"],))}
def _action(name,label,requires_confirmation=False,requires_key=False,endpoint=None):
    return {"name":name,"label":label,"requires_confirmation":requires_confirmation,
            "requires_sarvam_key":requires_key,"endpoint":endpoint,"auto_execute":False}
def contextual(member,context_type,context_id,intent="explain",question="",api_key=None):
    """Explain/suggest from one explicitly opened, authorised item.
    Extractive/factual only: no invented details, no auto-send/action.
    Invisible/cross-family items 404 via each system's own permission check."""
    ctype=(context_type or "").strip().lower(); cid=(context_id or "").strip()
    intent=(intent or "explain").strip().lower()[:40]
    if ctype not in CONTEXT_TYPES: raise p0.P0Error(422,"Please check","That context type is not supported.",retry=False)
    if not cid: raise p0.P0Error(422,"Context needed","Open a memory, message, event or experience first.",retry=False)
    if len(question or "")>1000: raise p0.P0Error(422,"Question too long","Please shorten your question.",retry=False)
    names=_names(member); draft=None; sources=[]; actions=[]; suggestions=[]
    if ctype=="memory":
        c=p0.connect(); row=family_ai._mem_row(c,member,cid)
        if not family_ai._can_view(c,member,row): raise p0.P0Error(404,"Not found","That memory was not found.",retry=False)
        item=family_ai._mem_dict(c,member,row); src=item.get("source") or {}
        if src: sources=[src]
        title=item["title"] or "Untitled memory"
        answer=(f"This memory is “{title}” ({item['visibility']}, saved {item['created_at'][:10]}"
                + (f", category {item['category']}" if item.get("category") else "")
                + (f", happened {item['occurred_on']}" if item.get("occurred_on") else "") + ").")
        if item.get("description"): answer+=f" Description: {item['description']}"
        if src: answer+=f" Source: {src.get('sender','Family')} on {str(src.get('created_at',''))[:10]}: {src.get('excerpt') or '[voice message]'}"
        else: answer+=" Its source message is no longer available, so I cannot describe more."
        suggestions=["Create a story from this authorised memory","Add it to a collection","Share it with a chosen family member"]
        actions=[_action("create_story","Create story",True),_action("organise","Organise into a collection",True),
                 _action("share","Share with family",True)]
        if intent in ("story","create_story"):
            draft={"kind":"story_preview","text":f"{title}\n{src.get('excerpt','') if src else ''}".strip(),
                   "requires_confirmation":True,"sent":False,"note":"Preview only — built only from this stored memory."}
    elif ctype=="message":
        row=p0.get_message(member,cid)  # sender/recipient/circle only
        item=p0.msg_dict(row); sender=names.get(item["sender_id"],"Family")
        text=item["body"] or item["transcript"] or ""
        sources=[{"message_id":item["id"],"sender":sender,"created_at":item["created_at"],"excerpt":text[:240]}]
        answer=f"{sender} sent this {item['kind']} message on {item['created_at'][:10]}"
        answer+=f": {text}" if text else " (voice message; no transcript stored yet)."
        if intent in ("summarise","summarize","summary") and item["scope"]=="direct":
            other=item["recipient_id"] if item["sender_id"]==member["id"] else item["sender_id"]
            hist=p0.history(member,other,limit=20)
            lines=[f"- {names.get(h['sender_id'],'Family')}: {(h['body'] or h['transcript'] or '[voice]')[:160]}" for h in reversed(hist)]
            answer="Authorised conversation summary (recent messages only):\n"+"\n".join(lines)
            sources=[{"message_id":h["id"],"sender":names.get(h["sender_id"],"Family"),"created_at":h["created_at"]} for h in hist]
        suggestions=["Draft a reply","Translate this message","Read it aloud"]
        actions=[_action("draft_reply","Draft a reply"),_action("translate","Translate",False,True),
                 _action("read_aloud","Read aloud",False,True),_action("send_reply","Send reply",True,False,"/anvi/draft")]
        if intent in ("draft_reply","reply","suggest_response"):
            recipient_id=item["sender_id"] if item["sender_id"]!=member["id"] else item["recipient_id"]
            draft={"kind":"reply","recipient_id":recipient_id,"recipient":names.get(recipient_id,"Family"),
                   "reply_to":item["id"],"text":"","requires_confirmation":True,"sent":False,
                   "note":"Write or edit your reply, preview it, then explicitly confirm — Anvi never auto-sends."}
        if intent in ("translate","read_aloud") and not api_key:
            answer+=" Live translation/read-aloud needs the Sarvam key (NOT CONFIGURED); the original message above is unchanged."
    elif ctype=="event":
        from app.services import calendar as _cal
        c=p0.connect(); _cal._init(c); item=_cal._dict(c,member,_cal._get(c,member,cid))
        answer=(f"“{item['title']}” is a {item['kind_label']} on {str(item['starts_at'])[:10]}"
                + (f" ({item['days_until']} days away)" if item.get("days_until") is not None else "")
                + f". Visibility: {item['visibility']}. Your status: {item['my_status'] or 'not responded'}.")
        if item.get("description"): answer+=f" {item['description']}"
        suggestions=["Prepare a reminder","Draft an invitation","Suggest a family activity around it"]
        actions=[_action("prepare_reminder","Prepare reminder",True),_action("draft_invitation","Draft invitation"),
                 _action("send_invitation","Send invitation",True)]
        if intent in ("reminder","prepare_reminder"):
            draft={"kind":"reminder","text":f"Reminder: {item['title']} on {str(item['starts_at'])[:10]}",
                   "requires_confirmation":True,"sent":False,"note":"Preview only — nothing scheduled or sent yet."}
        if intent in ("invitation","draft_invitation"):
            draft={"kind":"invitation","text":f"You are warmly invited: {item['title']} on {str(item['starts_at'])[:10]}.",
                   "requires_confirmation":True,"sent":False,"note":"Preview only — confirm recipients before sending."}
    else:  # experience
        from app.services import experiences as _exp
        c,row=_exp._get(member,cid); item=_exp._dict(c,row)
        author=names.get(item["author_id"],"Family")
        answer=f"“{item['title'] or item['kind_label']}” is a {item['kind_label']} shared by {author} on {item['created_at'][:10]}."
        if item["body"]: answer+=f" {item['body']}"
        if item["responses"]:
            answer+=f" {len(item['responses'])} authorised response(s): " + "; ".join(
                f"{names.get(r['author_id'],'Family')}: {r['body'][:120]}" for r in item["responses"][-5:])
        else: answer+=" No responses yet."
        suggestions=["Help me participate","Summarise responses","Suggest a follow-up activity"]
        actions=[_action("participate","Help me participate"),_action("respond","Post a response",True,False,f"/experiences/{cid}/responses"),
                 _action("follow_up","Suggest follow-up")]
        if intent in ("participate","respond","follow_up"):
            draft={"kind":"experience_response","experience_id":cid,"text":"",
                   "requires_confirmation":True,"sent":False,
                   "note":"Write your response and confirm before posting — nothing is posted automatically."}
    _log(member,"contextual",ctype+":"+intent)
    return {"context_type":ctype,"context_id":cid,"intent":intent,"answer":answer,
            "item":item,"sources":sources,"suggestions":suggestions,"actions":actions,
            "draft":draft,"auto_send":False,"live_ai":False,
            "sarvam_configured":bool(api_key),"demo":False}
