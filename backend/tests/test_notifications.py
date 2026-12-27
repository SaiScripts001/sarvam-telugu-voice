import pytest
from fastapi.testclient import TestClient

@pytest.fixture()
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("ANVAYA_DB_PATH", str(tmp_path / "a.db"))
    monkeypatch.setenv("ANVAYA_MEDIA_DIR", str(tmp_path / "m"))
    monkeypatch.delenv("ANVAYA_VAPID_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("ANVAYA_VAPID_PRIVATE_KEY", raising=False)
    from app.main import app
    a, b = TestClient(app), TestClient(app)
    sai = a.post("/p0/families", json={"family_name": "F", "name": "Sai"}).json()
    ah = {"Authorization": "Bearer " + sai["token"]}
    code = a.post("/p0/invitations", json={}, headers=ah).json()["code"]
    amma = b.post("/p0/join", json={"code": code, "name": "Lakshmi", "relationship": "Mother"}).json()
    bh = {"Authorization": "Bearer " + amma["token"]}
    return a, b, sai, amma, ah, bh

SUB = {"endpoint": "https://push.example.com/sub/1", "keys": {"p256dh": "BPk", "auth": "authsecret"}}

def test_subscription_lifecycle_and_validation(ctx):
    a, b, sai, amma, ah, bh = ctx
    assert a.post("/notifications/subscribe", json=SUB).status_code == 401  # auth required
    assert b.post("/notifications/subscribe", json={"endpoint": "http://x", "keys": {}}, headers=bh).status_code == 422
    r = b.post("/notifications/subscribe", json=SUB, headers=bh).json()
    assert r["subscribed"] and r["push_configured"] is False  # no VAPID keys: honest
    st = b.get("/notifications/status", headers=bh).json()
    assert st["preferences"]["messages"] == 1 and st["preferences"]["show_preview"] == 0
    assert b.post("/notifications/unsubscribe", json={"endpoint": SUB["endpoint"]}, headers=bh).json()["revoked"] == 1
    assert b.post("/notifications/unsubscribe", json={}, headers=bh).json()["revoked"] == 0

def test_message_notifies_recipient_only_private_dedupe_history(ctx):
    a, b, sai, amma, ah, bh = ctx
    secret = "private family secret text"
    a.post("/p0/messages", data={"recipient_id": amma["member"]["id"], "kind": "text", "body": secret}, headers=ah)
    hist = b.get("/notifications/history", headers=bh).json()
    assert hist["unread"] == 1 and len(hist["notifications"]) == 1
    n = hist["notifications"][0]
    assert "Sai" in n["title"] and secret not in n["body"] and secret not in n["title"]  # private by default
    assert a.get("/notifications/history", headers=ah).json()["unread"] == 0  # sender not notified
    # dedupe: same dedupe_key again -> no second notification
    from app.services import notifications, p0
    r = notifications.notify({"id": amma["member"]["id"], "family_id": amma["member"]["family_id"]},
                             "messages", "t", "b", dedupe_key="msg:dup")
    r2 = notifications.notify({"id": amma["member"]["id"], "family_id": amma["member"]["family_id"]},
                              "messages", "t", "b", dedupe_key="msg:dup")
    assert r["created"] and r2 == {"created": False, "reason": "duplicate"}
    # read / read-all, recipient isolation
    assert a.post(f"/notifications/{n['id']}/read", headers=ah).json()["marked_read"] == 0
    assert b.post(f"/notifications/{n['id']}/read", headers=bh).json()["marked_read"] == 1
    assert b.post("/notifications/read-all", headers=bh).json()["marked_read"] == 1
    assert b.get("/notifications/history", headers=bh).json()["unread"] == 0


def test_preferences_off_and_preview_optin(ctx):
    a, b, sai, amma, ah, bh = ctx
    b.put("/notifications/preferences", json={"messages": False}, headers=bh)
    a.post("/p0/messages", data={"recipient_id": amma["member"]["id"], "kind": "text", "body": "hi"}, headers=ah)
    assert b.get("/notifications/history", headers=bh).json()["unread"] == 0  # preference respected
    b.put("/notifications/preferences", json={"messages": True, "show_preview": True}, headers=bh)
    a.post("/p0/messages", data={"recipient_id": amma["member"]["id"], "kind": "text", "body": "visible preview"}, headers=ah)
    hist = b.get("/notifications/history", headers=bh).json()
    assert hist["notifications"][0]["body"] == "visible preview"  # only after explicit opt-in

def test_push_delivery_and_dead_subscription(ctx, monkeypatch):
    a, b, sai, amma, ah, bh = ctx
    monkeypatch.setenv("ANVAYA_VAPID_PUBLIC_KEY", "pub")
    monkeypatch.setenv("ANVAYA_VAPID_PRIVATE_KEY", "priv")
    b.post("/notifications/subscribe", json=SUB, headers=bh)
    calls = []
    import pywebpush
    monkeypatch.setattr(pywebpush, "webpush", lambda **kw: calls.append(kw))
    a.post("/p0/messages", data={"recipient_id": amma["member"]["id"], "kind": "text", "body": "hello"}, headers=ah)
    assert len(calls) == 1 and "hello" not in calls[0]["data"]  # pushed, content private
    assert b.get("/notifications/history", headers=bh).json()["notifications"][0]["delivery_status"] == "pushed"
    # dead subscription (410) -> revoked, failure recorded, messaging still works
    class Resp: status_code = 410
    def gone(**kw): raise pywebpush.WebPushException("gone", response=Resp())
    monkeypatch.setattr(pywebpush, "webpush", gone)
    r = a.post("/p0/messages", data={"recipient_id": amma["member"]["id"], "kind": "text", "body": "again"}, headers=ah)
    assert r.status_code in (200, 201)
    from app.services import p0
    c = p0.connect()
    assert c.execute("SELECT COUNT(*) n FROM push_subscriptions WHERE revoked_at IS NOT NULL").fetchone()["n"] == 1

def test_frontend_wiring():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[2] / "frontend" / "index.html").read_text()
    sw = (Path(__file__).resolve().parents[2] / "frontend" / "sw.js").read_text()
    assert "NOTIFICATIONS:JS" in html and "requestPermission" in html and "/notifications/subscribe" in html
    assert "addEventListener(\"push\"" in sw and "showNotification" in sw
