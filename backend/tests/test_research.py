from fastapi.testclient import TestClient
from app.main import app
from app.services import ai, research

class Fake(ai.Provider):
    name="fake";model="fake-1"
    def complete(self,messages,api_key):
        return {"reply":"## Summary\nFinding [1].\n## Analysis\nAI analysis.","model":self.model,"provider":self.name}

def _member(c):
    r=c.post("/p0/families",json={"family_name":"F","name":"Sai"});assert r.status_code==201
    return {"Authorization":"Bearer "+r.json()["token"]}

def test_research_report_export_refine_agent(tmp_path,monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH",str(tmp_path/"r.db"))
    monkeypatch.setenv("ANVAYA_MEDIA_DIR",str(tmp_path/"media"))
    monkeypatch.setenv("SARVAM_API_KEY","k")
    ai.set_provider(Fake())
    research.set_search(lambda q:[{"title":"Source A","url":"https://example.com/a","snippet":"Fact A"}])
    try:
        c=TestClient(app);h=_member(c)
        r=c.post("/research",headers=h,json={"topic":"Telugu voice tech"})
        assert r.status_code==200,r.text;d=r.json()
        assert "[1]" in d["markdown"] and "https://example.com/a" in d["markdown"]
        assert d["sources"][0]["url"].startswith("https://") and d["progress"]
        rid=d["id"]
        assert c.get(f"/research/{rid}/export?format=pdf",headers=h).content.startswith(b"%PDF")
        assert c.get(f"/research/{rid}/export?format=docx",headers=h).content[:2]==b"PK"
        r=c.post(f"/research/{rid}/refine",headers=h,json={"instruction":"shorter"})
        assert r.status_code==200 and "Summary" in r.json()["markdown"]
        # history preserved in conversation
        conv=c.get(f"/ai/conversations/{d['conversation_id']}",headers=h).json()
        assert len(conv["messages"])>=4
        # isolation
        h2=_member(TestClient(app))
        assert c.get(f"/research/{rid}",headers=h2).status_code==404
        # agent approval gate
        t=c.post("/agent/tasks",headers=h,json={"goal":"Research AI"}).json()
        assert c.post(f"/agent/tasks/{t['id']}/run",headers=h,json={"approved":False}).status_code==403
        r=c.post(f"/agent/tasks/{t['id']}/run",headers=h,json={"approved":True})
        assert r.json()["status"]=="waiting_review" and r.json()["steps"][1]["report_id"]
        # search failure honest, no invented sources
        research.set_search(lambda q:(_ for _ in ()).throw(OSError("down")))
        r=c.post("/research",headers=h,json={"topic":"x"})
        assert r.status_code==502
        research.set_search(lambda q:[])
        assert c.post("/research",headers=h,json={"topic":"x"}).status_code==404
    finally:
        ai.set_provider(ai.SarvamProvider());research.set_search(research.web_search)
