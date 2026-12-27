import os
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from app.ai_routes import _body, _err, _key, _owner
from app.services import research

router=APIRouter(tags=["research-agent"])

@router.post("/research")
async def do_research(request:Request):
    b=await _body(request)
    try: return research.research(_owner(request),str(b.get("topic") or ""),_key(request),b.get("conversation_id"))
    except Exception as e: return _err(e)
@router.get("/research")
def list_research(request:Request):
    try: return {"reports":research.list_reports(_owner(request))}
    except Exception as e: return _err(e)
@router.get("/research/{rid}")
def get_research(rid:str,request:Request):
    try: return research.get_report(_owner(request),rid)
    except Exception as e: return _err(e)
@router.post("/research/{rid}/refine")
async def refine_research(rid:str,request:Request):
    b=await _body(request)
    try: return research.refine(_owner(request),rid,str(b.get("instruction") or ""),_key(request))
    except Exception as e: return _err(e)
@router.get("/research/{rid}/export")
def export_research(rid:str,request:Request,format:str="pdf"):
    try:
        rep=research.get_report(_owner(request),rid)
        if format=="docx":
            return Response(research.export_docx(rep),media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              headers={"Content-Disposition":f'attachment; filename="anvaya-report-{rid[:8]}.docx"'})
        return Response(research.export_pdf(rep),media_type="application/pdf",
          headers={"Content-Disposition":f'attachment; filename="anvaya-report-{rid[:8]}.pdf"'})
    except Exception as e: return _err(e)
@router.post("/agent/tasks",status_code=201)
async def create_task(request:Request):
    b=await _body(request)
    try: return research.create_task(_owner(request),str(b.get("goal") or ""))
    except Exception as e: return _err(e)
@router.get("/agent/tasks/{tid}")
def get_task(tid:str,request:Request):
    try: return research.get_task(_owner(request),tid)
    except Exception as e: return _err(e)
@router.post("/agent/tasks/{tid}/run")
async def run_task(tid:str,request:Request):
    b=await _body(request)
    try: return research.run_task(_owner(request),tid,bool(b.get("approved")),_key(request))
    except Exception as e: return _err(e)
