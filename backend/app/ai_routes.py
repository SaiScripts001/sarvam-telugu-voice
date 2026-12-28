import json, os
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from app.services import access, ai, p0
from app.services.sarvam import SarvamNotConfigured, categorize_sarvam_error

router=APIRouter(prefix="/ai",tags=["general-ai"])

def _member(request):
    auth=request.headers.get("Authorization","")
    if auth.lower().startswith("bearer ") and auth[7:].strip():
        return p0.auth(auth[7:].strip())
    return None
def _owner(request):
    return ai.owner_id(_member(request),request.headers.get(access.SESSION_HEADER))
def _personal_context(request,message):
    member=_member(request)
    if member is None: return None
    from app.services import personalisation
    return personalisation.context_prompt(member,message)
def _key(request):
    e=access.get_session(request.headers.get(access.SESSION_HEADER))
    return e.api_key if e else os.environ.get("SARVAM_API_KEY")
async def _body(request):
    try:
        b=await request.json();return b if isinstance(b,dict) else {}
    except Exception: return {}
def _err(e):
    if isinstance(e,(ai.AIError,p0.P0Error)):
        return JSONResponse(status_code=e.status,content=e.payload())
    cat=categorize_sarvam_error(e)
    status={"invalid_key":401,"quota":429,"not_configured":503}.get(cat,502)
    return JSONResponse(status_code=status,content={"error":{"title":"Anvaya AI is not available just now","message":"Connect your own Sarvam key or try again. Nothing was sent.","retry":True},"category":cat,"live":False,"demo":False})

@router.get("/status")
def status(request:Request):
    return {"general_ai":True,"provider":ai.get_provider().name,"model":ai.get_provider().model,
      "key_configured":bool(_key(request)),"streaming":True,"family_memory_separate":True,"demo":False}
@router.get("/conversations")
def list_convs(request:Request):
    try: return {"conversations":ai.list_conversations(_owner(request))}
    except Exception as e: return _err(e)
@router.post("/conversations",status_code=201)
async def create_conv(request:Request):
    b=await _body(request)
    try: return ai.create_conversation(_owner(request),str(b.get("title") or "New chat"))
    except Exception as e: return _err(e)
@router.get("/conversations/{cid}")
def get_conv(cid:str,request:Request):
    try: return ai.get_conversation(_owner(request),cid)
    except Exception as e: return _err(e)
@router.delete("/conversations")
def delete_all_convs(request:Request):
    try:
        result=ai.delete_all_conversations(_owner(request))
        m=_member(request)
        if m:
            from app.services import personalisation
            personalisation.audit(m,"conversations_deleted_all","ai_conversation",str(result["deleted"]))
        return result
    except Exception as e: return _err(e)
@router.delete("/conversations/{cid}")
def delete_conv(cid:str,request:Request):
    try:
        result=ai.delete_conversation(_owner(request),cid)
        m=_member(request)
        if m:
            from app.services import personalisation
            personalisation.audit(m,"conversation_deleted","ai_conversation",cid)
        return result
    except Exception as e: return _err(e)
@router.post("/chat")
async def chat(request:Request):
    b=await _body(request)
    try: return ai.chat(_owner(request),b.get("conversation_id"),str(b.get("message") or ""),_key(request),
                        personal_context=_personal_context(request,str(b.get("message") or "")))
    except Exception as e: return _err(e)
@router.post("/chat/stream")
async def chat_stream(request:Request):
    b=await _body(request)
    try: owner=_owner(request); pctx=_personal_context(request,str(b.get("message") or ""))
    except Exception as e: return _err(e)
    key=_key(request)
    def gen():
        try:
            for ev in ai.stream_chat(owner,b.get("conversation_id"),str(b.get("message") or ""),key,personal_context=pctx):
                yield "data: "+json.dumps(ev,ensure_ascii=False)+"\n\n"
        except Exception as e:
            cat=categorize_sarvam_error(e) if not isinstance(e,ai.AIError) else "request"
            yield "data: "+json.dumps({"type":"error","category":cat,"message":"Anvaya AI could not reply. Connect your own Sarvam key or try again."})+"\n\n"
    return StreamingResponse(gen(),media_type="text/event-stream",
      headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
