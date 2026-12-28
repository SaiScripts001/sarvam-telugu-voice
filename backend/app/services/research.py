"""Research & reports + agent tasks, via General AI orchestrator provider.
Web sources are fetched live (DuckDuckGo HTML, no extra dependency);
if search fails we say so — never invent sources. Reports distinguish
source findings (cited) from AI analysis. Separate from Family Memory."""
import html, io, json, re, urllib.parse, urllib.request, uuid, zipfile
from app.services import ai, p0

class ResearchError(ai.AIError): pass

def _init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS research_reports(id TEXT PRIMARY KEY,owner_id TEXT NOT NULL,topic TEXT NOT NULL,
      markdown TEXT NOT NULL,sources TEXT NOT NULL,conversation_id TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS agent_tasks(id TEXT PRIMARY KEY,owner_id TEXT NOT NULL,goal TEXT NOT NULL,
      steps TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    """);c.commit()

def web_search(query,limit=6):
    """Live web search; returns [{title,url,snippet}]. Raises on failure."""
    url="https://html.duckduckgo.com/html/?q="+urllib.parse.quote(query)
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 AnvayaResearch/1.0"})
    with urllib.request.urlopen(req,timeout=15) as r:
        page=r.read(2*1024*1024).decode("utf-8","ignore")
    out=[]
    for m in re.finditer(r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',page,re.S):
        href=html.unescape(m.group(1))
        q=urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        real=q.get("uddg",[href])[0]
        clean=lambda x: html.unescape(re.sub("<[^>]+>","",x)).strip()
        if real.startswith("http"):
            out.append({"title":clean(m.group(2))[:160],"url":real,"snippet":clean(m.group(3))[:400]})
        if len(out)>=limit: break
    return out

_search=web_search
def set_search(fn):  # tests
    global _search; _search=fn

def research(owner,topic,api_key,conversation_id=None):
    topic=(topic or "").strip()
    if not topic: raise ResearchError(422,"Topic needed","Tell Anvi what to research.")
    if len(topic)>300: raise ResearchError(422,"Topic too long","Please keep the research topic under 300 characters.")
    progress=["Searching the web…"]
    try: sources=_search(topic)
    except Exception:
        raise ResearchError(502,"Research unavailable","Web search failed just now. Please retry — no sources were invented.")
    if not sources:
        raise ResearchError(404,"No sources found","No web sources found for that topic. Try different words.")
    progress.append(f"Found {len(sources)} sources. Writing report…")
    src_text="\n".join(f"[{i+1}] {s['title']} — {s['url']}\n{s['snippet']}" for i,s in enumerate(sources))
    prompt=(f"Research topic: {topic}\n\nSources:\n{src_text}\n\nWrite a structured report in Markdown with headings: "
      "## Summary, ## Key findings (cite every factual claim like [1]), ## Analysis (label as AI analysis, not source fact), "
      "## Conclusion. Use ONLY these sources for facts; if they don't cover something, say so.")
    result=ai.get_provider().complete([{"role":"user","content":prompt}],api_key)
    md=f"# {topic}\n\n"+result["reply"].strip()+"\n\n## Sources\n"+"\n".join(
        f"{i+1}. [{s['title']}]({s['url']})" for i,s in enumerate(sources))
    c=p0.connect();_init(c);now=p0._iso();rid=uuid.uuid4().hex
    if not conversation_id:
        conversation_id=ai.create_conversation(owner,"Research: "+topic[:50])["id"]
    ai.prepare(owner,conversation_id,f"Research: {topic}"); ai.finish(conversation_id,md)
    c.execute("INSERT INTO research_reports VALUES(?,?,?,?,?,?,?,?)",
      (rid,owner,topic,md,json.dumps(sources),conversation_id,now,now));c.commit()
    progress.append("Report ready.")
    return {"id":rid,"topic":topic,"markdown":md,"sources":sources,
      "conversation_id":conversation_id,"progress":progress,"live":True}

def list_reports(owner):
    c=p0.connect();_init(c)
    return [dict(r) for r in c.execute(
      "SELECT id,topic,conversation_id,created_at,updated_at FROM research_reports WHERE owner_id=? ORDER BY updated_at DESC LIMIT 50",(owner,))]

def get_report(owner,rid):
    c=p0.connect();_init(c)
    r=c.execute("SELECT * FROM research_reports WHERE id=? AND owner_id=?",(rid,owner)).fetchone()
    if not r: raise ResearchError(404,"Report not found","That report was not found.")
    d=dict(r);d["sources"]=json.loads(d["sources"]);return d

def refine(owner,rid,instruction,api_key):
    rep=get_report(owner,rid);instruction=(instruction or "").strip()
    if not instruction: raise ResearchError(422,"Instruction needed","Tell Anvi how to refine the report.")
    prompt=(f"Refine this report as instructed. Keep citations [n] and Sources section accurate; do not add new facts.\n"
      f"Instruction: {instruction}\n\nReport:\n{rep['markdown']}")
    result=ai.get_provider().complete([{"role":"user","content":prompt}],api_key)
    md=result["reply"].strip()
    c=p0.connect();_init(c)
    c.execute("UPDATE research_reports SET markdown=?,updated_at=? WHERE id=?",(md,p0._iso(),rid));c.commit()
    if rep["conversation_id"]:
        ai.prepare(owner,rep["conversation_id"],f"Refine: {instruction}");ai.finish(rep["conversation_id"],md)
    return get_report(owner,rid)

def _plain(md):
    return [re.sub(r"\*\*|\[([^\]]+)\]\([^)]+\)",r"\1",l).strip() for l in md.splitlines()]

def export_pdf(rep):
    lines=[]
    for l in _plain(rep["markdown"]):
        while len(l)>95: lines.append(l[:95]);l=l[95:]
        lines.append(l)
    pages=[lines[i:i+45] for i in range(0,max(len(lines),1),45)]
    objs=[]; 
    def obj(s): objs.append(s.encode() if isinstance(s,str) else s); return len(objs)
    font=obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids=[]
    for pg in pages:
        text="BT /F1 11 Tf 50 790 Td 14 TL "+" ".join(
          f"({l.replace(chr(92),'').replace('(','').replace(')','')[:95]}) Tj T*" for l in pg)+" ET"
        stream=obj(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream")
        page_ids.append(obj(f"<< /Type /Page /Parent {{PAGES}} 0 R /MediaBox [0 0 595 842] /Contents {stream} 0 R /Resources << /Font << /F1 {font} 0 R >> >> >>"))
    pages_id=obj("<< /Type /Pages /Kids ["+" ".join(f"{p} 0 R" for p in page_ids)+f"] /Count {len(page_ids)} >>")
    objs=[o.replace(b"{PAGES}",str(pages_id).encode()) for o in objs]
    catalog=obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")
    out=b"%PDF-1.4\n";offsets=[]
    for i,o in enumerate(objs,1):
        offsets.append(len(out));out+=f"{i} 0 obj\n".encode()+o+b"\nendobj\n"
    xref=len(out)
    out+=f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for off in offsets: out+=f"{off:010d} 00000 n \n".encode()
    out+=f"trailer << /Size {len(objs)+1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out

def export_docx(rep):
    paras="".join(f"<w:p><w:r><w:t xml:space='preserve'>{html.escape(l)}</w:t></w:r></w:p>"
                   for l in _plain(rep["markdown"]))
    doc=(f"<?xml version='1.0'?><w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
         f"<w:body>{paras}</w:body></w:document>")
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml","<?xml version='1.0'?><Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Default Extension='xml' ContentType='application/xml'/><Override PartName='/word/document.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'/></Types>")
        z.writestr("_rels/.rels","<?xml version='1.0'?><Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument' Target='word/document.xml'/></Relationships>")
        z.writestr("word/document.xml",doc)
    return buf.getvalue()

# ---- Agent / Work Mode: plan -> approve -> execute supported steps ----
def create_task(owner,goal):
    goal=(goal or "").strip()
    if not goal: raise ResearchError(422,"Goal needed","Tell Anvi the task goal.")
    steps=[{"title":"Understand goal: "+goal[:80],"status":"pending","needs_approval":False},
           {"title":"Research topic and prepare report","status":"pending","needs_approval":True},
           {"title":"Review result with you","status":"pending","needs_approval":False}]
    c=p0.connect();_init(c);now=p0._iso();tid=uuid.uuid4().hex
    c.execute("INSERT INTO agent_tasks VALUES(?,?,?,?,?,?,?)",(tid,owner,goal,json.dumps(steps),"planned",now,now));c.commit()
    return get_task(owner,tid)

def get_task(owner,tid):
    c=p0.connect();_init(c)
    r=c.execute("SELECT * FROM agent_tasks WHERE id=? AND owner_id=?",(tid,owner)).fetchone()
    if not r: raise ResearchError(404,"Task not found","That task was not found.")
    d=dict(r);d["steps"]=json.loads(d["steps"]);return d

def run_task(owner,tid,approved,api_key):
    task=get_task(owner,tid)
    if not approved:
        raise ResearchError(403,"Approval needed","Approve the plan before Anvi runs it. Nothing was done.")
    steps=task["steps"];steps[0]["status"]="done";steps[1]["status"]="running"
    try:
        rep=research(owner,task["goal"],api_key)
        steps[1]["status"]="done";steps[1]["report_id"]=rep["id"];steps[2]["status"]="waiting_review";status="waiting_review"
    except Exception as e:
        steps[1]["status"]="failed";steps[1]["error"]=getattr(e,"message",str(e));status="failed"
    c=p0.connect();_init(c)
    c.execute("UPDATE agent_tasks SET steps=?,status=?,updated_at=? WHERE id=?",
      (json.dumps(steps),status,p0._iso(),tid));c.commit()
    return get_task(owner,tid)
