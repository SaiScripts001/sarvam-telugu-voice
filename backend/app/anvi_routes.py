import os
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import access, anvi, p0, voice_profile
router=APIRouter(prefix="/anvi",tags=["anvi"])
def _member(r):
    a=r.headers.get("Authorization","")
    return p0.auth(a[7:].strip() if a.lower().startswith("bearer ") else "")
def _key(r):
    e=access.get_session(r.headers.get(access.SESSION_HEADER))
    return e.api_key if e else os.environ.get("SARVAM_API_KEY")
async def _body(r):
    try:
        b=await r.json(); return b if isinstance(b,dict) else {}
    except Exception: return {}
def _err(e): return JSONResponse(status_code=e.status,content=e.payload())
@router.get("/status")
def status(): return {"anvi":True,"tools":anvi.TOOLS,"voice":{"stt":"saaras","translate":"mayura","tts":"bulbul","live_verified":False}}
@router.get("/tools")
def tools(): return {"tools":anvi.TOOLS}
@router.post("/identify")
async def identify(request:Request):
    b=await _body(request)
    try: return anvi.identify(_member(request),str(b.get("query") or ""))
    except p0.P0Error as e: return _err(e)
@router.post("/ask")
async def ask(request:Request):
    b=await _body(request)
    try: return anvi.ask(_member(request),str(b.get("question") or ""),_key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/context")
async def context(request:Request):
    b=await _body(request)
    try: return anvi.contextual(_member(request),str(b.get("context_type") or ""),str(b.get("context_id") or ""),str(b.get("intent") or "explain"),str(b.get("question") or ""),_key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/draft")
async def draft(request:Request):
    b=await _body(request)
    try: return anvi.draft(_member(request),str(b.get("recipient") or ""),str(b.get("text") or ""))
    except p0.P0Error as e: return _err(e)
@router.post("/draft/{draft_id}/confirm")
async def confirm(request:Request,draft_id:str):
    b=await _body(request)
    try: return anvi.confirm_send(_member(request),draft_id,bool(b.get("approved")))
    except p0.P0Error as e: return _err(e)
from fastapi import File, Form, UploadFile
@router.get("/audit")
def audit(request:Request):
    try: return anvi.audit(_member(request))
    except p0.P0Error as e: return _err(e)
@router.post("/voice")
async def voice(request:Request,file:UploadFile=File(...),language:str=Form("unknown"),
                reply_language:str=Form(""),speak:bool=Form(True)):
    try:
        return anvi.voice_turn(_member(request),await file.read(25*1024*1024+1),file.filename,
            language,reply_language or None,_key(request),speak)
    except p0.P0Error as e: return _err(e)

@router.post("/voice-profile/enroll",status_code=201)
async def vp_enroll(request:Request,file:UploadFile=File(...),name:str=Form(""),language:str=Form("en-IN"),consent_confirmed:bool=Form(False),target_member_id:str=Form("")):
    try: return voice_profile.enroll(_member(request),await file.read(50*1024*1024+1),file.filename,name,language,consent_confirmed,_key(request),target_member_id or None)
    except p0.P0Error as e: return _err(e)
@router.get("/voice-profile")
def vp_list(request:Request):
    try: return voice_profile.list_mine(_member(request))
    except p0.P0Error as e: return _err(e)
@router.post("/voice-profile/{pid}/preview")
async def vp_preview(request:Request,pid:str):
    b=await _body(request)
    try: return voice_profile.preview(_member(request),pid,str(b.get("text") or ""),str(b.get("language") or "en-IN"),_key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/voice-profile/{pid}/status")
async def vp_status(request:Request,pid:str):
    b=await _body(request)
    try: return voice_profile.set_status(_member(request),pid,str(b.get("status") or ""),_key(request))
    except p0.P0Error as e: return _err(e)
@router.delete("/voice-profile/{pid}")
def vp_delete(request:Request,pid:str):
    try: return voice_profile.delete(_member(request),pid,_key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/voice-draft")
async def vp_draft(request:Request):
    b=await _body(request)
    try: return voice_profile.draft_voice(_member(request),str(b.get("recipient") or ""),str(b.get("text") or ""),str(b.get("language") or "en-IN"),str(b.get("mode") or "bulbul"),str(b.get("profile_id") or ""),_key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/voice-draft/{draft_id}/confirm")
async def vp_confirm(request:Request,draft_id:str):
    b=await _body(request)
    try: return voice_profile.confirm_voice(_member(request),draft_id,bool(b.get("approved")))
    except p0.P0Error as e: return _err(e)
@router.post("/digest/schedule")
async def digest_schedule(request:Request):
    b=await _body(request)
    try: return voice_profile.set_schedule(_member(request),b.get("weekday",6),b.get("time_local","09:00"),bool(b.get("enabled",True)))
    except p0.P0Error as e: return _err(e)
@router.get("/digest/schedule")
def digest_schedule_get(request:Request):
    try: return voice_profile.get_schedule(_member(request))
    except p0.P0Error as e: return _err(e)
@router.post("/digest/run-due")
def digest_run(request:Request):
    try: return voice_profile.run_due(_member(request),_key(request))
    except p0.P0Error as e: return _err(e)
