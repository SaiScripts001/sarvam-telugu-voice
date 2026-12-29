from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import notifications, p0

router = APIRouter(prefix="/notifications", tags=["notifications"])

def _err(e): return JSONResponse(status_code=e.status, content=e.payload())
def _member(request):
    auth = request.headers.get("Authorization", "")
    return p0.auth(auth[7:].strip() if auth.lower().startswith("bearer ") else "")
async def _body(request):
    try:
        b = await request.json(); return b if isinstance(b, dict) else {}
    except Exception: return {}

@router.get("/status")
def status(request: Request):
    try: return notifications.get_prefs(_member(request))
    except p0.P0Error as e: return _err(e)

@router.post("/subscribe")
async def subscribe(request: Request):
    try: return notifications.subscribe(_member(request), await _body(request))
    except p0.P0Error as e: return _err(e)

@router.post("/unsubscribe")
async def unsubscribe(request: Request):
    b = await _body(request)
    try: return notifications.unsubscribe(_member(request), str(b.get("endpoint") or ""))
    except p0.P0Error as e: return _err(e)

@router.put("/preferences")
async def preferences(request: Request):
    try: return notifications.set_prefs(_member(request), await _body(request))
    except p0.P0Error as e: return _err(e)

@router.get("/history")
def history(request: Request):
    try: return notifications.history(_member(request))
    except p0.P0Error as e: return _err(e)

@router.post("/read-all")
def read_all(request: Request):
    try: return notifications.mark_read(_member(request))
    except p0.P0Error as e: return _err(e)

@router.get("/{nid}/resolve")
def resolve(nid: str, request: Request):
    try: return notifications.resolve(_member(request), nid)
    except p0.P0Error as e: return _err(e)

@router.post("/{nid}/read")
def read_one(nid: str, request: Request):
    try: return notifications.mark_read(_member(request), nid)
    except p0.P0Error as e: return _err(e)
