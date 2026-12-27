import pytest
from fastapi.testclient import TestClient
@pytest.fixture()
def clients(tmp_path,monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH",str(tmp_path/"a.db"))
    monkeypatch.setenv("ANVAYA_MEDIA_DIR",str(tmp_path/"media"))
    monkeypatch.delenv("SARVAM_API_KEY",raising=False)
    from app.main import app
    return TestClient(app),TestClient(app)
def test_anvi_family_and_draft(clients):
    a,b=clients
    sai=a.post("/p0/families",json={"family_name":"F","name":"Sai","relationship":"Son"}).json()
    ah={"Authorization":"Bearer "+sai["token"]}
    code=a.post("/p0/invitations",json={},headers=ah).json()["code"]
    amma=b.post("/p0/join",json={"code":code,"name":"Lakshmi","relationship":"Mother"}).json()
    bh={"Authorization":"Bearer "+amma["token"]}
    a.post("/p0/messages",headers=ah,data={"recipient_id":amma["member"]["id"],"kind":"text","body":"Amma dinner ready"})
    r=a.post("/anvi/ask",headers=ah,json={"question":"Amma em message pampinchindi?"})
    assert r.status_code==200 and r.json()["member"]["name"]=="Lakshmi"
    d=a.post("/anvi/draft",headers=ah,json={"recipient":"amma","text":"Love you Amma"}).json()["draft"]
    assert d["sent"] is False
    no=a.post(f"/anvi/draft/{d['id']}/confirm",headers=ah,json={"approved":False}).json()
    assert no["sent"] is False
    yes=a.post(f"/anvi/draft/{d['id']}/confirm",headers=ah,json={"approved":True}).json()
    assert yes["sent"] is True
    inbox=b.get("/p0/inbox",headers=bh).json()["messages"]
    assert any(m["body"]=="Love you Amma" for m in inbox)
    assert a.get("/anvi/tools").status_code==200

def test_anvi_voice_pipeline_mocked(clients,monkeypatch):
    from app.services import sarvam
    monkeypatch.setattr(sarvam,"transcribe_with_saaras",lambda *a,**k:{"transcript":"Amma em message pampinchindi?","language_code":"te-IN"})
    monkeypatch.setattr(sarvam,"translate_with_mayura",lambda *a,**k:{"translated_text":"Amma annaru"})
    monkeypatch.setattr(sarvam,"read_aloud_with_bulbul",lambda *a,**k:b"RIFFfake")
    a,b=clients
    sai=a.post("/p0/families",json={"family_name":"F","name":"Sai","relationship":"Son"}).json()
    ah={"Authorization":"Bearer "+sai["token"]}
    code=a.post("/p0/invitations",json={},headers=ah).json()["code"]
    amma=b.post("/p0/join",json={"code":code,"name":"Lakshmi","relationship":"Mother"}).json()
    a.post("/p0/messages",headers=ah,data={"recipient_id":amma["member"]["id"],"kind":"text","body":"Dinner ready"})
    # no key -> honest 503, nothing faked
    r=a.post("/anvi/voice",headers=ah,files={"file":("v.webm",b"x","audio/webm")})
    assert r.status_code==503
    from app.services import anvi
    out=anvi.voice_turn(sai["member"],b"x","v.webm","te-IN","te-IN","test-key")
    assert out["transcript"] and out["audio_base64"] and "Lakshmi" in out["answer"]
    assert anvi.audit(sai["member"])["audit"]
