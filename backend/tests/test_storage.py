import os
from app.services import db, storage, p0
def test_sqlite_fallback_and_persistence(tmp_path,monkeypatch):
    monkeypatch.delenv("DATABASE_URL",raising=False)
    monkeypatch.setenv("ANVAYA_DB_PATH",str(tmp_path/"a.db")); monkeypatch.setenv("ANVAYA_MEDIA_DIR",str(tmp_path/"m"))
    assert db.backend_name()=="sqlite" and storage.backend_name()=="local"
    a=p0.create_family("Fam","Sai"); b=p0.create_family("Other","X")
    inv=p0.create_invite(p0.auth(a["token"])); j=p0.join(inv["code"],"Amma")
    m=p0.create_message(p0.auth(a["token"]),j["member"]["id"],"voice",audio=b"hello-audio",mime="audio/webm")
    # restart = fresh connections
    data,mime,row=p0.audio_bytes(p0.auth(j["token"]),m["id"]); assert data==b"hello-audio"
    try:
        p0.audio_bytes(p0.auth(b["token"]),m["id"]); assert False
    except p0.P0Error as e: assert e.status==404
    assert db.status()["database_ok"]
def test_storage_roundtrip_failure(tmp_path,monkeypatch):
    monkeypatch.setenv("ANVAYA_MEDIA_DIR",str(tmp_path)); monkeypatch.delenv("ANVAYA_S3_BUCKET",raising=False)
    storage.put("x.bin",b"123"); assert storage.get("x.bin")==b"123"; storage.delete("x.bin")
    try: storage.get("x.bin"); assert False
    except FileNotFoundError: pass
def test_postgres_translate():
    from app.services.db import _translate
    assert "%s" in _translate("SELECT * FROM t WHERE id=?")
    assert "ON CONFLICT" in _translate("INSERT OR REPLACE INTO memory_shares VALUES(?,?,?,?,NULL)")
