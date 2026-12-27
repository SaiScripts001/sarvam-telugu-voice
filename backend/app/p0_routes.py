import os
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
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
async def send(request: Request, recipient_id:str=Form(...), kind:str=Form(...),
               body:str=Form(""), language_code:str=Form("en-IN"),
               reply_to:str=Form(""), consent_confirmed:bool=Form(False),
               audio:UploadFile|None=File(None)):
    try:
        m=_member(request)
        data=None; mime=None
        if kind=="voice":
            if not consent_confirmed: raise p0.P0Error(403,"Consent needed","Please confirm this is your voice to share.")
            if audio is None: raise p0.P0Error(422,"Recording needed","Please record your voice first.")
            data=await audio.read(); mime=audio.content_type
        return p0.create_message(m,recipient_id,kind,body,language_code,data,mime,reply_to or None)
    except p0.P0Error as e: return _err(e)

@router.get("/inbox")
def inbox(request: Request):
    try: return {"messages":p0.inbox(_member(request)),"demo":False}
    except p0.P0Error as e: return _err(e)

@router.get("/conversations/{other_id}")
def history(other_id:str, request: Request):
    try: return {"messages":p0.history(_member(request),other_id),"demo":False}
    except p0.P0Error as e: return _err(e)

@router.get("/messages/{mid}/audio")
def audio(mid:str, request: Request):
    try:
        path,mime,_=p0.audio_path(_member(request),mid)
        return FileResponse(path,media_type=mime,headers={"Cache-Control":"private, no-store"})
    except p0.P0Error as e: return _err(e)

@router.post("/messages/{mid}/transcribe")
async def transcribe(mid:str, request: Request):
    b=await _body(request)
    try:
        m=_member(request); path,mime,row=p0.audio_path(m,mid)
        if row["transcript"]: return {"message":p0.msg_dict(row),"live":True,"cached":True}
        lang=str(b.get("language_code") or row["language_code"] or "unknown")
        result=transcribe_with_saaras(path.read_bytes(),path.name,lang,api_key=_key(request))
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
        audio=read_aloud_with_bulbul(text,lang,api_key=_key(request))
        return Response(content=audio,media_type="audio/wav",headers={"X-Anvaya-Generated":"true","Cache-Control":"private, no-store"})
    except p0.P0Error as e: return _err(e)
    except SarvamLanguageUnsupported:
        return JSONResponse(status_code=503,content={"error":{"title":"Read-aloud not available in this language","message":"Please use the browser voice for Urdu.","retry":False},"category":"unsupported","live":False})
    except Exception as exc: return _live_err(exc,"Read-aloud")
