import os
import pytest
from fastapi.testclient import TestClient

@pytest.fixture()
def clients(tmp_path, monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH", str(tmp_path/"a.db"))
    monkeypatch.setenv("ANVAYA_MEDIA_DIR", str(tmp_path/"media"))
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    from app.main import app
    return TestClient(app), TestClient(app), TestClient(app)  # device A, B, outsider

def test_two_device_voice_journey(clients, monkeypatch):
    a,b,out = clients
    fam = a.post("/p0/families", json={"family_name":"Sai Family","name":"Sai","relationship":"Son","language_code":"en-IN"})
    assert fam.status_code==201, fam.text
    sai=fam.json(); ah={"Authorization":"Bearer "+sai["token"]}
    inv=a.post("/p0/invitations",json={},headers=ah); assert inv.status_code==201
    code=inv.json()["code"]
    joined=b.post("/p0/join",json={"code":code,"name":"Amma","relationship":"Mother","language_code":"te-IN"})
    assert joined.status_code==201, joined.text
    amma=joined.json(); bh={"Authorization":"Bearer "+amma["token"]}
    # invite single-use
    assert out.post("/p0/join",json={"code":code,"name":"X"}).status_code==410
    # unauthorized
    assert out.get("/p0/inbox").status_code==401
    assert out.get("/p0/members",headers={"Authorization":"Bearer bad"}).status_code==401
    # voice A -> B
    sent=a.post("/p0/messages",headers=ah,data={"recipient_id":amma["member"]["id"],"kind":"voice","language_code":"en-IN","consent_confirmed":"true"},
                files={"audio":("v.webm",b"fake-webm-audio","audio/webm")})
    assert sent.status_code==201, sent.text
    mid=sent.json()["id"]
    inbox=b.get("/p0/inbox",headers=bh).json()["messages"]
    assert any(m["id"]==mid and m["has_audio"] for m in inbox)
    play=b.get(f"/p0/messages/{mid}/audio",headers=bh)
    assert play.status_code==200 and play.content==b"fake-webm-audio"
    assert out.get(f"/p0/messages/{mid}/audio",headers={"Authorization":"Bearer bad"}).status_code==401
    # Sarvam mocked at adapter boundary (live needs real key)
    import app.p0_routes as routes
    monkeypatch.setattr(routes,"transcribe_with_saaras",lambda *a,**k:{"transcript":"Hello Amma","language_code":"en-IN"})
    monkeypatch.setattr(routes,"translate_with_mayura",lambda *a,**k:{"translated_text":"హలో అమ్మ"})
    monkeypatch.setattr(routes,"read_aloud_with_bulbul",lambda *a,**k:b"RIFFfakewav")
    tr=b.post(f"/p0/messages/{mid}/transcribe",json={},headers=bh)
    assert tr.json()["message"]["transcript"]=="Hello Amma"
    tl=b.post(f"/p0/messages/{mid}/translate",json={"target_language_code":"te-IN"},headers=bh)
    assert tl.json()["message"]["translation"]=="హలో అమ్మ"
    sp=b.post(f"/p0/messages/{mid}/speak",json={},headers=bh)
    assert sp.status_code==200 and sp.content.startswith(b"RIFF")
    # text + voice replies B -> A, persistent history both sides
    r1=b.post("/p0/messages",headers=bh,data={"recipient_id":sai["member"]["id"],"kind":"text","body":"Bagunnava?","language_code":"te-IN","reply_to":mid})
    assert r1.status_code==201
    r2=b.post("/p0/messages",headers=bh,data={"recipient_id":sai["member"]["id"],"kind":"voice","language_code":"te-IN","consent_confirmed":"true","reply_to":mid},
              files={"audio":("r.webm",b"reply-audio","audio/webm")})
    assert r2.status_code==201
    hist_a=a.get(f"/p0/conversations/{amma['member']['id']}",headers=ah).json()["messages"]
    hist_b=b.get(f"/p0/conversations/{sai['member']['id']}",headers=bh).json()["messages"]
    assert len(hist_a)==3 and len(hist_b)==3
    assert hist_a[0]["transcript"]=="Hello Amma"

def test_invite_revoke_and_cross_family_denied(clients):
    a,b,out=clients
    f1=a.post("/p0/families",json={"family_name":"F1","name":"A"}).json()
    ah={"Authorization":"Bearer "+f1["token"]}
    inv=a.post("/p0/invitations",json={},headers=ah).json()
    assert a.post(f"/p0/invitations/{inv['invitation_id']}/revoke",headers=ah).status_code==200
    assert b.post("/p0/join",json={"code":inv["code"],"name":"B"}).status_code==410
    f2=out.post("/p0/families",json={"family_name":"F2","name":"Out"}).json()
    # cross-family recipient denied (identical 404)
    r=a.post("/p0/messages",headers=ah,data={"recipient_id":f2["member"]["id"],"kind":"text","body":"hi"})
    assert r.status_code==404
    # no-key live call honest error, original safe
    inv2=a.post("/p0/invitations",json={},headers=ah).json()
    joined=b.post("/p0/join",json={"code":inv2["code"],"name":"B"}).json()
    bh={"Authorization":"Bearer "+joined["token"]}
    sent=a.post("/p0/messages",headers=ah,data={"recipient_id":joined["member"]["id"],"kind":"voice","consent_confirmed":"true"},
                files={"audio":("v.webm",b"x","audio/webm")}).json()
    tr=b.post(f"/p0/messages/{sent['id']}/transcribe",json={},headers=bh)
    assert tr.status_code==503 and tr.json()["live"] is False
