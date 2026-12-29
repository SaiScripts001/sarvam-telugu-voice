import asyncio, json, os
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from app.services import access, p0
from app.services.sarvam import (LANGUAGES, SarvamLanguageUnsupported,
    SarvamNotConfigured, categorize_sarvam_error, read_aloud_with_bulbul,
    transcribe_with_saaras, translate_with_mayura)

router = APIRouter(prefix="/p0", tags=["p0-real-family"])

def _err(e): return JSONResponse(status_code=e.status, content=e.payload())
def _member(request):
    auth = request.headers.get("Authorization","")
    return p0.auth(auth[7:].strip() if auth.lower().startswith("bearer ") else "")
async def _body(request):
    try:
        b = await request.json(); return b if isinstance(b,dict) else {}
    except Exception: return {}
def _key(request):
    entry = access.get_session(request.headers.get(access.SESSION_HEADER))
    return entry.api_key if entry else os.environ.get("SARVAM_API_KEY")
def _live_err(exc, what):
    cat = categorize_sarvam_error(exc)
    status = {"invalid_key":401,"quota":429,"not_configured":503}.get(cat,502)
    return JSONResponse(status_code=status, content={"error":{"title":what+" is not available just now","message":"Your original message is safe. Please connect a Sarvam key or try again.","retry":True},"category":cat,"demo":False,"live":False})

@router.get("/status")
def status(): return {"real_family":True,"demo":False,"storage":"sqlite+local-media","sarvam_configured":bool(os.environ.get("SARVAM_API_KEY"))}

@router.post("/families", status_code=201)
async def create_family(request: Request):
    b=await _body(request)
    try: return p0.create_family(str(b.get("family_name") or ""),str(b.get("name") or ""),str(b.get("relationship") or ""),str(b.get("language_code") or "en-IN"),str(b.get("device_label") or ""))
    except p0.P0Error as e: return _err(e)

@router.post("/join", status_code=201)
async def join(request: Request):
    b=await _body(request)
    try: return p0.join(str(b.get("code") or ""),str(b.get("name") or ""),str(b.get("relationship") or ""),str(b.get("language_code") or "en-IN"),str(b.get("device_label") or ""))
    except p0.P0Error as e: return _err(e)

@router.get("/me")
def me(request: Request):
    try:
        m=_member(request); return {"member":p0.member_dict(m),"members":p0.members(m),"demo":False}
    except p0.P0Error as e: return _err(e)

@router.post("/logout")
def logout(request: Request):
    auth=request.headers.get("Authorization",""); return p0.logout(auth[7:].strip() if auth.lower().startswith("bearer ") else "")

def _bearer(request):
    auth=request.headers.get("Authorization","")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""
@router.post("/token/rotate")
def rotate(request: Request):
    try: return p0.rotate_token(_bearer(request))
    except p0.P0Error as e: return _err(e)
@router.post("/token/revoke-all")
def revoke_all(request: Request):
    try: return p0.revoke_all_tokens(_bearer(request))
    except p0.P0Error as e: return _err(e)
@router.get("/sessions")
def sessions(request: Request):
    try: return {"sessions":p0.sessions(_bearer(request)),"demo":False}
    except p0.P0Error as e: return _err(e)

@router.post("/invitations", status_code=201)
async def invite(request: Request):
    b=await _body(request)
    try: return p0.create_invite(_member(request), int(b.get("expires_hours") or 72))
    except p0.P0Error as e: return _err(e)

@router.post("/invitations/{iid}/revoke")
def revoke(iid:str, request: Request):
    try: return p0.revoke_invite(_member(request),iid)
    except p0.P0Error as e: return _err(e)

@router.get("/members")
def members(request: Request):
    try: return {"members":p0.members(_member(request)),"demo":False}
    except p0.P0Error as e: return _err(e)

@router.post("/messages", status_code=201)
async def send(request: Request, recipient_id:str=Form(""), kind:str=Form(...),
               body:str=Form(""), language_code:str=Form("en-IN"),
               reply_to:str=Form(""), consent_confirmed:bool=Form(False),
               scope:str=Form("direct"), client_id:str=Form(""),
               duration_ms:int=Form(0),
               audio:UploadFile|None=File(None)):
    try:
        m=_member(request)
        data=None; mime=None
        if kind=="voice":
            if not consent_confirmed: raise p0.P0Error(403,"Consent needed","Please confirm this is your voice to share.")
            if audio is None: raise p0.P0Error(422,"Recording needed","Please record your voice first.")
            data=await audio.read(25*1024*1024+1); mime=audio.content_type
        return p0.create_message(m,recipient_id,kind,body,language_code,data,mime,reply_to or None,scope=scope,client_id=client_id or None,duration_ms=duration_ms or None)
    except p0.P0Error as e: return _err(e)

@router.get("/circle")
def circle(request: Request, limit:int=200, before:str="", peek:int=0):
    try:
        msgs=p0.circle_history(_member(request),limit,before,peek=bool(peek))
        return {"messages":msgs,"scope":"circle","demo":False,**p0.circle_history.page}
    except p0.P0Error as e: return _err(e)

@router.delete("/messages/{mid}")
def delete_message(mid:str, request: Request):
    try: return {"message":p0.delete_message(_member(request),mid),"demo":False}
    except p0.P0Error as e: return _err(e)

@router.get("/sync")
def sync(request: Request, since:str="", limit:int=200):
    try: return p0.sync(_member(request),since,limit)
    except p0.P0Error as e: return _err(e)

@router.get("/unread")
def unread(request: Request):
    try: return p0.unread(_member(request))
    except p0.P0Error as e: return _err(e)

@router.post("/read")
async def mark_read(request: Request):
    b=await _body(request)
    try: return p0.mark_read(_member(request),b.get("other_id") or None,b.get("message_ids"))
    except p0.P0Error as e: return _err(e)

@router.get("/inbox")
def inbox(request: Request, limit:int=200, before:str=""):
    try:
        msgs=p0.inbox(_member(request),limit,before)
        return {"messages":msgs,"demo":False,**p0.inbox.page}
    except p0.P0Error as e: return _err(e)

@router.get("/conversations/{other_id}")
def history(other_id:str, request: Request, limit:int=200, before:str="", peek:int=0):
    try:
        msgs=p0.history(_member(request),other_id,limit,before,peek=bool(peek))
        return {"messages":msgs,"demo":False,**p0.history.page}
    except p0.P0Error as e: return _err(e)

@router.get("/messages/{mid}/audio")
def audio(mid:str, request: Request):
    try:
        data,mime,_=p0.audio_bytes(_member(request),mid)
        return Response(data,media_type=mime,headers={"Cache-Control":"private, no-store"})
    except p0.P0Error as e: return _err(e)

@router.post("/messages/{mid}/transcribe")
async def transcribe(mid:str, request: Request):
    b=await _body(request)
    try:
        m=_member(request); data,mime,row=p0.audio_bytes(m,mid)
        if row["transcript"]: return {"message":p0.msg_dict(row),"live":True,"cached":True}
        lang=str(b.get("language_code") or row["language_code"] or "unknown")
        result=transcribe_with_saaras(data,row["audio_name"],lang,api_key=_key(request))
        updated=p0.update_message(m,mid,transcript=result.get("transcript") or "",transcript_language=result.get("language_code") or lang)
        return {"message":updated,"live":True}
    except p0.P0Error as e: return _err(e)
    except Exception as exc: return _live_err(exc,"Listening")

@router.post("/messages/{mid}/translate")
async def translate(mid:str, request: Request):
    b=await _body(request); target=str(b.get("target_language_code") or "en-IN")
    if target not in LANGUAGES: return _err(p0.P0Error(422,"Language not supported","Please choose another language."))
    try:
        m=_member(request); row=p0.get_message(m,mid)
        text=row["transcript"] or row["body"]
        if not text: raise p0.P0Error(422,"Words needed first","Please listen and transcribe the voice message first.")
        source=row["transcript_language"] or row["language_code"] or "en-IN"
        if source=="unknown": source="en-IN"
        result=translate_with_mayura(text,source,target,api_key=_key(request))
        updated=p0.update_message(m,mid,translation=result["translated_text"],translation_language=target)
        return {"message":updated,"live":True}
    except p0.P0Error as e: return _err(e)
    except Exception as exc: return _live_err(exc,"Translation")

@router.post("/messages/{mid}/speak")
async def speak(mid:str, request: Request):
    b=await _body(request)
    try:
        m=_member(request); row=p0.get_message(m,mid)
        text=str(b.get("text") or row["translation"] or row["transcript"] or row["body"] or "")
        lang=str(b.get("language_code") or row["translation_language"] or row["language_code"] or "en-IN")
        if not text: raise p0.P0Error(422,"Words needed first","There are no words to read aloud yet.")
        audio=read_aloud_with_bulbul(text,lang,api_key=_key(request),voice=(str(b["voice"]) if b.get("voice") in ("male","female") else None))
        return Response(content=audio,media_type="audio/wav",headers={"X-Anvaya-Generated":"true","Cache-Control":"private, no-store"})
    except p0.P0Error as e: return _err(e)
    except SarvamLanguageUnsupported:
        return JSONResponse(status_code=503,content={"error":{"title":"Read-aloud not available in this language","message":"Please use the browser voice for Urdu.","retry":False},"category":"unsupported","live":False})
    except Exception as exc: return _live_err(exc,"Read-aloud")

@router.get("/events")
async def events(request: Request, since:str="", max_seconds:int=25):
    """SSE live updates (fetch-streamed with Bearer header; EventSource
    cannot send headers). Polls sync server-side; client falls back to
    30s polling on any failure. Push is never delivery proof."""
    try: m=_member(request)
    except p0.P0Error as e: return _err(e)
    max_seconds=max(1,min(int(max_seconds or 25),60))
    async def gen():
        cursor=since or request.headers.get("last-event-id","") or ""; waited=0.0
        yield "event: ready\ndata: "+json.dumps({"cursor":cursor})+"\n\n"
        while waited<max_seconds:
            if await request.is_disconnected(): return
            out=p0.sync(m,cursor,200)
            for msg in out["messages"]:
                yield "id: "+msg["created_at"]+"|"+msg["id"]+"\nevent: message\ndata: "+json.dumps(msg)+"\n\n"
            if out["messages"]:
                cursor=out["cursor"]
                yield "event: unread\ndata: "+json.dumps(out["unread"])+"\n\n"
            else:
                yield ": heartbeat\n\n"
            await asyncio.sleep(2); waited+=2
        yield "event: reconnect\ndata: "+json.dumps({"cursor":cursor})+"\n\n"
    return StreamingResponse(gen(),media_type="text/event-stream",
        headers={"Cache-Control":"private, no-store","X-Accel-Buffering":"no"})
