from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import experiences, p0
router=APIRouter(prefix="/experiences",tags=["family-experiences"])
def _member(request):
    a=request.headers.get("Authorization","")
    return p0.auth(a[7:].strip() if a.lower().startswith("bearer ") else "")
async def _body(request):
    try:
        b=await request.json(); return b if isinstance(b,dict) else {}
    except Exception: return {}
def _err(e): return JSONResponse(status_code=e.status,content=e.payload())
@router.get("")
def list_all(request:Request,kind:str|None=None):
    try: return {"experiences":experiences.list_items(_member(request),kind),"kinds":experiences.KINDS,"demo":False}
    except p0.P0Error as e: return _err(e)
@router.post("",status_code=201)
async def create(request:Request):
    b=await _body(request)
    try: return experiences.create(_member(request),str(b.get("kind") or ""),str(b.get("title") or ""),str(b.get("body") or ""),
        str(b.get("visibility") or "family"),b.get("recipient_id"),b.get("meta") if isinstance(b.get("meta"),dict) else {})
    except p0.P0Error as e: return _err(e)
@router.post("/{eid}/responses")
async def respond(eid:str,request:Request):
    b=await _body(request)
    try: return experiences.respond(_member(request),eid,str(b.get("body") or ""))
    except p0.P0Error as e: return _err(e)
@router.delete("/{eid}")
def delete(eid:str,request:Request):
    try: return experiences.delete(_member(request),eid)
    except p0.P0Error as e: return _err(e)
@router.get("/activity/feed")
def feed(request:Request,limit:int=50,type:str|None=None,kind:str|None=None,cursor:str=""):
    try: return experiences.activity(_member(request),limit,type,kind,cursor)
    except p0.P0Error as e: return _err(e)
