"""Family calendar API: shared events, participants, RSVP, upcoming."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import calendar, p0

router = APIRouter(prefix="/calendar", tags=["family-calendar"])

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

@router.get("/events")
def list_events(request: Request, kind: str | None = None,
                upcoming_only: bool = False, within_days: int | None = None,
                limit: int = 100):
    try:
        return calendar.list_events(_member(request), kind, upcoming_only,
                                    within_days, limit)
    except p0.P0Error as e:
        return _err(e)

@router.get("/upcoming")
def upcoming(request: Request, within_days: int = 60):
    try:
        return calendar.upcoming(_member(request), within_days)
    except p0.P0Error as e:
        return _err(e)

@router.post("/events", status_code=201)
async def create(request: Request):
    b = await _body(request)
    try:
        return calendar.create(
            _member(request), str(b.get("kind") or "plan"),
            str(b.get("title") or ""), str(b.get("description") or ""),
            str(b.get("starts_at") or ""), bool(b.get("all_day", True)),
            str(b.get("recurrence") or "none"),
            str(b.get("visibility") or "family"),
            b.get("participant_ids") if isinstance(b.get("participant_ids"), list) else [],
            bool(b.get("confirm_invite")))
    except p0.P0Error as e:
        return _err(e)

@router.patch("/events/{eid}")
async def update(request: Request, eid: str):
    b = await _body(request)
    try:
        return calendar.update(_member(request), eid, b.get("title"),
                               b.get("description"), b.get("starts_at"),
                               b.get("recurrence"), b.get("visibility"))
    except p0.P0Error as e:
        return _err(e)

@router.post("/events/{eid}/rsvp")
async def rsvp(request: Request, eid: str):
    b = await _body(request)
    try:
        return calendar.rsvp(_member(request), eid, str(b.get("status") or ""))
    except p0.P0Error as e:
        return _err(e)

@router.delete("/events/{eid}")
def delete(request: Request, eid: str):
    try:
        return calendar.delete(_member(request), eid)
    except p0.P0Error as e:
        return _err(e)
