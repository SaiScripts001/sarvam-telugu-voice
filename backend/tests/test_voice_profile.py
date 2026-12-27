import pytest
from fastapi.testclient import TestClient
@pytest.fixture()
def ctx(tmp_path,monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH",str(tmp_path/"a.db")); monkeypatch.setenv("ANVAYA_MEDIA_DIR",str(tmp_path/"m"))
    monkeypatch.delenv("SARVAM_API_KEY",raising=False)
    from app.main import app; a,b=TestClient(app),TestClient(app)
    sai=a.post("/p0/families",json={"family_name":"F","name":"Sai"}).json(); ah={"Authorization":"Bearer "+sai["token"]}
    code=a.post("/p0/invitations",json={},headers=ah).json()["code"]
    amma=b.post("/p0/join",json={"code":code,"name":"Lakshmi","relationship":"Mother"}).json(); bh={"Authorization":"Bearer "+amma["token"]}
    return a,b,sai,amma,ah,bh
def test_voice_profile_consent_owner_preview_revoke_delete(ctx,monkeypatch):
    from app.services import sarvam
    monkeypatch.setattr(sarvam,"create_own_voice",lambda *a,**k:{"voice_id":"svc-1","reference_text":"hi"})
    monkeypatch.setattr(sarvam,"speak_own_voice",lambda *a,**k:b"RIFFown")
    monkeypatch.setattr(sarvam,"read_aloud_with_bulbul",lambda *a,**k:b"RIFFbulbul")
    monkeypatch.setattr(sarvam,"delete_own_voice",lambda *a,**k:{"deleted":True})
    a,b,sai,amma,ah,bh=ctx
    from app.services import voice_profile
    # no consent / impersonation / no key
    with pytest.raises(Exception): voice_profile.enroll(sai["member"],b"x","v.wav","Sai","en-IN",False,"k")
    with pytest.raises(Exception): voice_profile.enroll(sai["member"],b"x","v.wav","Amma","en-IN",True,"k",amma["member"]["id"])
    r=a.post("/anvi/voice-profile/enroll",headers=ah,files={"file":("v.wav",b"x","audio/wav")},data={"consent_confirmed":"true"})
    assert r.status_code==503  # no key, nothing faked
    prof=voice_profile.enroll(sai["member"],b"x","v.wav","Sai","en-IN",True,"test-key")["profile"]
    assert voice_profile.preview(sai["member"],prof["id"],"Hello","en-IN","k")["audio_base64"]
    with pytest.raises(Exception): voice_profile.preview(amma["member"],prof["id"],"Hello","en-IN","k")
    # draft preview -> unapproved no send -> approved sends voice
    d=voice_profile.draft_voice(sai["member"],"amma","Love you","en-IN","own",prof["id"],"k")["draft"]
    assert d["recipient"]["name"]=="Lakshmi" and d["audio_base64"] and d["sent"] is False
    assert voice_profile.confirm_voice(sai["member"],d["id"],False)["sent"] is False
    assert voice_profile.confirm_voice(sai["member"],d["id"],True)["sent"] is True
    inbox=b.get("/p0/inbox",headers=bh).json()["messages"]; assert any(m["kind"]=="voice" for m in inbox)
    # bulbul fallback draft
    d2=voice_profile.draft_voice(sai["member"],"amma","Hi","en-IN","bulbul","","k")["draft"]; assert d2["mode"]=="bulbul"
    # disable/revoke blocks, delete owner only
    voice_profile.set_status(sai["member"],prof["id"],"disabled")
    with pytest.raises(Exception): voice_profile.preview(sai["member"],prof["id"],"Hi","en-IN","k")
    voice_profile.set_status(sai["member"],prof["id"],"revoked")
    with pytest.raises(Exception): voice_profile.set_status(sai["member"],prof["id"],"active")
    with pytest.raises(Exception): voice_profile.delete(amma["member"],prof["id"],"k")
    assert voice_profile.delete(sai["member"],prof["id"],"k")["deleted"] is True
    assert voice_profile.list_mine(sai["member"])["profiles"]==[]
def test_digest_schedule_preview_only(ctx):
    a,b,sai,amma,ah,bh=ctx
    r=a.post("/anvi/digest/schedule",headers=ah,json={"weekday":6,"time_local":"09:00","enabled":True}).json()
    assert r["auto_send"] is False
    out=a.post("/anvi/digest/run-due",headers=ah,json={}).json()
    assert out["sent"] is False and out["preview"]["digest"]
