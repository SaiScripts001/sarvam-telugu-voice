import pytest
from fastapi.testclient import TestClient

@pytest.fixture()
def fam(tmp_path, monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH", str(tmp_path/"a.db"))
    monkeypatch.setenv("ANVAYA_MEDIA_DIR", str(tmp_path/"media"))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    from app.main import app
    c = TestClient(app)
    sai = c.post("/p0/families", json={"family_name":"F","name":"Sai","relationship":"Son"}).json()
    ah = {"Authorization": "Bearer " + sai["token"]}
    def join(name, rel):
        code = c.post("/p0/invitations", json={}, headers=ah).json()["code"]
        j = c.post("/p0/join", json={"code":code,"name":name,"relationship":rel}).json()
        return j, {"Authorization": "Bearer " + j["token"]}
    amma, bh = join("Amma", "Mother")
    anna, ch = join("Anna", "Brother")
    # Sai<->Amma private; Anna must never see it
    c.post("/p0/messages", headers=bh, data={"recipient_id":sai["member"]["id"],
           "kind":"text","body":"Sunday biryani at home, secret recipe"})
    c.post("/p0/messages", headers=ah, data={"recipient_id":amma["member"]["id"],
           "kind":"voice","consent_confirmed":"true"},
           files={"audio":("v.webm",b"voice-bytes","audio/webm")})
    return c, sai, ah, amma, bh, anna, ch

def test_search_ask_summary_digest_permission(fam):
    c, sai, ah, amma, bh, anna, ch = fam
    r = c.get("/family-ai/search", params={"q":"biryani"}, headers=ah).json()
    assert len(r["results"]) == 1 and r["results"][0]["sender"] == "Amma"
    # isolation: Anna cannot find Sai-Amma private message
    assert c.get("/family-ai/search", params={"q":"biryani"}, headers=ch).json()["results"] == []
    assert c.get("/family-ai/search", params={"q":"biryani"}).status_code == 401
    # relationship-aware ask with citations, extractive without key
    a = c.post("/family-ai/ask", json={"question":"What did Mother say about biryani?"}, headers=ah).json()
    assert a["sources"] and "[source:" in a["answer"] and a["live_ai"] is False
    # no fabrication
    n = c.post("/family-ai/ask", json={"question":"quantum spaceship launch"}, headers=ah).json()
    assert n["sources"] == [] and "could not find" in n["answer"]
    # summary + voice citation has playback url
    s = c.post("/family-ai/summary", json={"days":7}, headers=ah).json()
    assert any(x["has_audio"] and x["audio_url"] for x in s["sources"])
    # digest preview-only, share needs approval
    d = c.post("/family-ai/digest/preview", json={}, headers=ah).json()
    assert d["preview_only"] is True
    bad = c.post("/family-ai/digest/share", headers=ah, json={
        "recipient_id":amma["member"]["id"],"text":d["digest"],"approved":False})
    assert bad.status_code == 403
    ok = c.post("/family-ai/digest/share", headers=ah, json={
        "recipient_id":amma["member"]["id"],"text":d["digest"],"approved":True})
    assert ok.status_code == 201
    inbox = c.get("/p0/inbox", headers=bh).json()["messages"]
    assert any("family week" in (m["body"] or "") for m in inbox)
