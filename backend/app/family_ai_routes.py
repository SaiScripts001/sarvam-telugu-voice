import os
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import access, family_ai, p0

router = APIRouter(prefix="/family-ai", tags=["family-intelligence"])

def _member(request):
    auth = request.headers.get("Authorization", "")
    return p0.auth(auth[7:].strip() if auth.lower().startswith("bearer ") else "")
def _key(request):
    e = access.get_session(request.headers.get(access.SESSION_HEADER))
    return e.api_key if e else os.environ.get("SARVAM_API_KEY")
async def _body(request):
    try:
        b = await request.json(); return b if isinstance(b, dict) else {}
    except Exception: return {}
def _err(e): return JSONResponse(status_code=e.status, content=e.payload())

@router.get("/status")
def status(): return {"family_intelligence": True, "permission": "sender-or-recipient only",
                      "general_memory_separate": True, "demo": False}
@router.get("/search")
def search(request: Request, q: str = "", member: str = ""):
    try: return family_ai.search(_member(request), q, member)
    except p0.P0Error as e: return _err(e)
@router.post("/summary")
async def summary(request: Request):
    b = await _body(request)
    try: return family_ai.summary(_member(request), int(b.get("days") or 7),
                                  str(b.get("member") or ""), _key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/ask")
async def ask(request: Request):
    b = await _body(request)
    try: return family_ai.ask(_member(request), str(b.get("question") or ""), _key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/digest/preview")
async def digest_preview(request: Request):
    try: return family_ai.digest_preview(_member(request), _key(request))
    except p0.P0Error as e: return _err(e)
@router.post("/digest/share", status_code=201)
async def digest_share(request: Request):
    b = await _body(request)
    try: return family_ai.digest_share(_member(request), str(b.get("recipient_id") or ""),
                                       str(b.get("text") or ""), bool(b.get("approved")))
    except p0.P0Error as e: return _err(e)

@router.get("/memories")
def memories(request: Request):
    try: return family_ai.list_memories(_member(request))
    except p0.P0Error as e: return _err(e)
@router.post("/memories", status_code=201)
async def save_memory(request: Request):
    b = await _body(request)
    try: return family_ai.save_memory(_member(request), str(b.get("message_id") or ""),
                                       str(b.get("title") or ""), str(b.get("visibility") or "private"),
                                       b.get("category"), str(b.get("description") or ""),
                                       b.get("occurred_on"))
    except p0.P0Error as e: return _err(e)
@router.delete("/memories/{mid}")
def delete_memory(request: Request, mid: str):
    try: return family_ai.delete_memory(_member(request), mid)
    except p0.P0Error as e: return _err(e)
@router.post("/memories/{mid}/share")
async def share_memory(request: Request, mid: str):
    b = await _body(request)
    try: return family_ai.share_memory(_member(request), mid, str(b.get("member_id") or ""))
    except p0.P0Error as e: return _err(e)
@router.post("/memories/{mid}/revoke")
async def revoke_share(request: Request, mid: str):
    b = await _body(request)
    try: return family_ai.revoke_share(_member(request), mid, str(b.get("member_id") or "") or None)
    except p0.P0Error as e: return _err(e)
@router.get("/collections")
def collections(request: Request):
    try: return family_ai.list_collections(_member(request))
    except p0.P0Error as e: return _err(e)
@router.post("/collections", status_code=201)
async def create_collection(request: Request):
    b = await _body(request)
    try: return family_ai.create_collection(_member(request), str(b.get("name") or ""))
    except p0.P0Error as e: return _err(e)
@router.post("/collections/{cid}/memories")
async def collection_add(request: Request, cid: str):
    b = await _body(request)
    try: return family_ai.collection_add(_member(request), cid, str(b.get("memory_id") or ""))
    except p0.P0Error as e: return _err(e)
@router.delete("/collections/{cid}/memories/{mid}")
def collection_remove(request: Request, cid: str, mid: str):
    try: return family_ai.collection_remove(_member(request), cid, mid)
    except p0.P0Error as e: return _err(e)
@router.delete("/collections/{cid}")
def delete_collection(request: Request, cid: str):
    try: return family_ai.delete_collection(_member(request), cid)
    except p0.P0Error as e: return _err(e)

@router.get("/memories/timeline")
def memory_timeline(request: Request, q: str = "", category: str | None = None,
                    year: int | None = None, month: int | None = None,
                    limit: int = 50, cursor: str = ""):
    try: return family_ai.timeline(_member(request), q, category, year, month, limit, cursor)
    except p0.P0Error as e: return _err(e)
@router.patch("/memories/{mid}")
async def update_memory(request: Request, mid: str):
    b = await _body(request)
    try: return family_ai.update_memory(_member(request), mid, b.get("title"),
        b.get("category"), b.get("description"), b.get("occurred_on"), b.get("visibility"))
    except p0.P0Error as e: return _err(e)
