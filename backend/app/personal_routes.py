"""Personalisation API: consent memory lifecycle, action context, suggestions."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.services import p0, personalisation as pers

router = APIRouter(prefix="/anvi/personal", tags=["personalisation"])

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

@router.get("/memories")
def list_memories(request: Request):
    try:
        m = _member(request)
        return {"memories": pers.list_mine(m),
                "personalisation_enabled": pers.is_enabled(m),
                "note": "Only approved memories are used by Anvi. Proposed ones wait for your permission."}
    except p0.P0Error as e:
        return _err(e)

@router.post("/memories", status_code=201)
async def create_memory(request: Request):
    b = await _body(request)
    try:
        return pers.create(_member(request), str(b.get("kind") or "preference"),
                           str(b.get("key") or ""), str(b.get("value") or ""),
                           str(b.get("source") or "explicit"),
                           bool(b.get("consent_confirmed")))
    except p0.P0Error as e:
        return _err(e)

@router.post("/observe")
async def observe(request: Request):
    b = await _body(request)
    try:
        result = pers.observe(_member(request), str(b.get("text") or ""))
        return result or {"proposal": None}
    except p0.P0Error as e:
        return _err(e)

@router.post("/memories/{mid}/approve")
def approve(request: Request, mid: str):
    try:
        return pers.approve(_member(request), mid)
    except p0.P0Error as e:
        return _err(e)

@router.post("/memories/{mid}/revoke")
def revoke(request: Request, mid: str):
    try:
        return pers.revoke(_member(request), mid)
    except p0.P0Error as e:
        return _err(e)

@router.patch("/memories/{mid}")
async def correct(request: Request, mid: str):
    b = await _body(request)
    try:
        return pers.correct(_member(request), mid, str(b.get("value") or ""),
                            bool(b.get("consent_confirmed")))
    except p0.P0Error as e:
        return _err(e)

@router.delete("/memories/{mid}")
def delete(request: Request, mid: str):
    try:
        return pers.delete(_member(request), mid)
    except p0.P0Error as e:
        return _err(e)

@router.delete("/memories")
def delete_all(request: Request):
    try:
        return pers.delete_all(_member(request))
    except p0.P0Error as e:
        return _err(e)

@router.get("/context")
def context(request: Request, q: str = ""):
    try:
        return {"context": pers.context_for(_member(request), q)}
    except p0.P0Error as e:
        return _err(e)

@router.post("/actions")
async def record_action(request: Request):
    b = await _body(request)
    try:
        return pers.record_action(_member(request), str(b.get("action") or ""),
                                  str(b.get("detail") or ""))
    except p0.P0Error as e:
        return _err(e)

@router.get("/suggestions")
def suggestions(request: Request):
    try:
        return pers.suggestions(_member(request))
    except p0.P0Error as e:
        return _err(e)

@router.get("/reminders")
def reminders(request: Request, within_days: int = 30):
    try:
        return pers.reminders(_member(request), within_days)
    except p0.P0Error as e:
        return _err(e)

@router.post("/reminders/{mid}/dismiss")
async def dismiss_reminder(request: Request, mid: str):
    b = await _body(request)
    try:
        return pers.dismiss_reminder(_member(request), mid, str(b.get("occurrence") or ""))
    except p0.P0Error as e:
        return _err(e)

@router.get("/audit")
def audit(request: Request, limit: int = 100):
    try:
        return pers.audit_history(_member(request), limit)
    except p0.P0Error as e:
        return _err(e)

@router.get("/settings")
def settings(request: Request):
    try:
        m = _member(request)
        return {"personalisation_enabled": pers.is_enabled(m),
                "note": "When off, Anvi uses no personal memories, suggestions or action history."}
    except p0.P0Error as e:
        return _err(e)

@router.put("/settings")
async def update_settings(request: Request):
    b = await _body(request)
    try:
        if "personalisation_enabled" not in b:
            raise p0.P0Error(422, "Please check",
                             "Say whether personalisation should be on or off.", retry=False)
        return pers.set_enabled(_member(request), bool(b.get("personalisation_enabled")))
    except p0.P0Error as e:
        return _err(e)
