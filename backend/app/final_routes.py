"""Final experience API: distance, storytelling, trust centre, proactive."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import p0, final_experience as fx

router = APIRouter(tags=["final-experience"])

def _member(r):
    a = r.headers.get("Authorization", "")
    return p0.auth(a[7:].strip() if a.lower().startswith("bearer ") else "")
async def _body(r):
    try:
        b = await r.json(); return b if isinstance(b, dict) else {}
    except Exception:
        return {}
def _err(e):
    return JSONResponse(status_code=e.status, content=e.payload())

@router.get("/distance/profile")
def get_distance(request: Request):
    try: return fx.get_distance(_member(request))
    except p0.P0Error as e: return _err(e)

@router.put("/distance/profile")
async def set_distance(request: Request):
    b = await _body(request)
    try:
        return fx.set_distance(_member(request), str(b.get("timezone") or ""),
            str(b.get("home_timezone") or ""), str(b.get("availability") or ""),
            str(b.get("preferred_contact") or "either"),
            bool(b.get("share_availability")))
    except p0.P0Error as e: return _err(e)

@router.get("/distance/suggestions")
def distance_suggestions(request: Request):
    try: return fx.distance_suggestions(_member(request))
    except p0.P0Error as e: return _err(e)

@router.post("/family-stories", status_code=201)
async def create_story(request: Request):
    b = await _body(request)
    try:
        return fx.create_story(_member(request), str(b.get("kind") or "story"),
            str(b.get("title") or ""), b.get("memory_ids") or [],
            str(b.get("visibility") or "private"))
    except p0.P0Error as e: return _err(e)

@router.get("/family-stories")
def list_stories(request: Request):
    try: return fx.list_stories(_member(request))
    except p0.P0Error as e: return _err(e)

@router.get("/family-stories/{sid}")
def get_story(request: Request, sid: str):
    try: return fx.get_story(_member(request), sid)
    except p0.P0Error as e: return _err(e)

@router.delete("/family-stories/{sid}")
def delete_story(request: Request, sid: str):
    try: return fx.delete_story(_member(request), sid)
    except p0.P0Error as e: return _err(e)

@router.get("/trust/centre")
def trust_centre(request: Request):
    try: return fx.trust_centre(_member(request))
    except p0.P0Error as e: return _err(e)

@router.get("/trust/export")
def export_data(request: Request):
    try: return fx.export_data(_member(request))
    except p0.P0Error as e: return _err(e)

@router.post("/trust/delete-my-data")
async def delete_my_data(request: Request):
    b = await _body(request)
    try:
        return fx.delete_my_data(_member(request), str(b.get("scope") or "personal"),
                                 bool(b.get("confirm")))
    except p0.P0Error as e: return _err(e)

@router.get("/proactive/settings")
def get_proactive(request: Request):
    try: return fx.get_proactive(_member(request))
    except p0.P0Error as e: return _err(e)

@router.put("/proactive/settings")
async def set_proactive(request: Request):
    b = await _body(request)
    try:
        return fx.set_proactive(_member(request), b.get("enabled"),
            b.get("categories"), b.get("quiet_start"), b.get("quiet_end"),
            b.get("max_per_day"))
    except p0.P0Error as e: return _err(e)

@router.get("/proactive/suggestions")
def proactive_suggestions(request: Request):
    try: return fx.proactive_suggestions(_member(request))
    except p0.P0Error as e: return _err(e)

@router.post("/proactive/dismiss")
async def dismiss_proactive(request: Request):
    b = await _body(request)
    try: return fx.dismiss_proactive(_member(request), str(b.get("suggestion_id") or ""))
    except p0.P0Error as e: return _err(e)
