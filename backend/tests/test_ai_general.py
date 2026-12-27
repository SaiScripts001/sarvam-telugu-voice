import os
from fastapi.testclient import TestClient
from app.main import app
from app.services import ai

class Fake(ai.Provider):
    name="fake";model="fake-1"
    def complete(self,messages,api_key):
        assert api_key=="test-key-not-stored"
        return {"reply":"Hello from fake AI","model":self.model,"provider":self.name}

def _member(c):
    r=c.post("/p0/families",json={"family_name":"F","name":"Sai"})
    assert r.status_code==201,r.text
    return {"Authorization":"Bearer "+r.json()["token"]}

def test_ai_chat_stream_separate_and_owner_isolated(tmp_path,monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH",str(tmp_path/"a.db"))
    monkeypatch.setenv("ANVAYA_MEDIA_DIR",str(tmp_path/"media"))
    monkeypatch.setenv("SARVAM_API_KEY","test-key-not-stored")
    ai.set_provider(Fake())
    try:
        c=TestClient(app);h=_member(c)
        assert c.get("/ai/status",headers=h).json()["family_memory_separate"] is True
        r=c.post("/ai/chat",headers=h,json={"message":"Hi"})
        assert r.status_code==200,r.text;cid=r.json()["conversation_id"]
        assert r.json()["reply"]=="Hello from fake AI"
        conv=c.get(f"/ai/conversations/{cid}",headers=h).json()
        assert [m["role"] for m in conv["messages"]]==["user","assistant"]
        # other owner cannot read
        h2=_member(TestClient(app))
        assert c.get(f"/ai/conversations/{cid}",headers=h2).status_code==404
        # streaming SSE
        r=c.post("/ai/chat/stream",headers=h,json={"conversation_id":cid,"message":"Again"})
        assert r.status_code==200 and '"type": "delta"' in r.text and '"type": "done"' in r.text
        # key never in DB
        assert b"test-key-not-stored" not in (tmp_path/"a.db").read_bytes()
        assert c.delete(f"/ai/conversations/{cid}",headers=h).json()["deleted"] is True
        assert c.get("/ai/conversations",headers=h).json()["conversations"]==[]
    finally:
        ai.set_provider(ai.SarvamProvider())

def test_ai_no_key_honest_503(tmp_path,monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH",str(tmp_path/"b.db"))
    monkeypatch.delenv("SARVAM_API_KEY",raising=False)
    c=TestClient(app);h=_member(c)
    r=c.post("/ai/chat",headers=h,json={"message":"Hi"})
    assert r.status_code==503 and r.json()["live"] is False
    r=c.post("/ai/chat/stream",headers=h,json={"message":"Hi"})
    assert '"type": "error"' in r.text
    assert c.post("/ai/chat",json={"message":"Hi"}).status_code==401
