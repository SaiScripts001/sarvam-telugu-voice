import os
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from app.services import access,master,p0
router=APIRouter(prefix="/master",tags=["master-upgrade"])
def _err(e):return JSONResponse(status_code=e.status,content=e.payload())
def _m(r):
 a=r.headers.get("Authorization","");return p0.auth(a[7:].strip() if a.lower().startswith("bearer ") else "")
async def _b(r):
 try:
  b=await r.json();return b if isinstance(b,dict) else {}
 except Exception:return {}
def _key(r):
 e=access.get_session(r.headers.get(access.SESSION_HEADER));return e.api_key if e else os.environ.get("SARVAM_API_KEY")
@router.get("/languages")
def languages():return {"languages":master.capability_matrix(),"default":"en-IN"}
@router.get("/voice-prefs")
def get_prefs(r:Request):
 try:return {"preferences":master.prefs(_m(r))}
 except p0.P0Error as e:return _err(e)
@router.put("/voice-prefs")
async def put_prefs(r:Request):
 try:return {"preferences":master.set_prefs(_m(r),await _b(r))}
 except p0.P0Error as e:return _err(e)
@router.post("/voice-preview")
async def preview(r:Request):
 b=await _b(r)
 try:return master.preview(_m(r),str(b.get("voice") or "female"),str(b.get("language") or "en-IN"),_key(r))
 except p0.P0Error as e:return _err(e)
@router.post("/text-to-voice",status_code=201)
async def ttv(r:Request):
 b=await _b(r)
 try:return master.text_to_voice(_m(r),str(b.get("recipient_id") or ""),str(b.get("text") or ""),str(b.get("language") or "en-IN"),str(b.get("scope") or "direct"),_key(r),b.get("client_id"),voice=(str(b["voice"]) if b.get("voice") else None),reply_to=(str(b["reply_to"]) if b.get("reply_to") else None))
 except p0.P0Error as e:return _err(e)
@router.post("/connect")
async def connect(r:Request):
 b=await _b(r)
 try:return master.connect_links(_m(r),str(b.get("base") or ""))
 except p0.P0Error as e:return _err(e)
@router.get("/call/{member_id}")
def call(member_id:str,r:Request):
 try:return master.call_link(_m(r),member_id)
 except p0.P0Error as e:return _err(e)
@router.post("/checkin",status_code=201)
async def checkin(r:Request):
 b=await _b(r)
 try:return master.checkin(_m(r),str(b.get("status") or ""),str(b.get("note") or ""))
 except p0.P0Error as e:return _err(e)
@router.get("/today")
def today(r:Request):
 try:return master.today(_m(r))
 except p0.P0Error as e:return _err(e)
@router.get("/list")
def lst(r:Request):
 try:return {"items":master.list_items(_m(r))}
 except p0.P0Error as e:return _err(e)
@router.post("/list",status_code=201)
async def list_add(r:Request):
 b=await _b(r)
 try:return master.list_add(_m(r),str(b.get("title") or ""),str(b.get("category") or "groceries"),b.get("assignee_id"))
 except p0.P0Error as e:return _err(e)
@router.post("/list/{iid}/toggle")
async def list_toggle(iid:str,r:Request):
 b=await _b(r)
 try:return master.list_toggle(_m(r),iid,bool(b.get("done",True)))
 except p0.P0Error as e:return _err(e)
@router.get("/question")
def question(r:Request):
 try:_m(r);return {**master.daily_question(),"answers":master.answers(_m(r))}
 except p0.P0Error as e:return _err(e)
@router.post("/question/answer")
async def answer(r:Request):
 b=await _b(r)
 try:return master.answer_question(_m(r),str(b.get("answer") or ""),bool(b.get("save_memory")))
 except p0.P0Error as e:return _err(e)
@router.get("/ideas")
def ideas(r:Request):
 try:return {"ideas":master.ideas(_m(r))}
 except p0.P0Error as e:return _err(e)
@router.post("/ideas",status_code=201)
async def idea_add(r:Request):
 b=await _b(r)
 try:return master.idea_add(_m(r),str(b.get("title") or ""),str(b.get("body") or ""),str(b.get("visibility") or "private"))
 except p0.P0Error as e:return _err(e)
@router.delete("/ideas/{iid}")
def idea_del(iid:str,r:Request):
 try:return master.idea_delete(_m(r),iid)
 except p0.P0Error as e:return _err(e)
@router.get("/timeline")
def timeline(r:Request):
 try:return {"items":master.timeline(_m(r))}
 except p0.P0Error as e:return _err(e)
