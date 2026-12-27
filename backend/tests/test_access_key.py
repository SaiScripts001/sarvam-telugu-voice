"""Session-only API-key access tests. Everything Sarvam is mocked —
no real key, no network, no .env. Live validation can only be proven
with a real key on Sai's laptop."""

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import access, sarvam
from app.services.sarvam import (
    SarvamLanguageUnsupported,
    SarvamNotConfigured,
    categorize_sarvam_error,
)

client = TestClient(main.app)
KEY_A = "sk-fake-session-key-aaaa1111"
KEY_B = "sk-fake-session-key-bbbb2222"
ENV_KEY = "sk-fake-server-key-cccc3333"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (
        "SARVAM_API_KEY", "ANVAYA_FREE_PREVIEW_LIMIT",
        "ANVAYA_ACCESS_SESSION_TTL_SECONDS", "ANVAYA_DEV_TESTING",
        "ANVAYA_RATE_LIMIT_PER_MINUTE", "ANVAYA_DAILY_SARVAM_LIMIT",
    ):
        monkeypatch.delenv(name, raising=False)


def mock_validate_ok(monkeypatch, seen=None):
    def validate(api_key):
        if seen is not None:
            seen.append(api_key)
        return {"translated_text": "హలో", "model": "mayura:v1"}

    monkeypatch.setattr(main, "validate_api_key", validate)


def connect(monkeypatch, key=KEY_A):
    mock_validate_ok(monkeypatch)
    r = client.post("/access/key", json={"api_key": key})
    assert r.status_code == 200, r.text
    return r


def auth(session_id):
    return {access.SESSION_HEADER: session_id}


class FakeApiError(Exception):
    def __init__(self, status_code):
        super().__init__(f"upstream {status_code}")
        self.status_code = status_code


# --- connect: success ----------------------------------------------------


def test_connect_success_masked_session_and_features(monkeypatch):
    seen = []
    mock_validate_ok(monkeypatch, seen)
    r = client.post("/access/key", json={"api_key": KEY_A})
    assert r.status_code == 200
    body = r.json()
    assert seen == [KEY_A]  # validated with that key only
    assert body["connected"] is True
    assert body["provider"] == "Sarvam AI"
    assert body["mode"] == "developer"
    assert body["source"] == "session"
    assert body["masked_identifier"] == "••••1111"
    assert body["connected_at"]
    assert body["session_id"]
    assert body["expires_in_seconds"] == 7200
    assert KEY_A not in r.text
    features = body["features"]
    assert set(features) == {
        "companion", "saaras", "mayura", "bulbul",
        "vision", "dictate", "voice_agents", "own_voice",
    }
    # Validation proved Mayura; the rest are honestly not tested yet.
    assert features["mayura"]["status"] == "working"
    assert features["mayura"]["model"] == "mayura:v1"
    assert features["mayura"]["last_checked_at"]
    for fid in ("companion", "saaras", "bulbul"):
        assert features[fid]["status"] == "not_tested"
        assert features[fid]["implemented"] is True
    for fid in ("vision", "dictate", "own_voice"):
        assert features[fid]["status"] == "not_tested"
        assert features[fid]["implemented"] is True
    assert features["voice_agents"]["status"] == "upcoming"
    assert features["voice_agents"]["implemented"] is False


def test_status_free_preview_without_key():
    body = client.get("/access/status").json()
    assert body["mode"] == "free_preview"
    assert body["connected"] is False
    assert body["provider"] == "Sarvam AI"
    assert body["masked_identifier"] is None
    assert body["connected_at"] is None
    assert body["free_preview"] == {"limit": 20, "used": 0, "remaining": 20}
    assert body["features"]["companion"]["status"] == "preview"
    assert body["features"]["vision"]["status"] == "preview"
    assert body["features"]["voice_agents"]["status"] == "upcoming"


def test_status_with_session_masked_only_no_key_anywhere(monkeypatch):
    session_id = connect(monkeypatch).json()["session_id"]
    r = client.get("/access/status", headers=auth(session_id))
    body = r.json()
    assert body["mode"] == "developer"
    assert body["connected"] is True
    assert body["masked_identifier"] == "••••1111"
    assert KEY_A not in r.text
    # An unknown session id falls back to Free Preview, no leak.
    body = client.get("/access/status", headers=auth("not-a-session")).json()
    assert body["mode"] == "free_preview"
    assert body["connected"] is False


# --- connect: failures -----------------------------------------------------


@pytest.mark.parametrize("exc,category,status", [
    (FakeApiError(401), "invalid_key", 401),
    (FakeApiError(403), "invalid_key", 401),
    (FakeApiError(429), "quota", 429),
    (FakeApiError(402), "quota", 429),
    (ConnectionError("dns failed"), "connection", 502),
    (TimeoutError("slow"), "connection", 502),
    (FakeApiError(503), "service_unavailable", 503),
    (FakeApiError(500), "service_unavailable", 503),
    (ValueError("bad json"), "service_unavailable", 503),
])
def test_connect_failure_categories_clean_and_no_session(
        monkeypatch, exc, category, status):
    def validate(api_key):
        raise exc

    monkeypatch.setattr(main, "validate_api_key", validate)
    r = client.post("/access/key", json={"api_key": KEY_A})
    assert r.status_code == status
    body = r.json()
    assert body["error"]
    assert body["category"] == category
    assert body["demo_fallback"] is True
    assert body["message"]
    assert body["connected"] is False
    assert body["mode"] == "free_preview"
    assert KEY_A not in r.text
    # Nothing was stored.
    assert access._sessions == {}
    assert client.get("/access/status").json()["mode"] == "free_preview"


@pytest.mark.parametrize("payload", [
    {}, {"api_key": ""}, {"api_key": "short"}, {"api_key": 12345},
    {"api_key": "has spaces inside it"}, {"other": KEY_A},
])
def test_connect_malformed_body_never_echoes_key(monkeypatch, payload):
    called = []
    monkeypatch.setattr(main, "validate_api_key",
                        lambda k: called.append(k))
    r = client.post("/access/key", json=payload)
    assert r.status_code == 401
    assert r.json()["category"] == "invalid_key"
    assert r.json()["demo_fallback"] is True
    assert KEY_A not in r.text
    assert called == []  # obviously-invalid input never reaches Sarvam


def test_connect_non_json_body_is_clean(monkeypatch):
    mock_validate_ok(monkeypatch)
    r = client.post("/access/key", content=b"not json",
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 401
    assert r.json()["category"] == "invalid_key"


# --- session isolation, env fallback, removal, expiry ----------------------


def _capture_translate(monkeypatch, seen):
    def translate(text, source, target, api_key=None):
        seen.append(api_key)
        if api_key is None:
            raise SarvamNotConfigured("no key")
        return {"translated_text": "ok", "model": "mayura:v1",
                "source": source, "target": target}

    monkeypatch.setattr(main, "translate_with_mayura", translate)


def test_two_sessions_use_their_own_keys(monkeypatch):
    sid_a = connect(monkeypatch, KEY_A).json()["session_id"]
    sid_b = connect(monkeypatch, KEY_B).json()["session_id"]
    assert sid_a != sid_b
    seen = []
    _capture_translate(monkeypatch, seen)
    payload = {"text": "hello", "target": "te-IN"}
    r = client.post("/translate", json=payload, headers=auth(sid_a))
    assert r.status_code == 200 and r.json()["mode"] == "developer"
    assert KEY_A not in r.text
    r = client.post("/translate", json=payload, headers=auth(sid_b))
    assert r.status_code == 200
    assert seen == [KEY_A, KEY_B]
    # Masked identifiers stay per-session.
    a = client.get("/access/status", headers=auth(sid_a)).json()
    b = client.get("/access/status", headers=auth(sid_b)).json()
    assert a["masked_identifier"] == "••••1111"
    assert b["masked_identifier"] == "••••2222"


def test_env_server_key_fallback_and_session_wins(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", ENV_KEY)
    seen = []
    _capture_translate(monkeypatch, seen)
    payload = {"text": "hello", "target": "te-IN"}
    r = client.post("/translate", json=payload)
    assert r.status_code == 200
    assert seen == [ENV_KEY]
    body = client.get("/access/status").json()
    assert body["mode"] == "developer"
    assert body["source"] == "server"
    assert body["masked_identifier"] is None  # server key never masked out
    assert ENV_KEY not in str(body)
    # A connected session key takes priority over the server key.
    sid = connect(monkeypatch, KEY_A).json()["session_id"]
    client.post("/translate", json=payload, headers=auth(sid))
    assert seen[-1] == KEY_A


def test_removal_stops_live_and_returns_free_preview(monkeypatch):
    sid = connect(monkeypatch).json()["session_id"]
    seen = []
    _capture_translate(monkeypatch, seen)
    payload = {"text": "hello", "target": "te-IN"}
    assert client.post("/translate", json=payload,
                       headers=auth(sid)).status_code == 200

    r = client.delete("/access/key", headers=auth(sid))
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "free_preview"
    assert body["connected"] is False
    assert body["masked_identifier"] is None
    assert KEY_A not in r.text
    assert access._sessions == {}

    # The same session id no longer unlocks live calls.
    r = client.post("/translate", json=payload, headers=auth(sid))
    assert r.status_code == 503
    assert r.json()["demo_fallback"] is True
    assert r.json()["mode"] == "free_preview"
    assert "free_remaining" in r.json()
    assert seen[-1] is None
    # Deleting again is a clean no-op.
    assert client.delete("/access/key", headers=auth(sid)).json()["mode"] \
        == "free_preview"


def test_expired_session_falls_back_to_free_preview(monkeypatch):
    sid = connect(monkeypatch).json()["session_id"]
    access._sessions[sid].expires_at = time.time() - 1
    body = client.get("/access/status", headers=auth(sid)).json()
    assert body["mode"] == "free_preview"
    assert access._sessions == {}  # dropped, not revived


def test_reconnect_rotates_old_session(monkeypatch):
    sid_old = connect(monkeypatch, KEY_A).json()["session_id"]
    mock_validate_ok(monkeypatch)
    r = client.post("/access/key", json={"api_key": KEY_B},
                    headers=auth(sid_old))
    sid_new = r.json()["session_id"]
    assert sid_new != sid_old
    assert client.get("/access/status",
                      headers=auth(sid_old)).json()["mode"] == "free_preview"
    assert client.get("/access/status",
                      headers=auth(sid_new)).json()["masked_identifier"] \
        == "••••2222"


# --- Free Preview allowance -------------------------------------------------


def test_free_preview_counts_attempts_and_reports_remaining(monkeypatch):
    monkeypatch.setenv("ANVAYA_FREE_PREVIEW_LIMIT", "3")
    seen = []
    _capture_translate(monkeypatch, seen)  # raises NotConfigured: no key
    payload = {"text": "hello", "target": "te-IN"}
    r = client.post("/translate", json=payload)
    assert r.status_code == 503
    body = r.json()
    assert body["demo_fallback"] is True
    assert body["mode"] == "free_preview"
    assert body["free_remaining"] == 2
    assert body["free_preview"] == {"limit": 3, "used": 1, "remaining": 2}
    assert body["unlock"] is False
    status = client.get("/access/status").json()
    assert status["free_preview"] == {"limit": 3, "used": 1, "remaining": 2}


def test_free_preview_exhausted_429_unlock_and_no_call(monkeypatch):
    monkeypatch.setenv("ANVAYA_FREE_PREVIEW_LIMIT", "2")
    seen = []
    _capture_translate(monkeypatch, seen)
    payload = {"text": "hello", "target": "te-IN"}
    assert client.post("/translate", json=payload).status_code == 503
    r = client.post("/translate", json=payload)
    assert r.json()["free_remaining"] == 0
    assert r.json()["unlock"] is True
    calls = len(seen)
    r = client.post("/translate", json=payload)
    assert r.status_code == 429
    body = r.json()
    assert body["category"] == "quota"
    assert body["unlock"] is True
    assert body["demo_fallback"] is True
    assert body["free_remaining"] == 0
    assert len(seen) == calls  # Sarvam never called once exhausted
    # Connecting a key unlocks live use again.
    sid = connect(monkeypatch).json()["session_id"]
    r = client.post("/translate", json=payload, headers=auth(sid))
    assert r.status_code == 200


def test_free_preview_rotating_session_ids_do_not_reset(monkeypatch):
    monkeypatch.setenv("ANVAYA_FREE_PREVIEW_LIMIT", "1")
    seen = []
    _capture_translate(monkeypatch, seen)
    payload = {"text": "hello", "target": "te-IN"}
    client.post("/translate", json=payload, headers=auth("fake-one"))
    r = client.post("/translate", json=payload, headers=auth("fake-two"))
    assert r.status_code == 429
    assert r.json()["unlock"] is True


def test_session_calls_do_not_consume_free_preview(monkeypatch):
    monkeypatch.setenv("ANVAYA_FREE_PREVIEW_LIMIT", "1")
    sid = connect(monkeypatch).json()["session_id"]
    seen = []
    _capture_translate(monkeypatch, seen)
    payload = {"text": "hello", "target": "te-IN"}
    for _ in range(3):
        assert client.post("/translate", json=payload,
                           headers=auth(sid)).status_code == 200
    body = client.get("/access/status").json()
    assert body["free_preview"]["used"] == 0


# --- feature-level isolation --------------------------------------------------


def test_feature_failure_does_not_lock_others(monkeypatch):
    sid = connect(monkeypatch).json()["session_id"]

    def companion(messages, language_code, context, api_key=None, **kwargs):
        raise FakeApiError(429)

    monkeypatch.setattr(main, "companion_chat", companion)
    seen = []
    _capture_translate(monkeypatch, seen)
    r = client.post("/companion/chat",
                    json={"messages": [{"role": "user", "content": "hi"}]},
                    headers=auth(sid))
    assert r.status_code == 429
    assert r.json()["category"] == "quota"
    assert r.json()["demo_fallback"] is True
    # Mayura still works on the same session.
    r = client.post("/translate", json={"text": "hello", "target": "te-IN"},
                    headers=auth(sid))
    assert r.status_code == 200
    features = client.get("/access/status", headers=auth(sid)).json()["features"]
    assert features["companion"]["status"] == "failed"
    assert features["companion"]["last_error_category"] == "quota"
    assert features["companion"]["last_checked_at"]
    assert features["mayura"]["status"] == "working"
    assert features["bulbul"]["status"] == "not_tested"
    assert features["vision"]["status"] == "not_tested"


def test_live_invalid_key_category_and_feature_failed(monkeypatch):
    sid = connect(monkeypatch).json()["session_id"]

    def translate(text, source, target, api_key=None):
        raise FakeApiError(401)

    monkeypatch.setattr(main, "translate_with_mayura", translate)
    r = client.post("/translate", json={"text": "hello", "target": "te-IN"},
                    headers=auth(sid))
    assert r.status_code == 401
    assert r.json()["category"] == "invalid_key"
    assert KEY_A not in r.text
    features = client.get("/access/status", headers=auth(sid)).json()["features"]
    assert features["mayura"]["status"] == "failed"
    assert features["mayura"]["last_error_category"] == "invalid_key"


def test_bulbul_urdu_unavailable_not_failed(monkeypatch):
    sid = connect(monkeypatch).json()["session_id"]
    r = client.post("/speak", json={"text": "سلام", "language_code": "ur-IN"},
                    headers=auth(sid))
    assert r.status_code == 503
    assert r.json()["category"] == "unsupported"
    features = client.get("/access/status", headers=auth(sid)).json()["features"]
    assert features["bulbul"]["status"] == "unavailable"
    assert features["bulbul"]["last_error_category"] == "unsupported"
    assert features["mayura"]["status"] == "working"


# --- developer feature tests ---------------------------------------------------


def test_dev_test_hidden_without_flag(monkeypatch):
    r = client.post("/access/test", json={"feature": "mayura"})
    assert r.status_code == 404
    monkeypatch.setenv("ANVAYA_DEV_TESTING", "0")
    assert client.post("/access/test",
                       json={"feature": "mayura"}).status_code == 404


def test_dev_test_shown_with_flag(monkeypatch):
    monkeypatch.setenv("ANVAYA_DEV_TESTING", "1")
    sid = connect(monkeypatch).json()["session_id"]
    seen = []
    _capture_translate(monkeypatch, seen)
    monkeypatch.setattr(
        main, "companion_chat",
        lambda messages, lang, context, api_key=None:
            {"reply": "Hello?", "model": "sarvam-105b-conversations"})
    monkeypatch.setattr(
        main, "read_aloud_with_bulbul",
        lambda text, lang, api_key=None: b"RIFF-wav")

    for feature, model in [
        ("mayura", "mayura:v1"),
        ("companion", "sarvam-105b-conversations"),
        ("bulbul", "bulbul:v4-flash"),
    ]:
        r = client.post("/access/test", json={"feature": feature},
                        headers=auth(sid))
        assert r.status_code == 200, feature
        body = r.json()
        assert body["feature"] == feature
        assert body["model"] == model
        assert body["status"] == "working"
        assert body["implemented"] is True
        assert isinstance(body["time_ms"], int)
        assert body["error"] is None
        assert KEY_A not in r.text
    assert seen == [KEY_A]  # dev test used the session key

    # Saaras honestly needs a sample; upcoming features never fake it.
    body = client.post("/access/test", json={"feature": "saaras"},
                       headers=auth(sid)).json()
    assert body["status"] == "not_tested"
    assert "sample" in body["note"]
    for feature, status, implemented in [
            ("vision", "not_tested", True), ("dictate", "not_tested", True),
            ("voice_agents", "upcoming", False),
            ("own_voice", "not_tested", True)]:
        body = client.post("/access/test", json={"feature": feature},
                           headers=auth(sid)).json()
        assert body["status"] == status
        assert body["implemented"] is implemented

    features = client.get("/access/status", headers=auth(sid)).json()["features"]
    assert features["companion"]["status"] == "working"
    assert features["bulbul"]["status"] == "working"
    assert features["saaras"]["status"] == "not_tested"

    r = client.post("/access/test", json={"feature": "nope"},
                    headers=auth(sid))
    assert r.status_code == 422


def test_dev_test_failure_and_no_key(monkeypatch):
    monkeypatch.setenv("ANVAYA_DEV_TESTING", "1")
    # No key connected: honest unavailable, no call attempted.
    called = []
    monkeypatch.setattr(main, "translate_with_mayura",
                        lambda *a, **k: called.append(a))
    body = client.post("/access/test", json={"feature": "mayura"}).json()
    assert body["status"] == "unavailable"
    assert body["category"] == "not_configured"
    assert called == []

    sid = connect(monkeypatch).json()["session_id"]

    def translate(text, source, target, api_key=None):
        raise FakeApiError(503)

    monkeypatch.setattr(main, "translate_with_mayura", translate)
    body = client.post("/access/test", json={"feature": "mayura"},
                       headers=auth(sid)).json()
    assert body["status"] == "failed"
    assert body["category"] == "service_unavailable"
    assert KEY_A not in str(body)
    features = client.get("/access/status", headers=auth(sid)).json()["features"]
    assert features["mayura"]["status"] == "failed"


# --- CORS + error mapping + service override ------------------------------------


def test_cors_allows_session_header_and_delete():
    r = client.options("/access/key", headers={
        "Origin": "http://127.0.0.1:8080",
        "Access-Control-Request-Method": "DELETE",
        "Access-Control-Request-Headers": "x-anvaya-session,content-type",
    })
    assert r.status_code == 200
    assert "x-anvaya-session" in r.headers["access-control-allow-headers"].lower()
    assert "DELETE" in r.headers["access-control-allow-methods"]


@pytest.mark.parametrize("exc,category", [
    (SarvamNotConfigured("x"), "not_configured"),
    (SarvamLanguageUnsupported("x"), "unsupported"),
    (FakeApiError(401), "invalid_key"),
    (FakeApiError(403), "invalid_key"),
    (FakeApiError(402), "quota"),
    (FakeApiError(429), "quota"),
    (FakeApiError(408), "connection"),
    (FakeApiError(504), "connection"),
    (FakeApiError(500), "service_unavailable"),
    (FakeApiError(422), "unsupported"),
    (ConnectionError("x"), "connection"),
    (TimeoutError("x"), "connection"),
    (ValueError("bad json"), "malformed"),
    (KeyError("choices"), "malformed"),
    (IndexError("audios"), "malformed"),
    (RuntimeError("something odd"), "service_unavailable"),
])
def test_categorize_sarvam_error(exc, category):
    assert categorize_sarvam_error(exc) == category


def test_service_functions_pass_api_key_override(monkeypatch):
    captured = {}

    def fake_client(api_key=None):
        captured["api_key"] = api_key
        return SimpleNamespace(text=SimpleNamespace(
            translate=lambda **kw: SimpleNamespace(translated_text="ok")))

    monkeypatch.setattr(sarvam, "_client", fake_client)
    sarvam.translate_with_mayura("hello", "en-IN", "te-IN", api_key=KEY_A)
    assert captured["api_key"] == KEY_A
    sarvam.validate_api_key(KEY_B)
    assert captured["api_key"] == KEY_B


def test_client_prefers_explicit_key_then_env(monkeypatch):
    import sarvamai

    made = []
    monkeypatch.setattr(
        sarvamai, "SarvamAI",
        lambda api_subscription_key: made.append(api_subscription_key))
    monkeypatch.setenv("SARVAM_API_KEY", ENV_KEY)
    sarvam._client(KEY_A)
    sarvam._client()
    assert made == [KEY_A, ENV_KEY]
    monkeypatch.delenv("SARVAM_API_KEY")
    with pytest.raises(SarvamNotConfigured):
        sarvam._client()


def test_env_scope_feature_status_tracked_separately(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", ENV_KEY)

    def companion(messages, language_code, context, api_key=None, **kwargs):
        raise FakeApiError(503)

    monkeypatch.setattr(main, "companion_chat", companion)
    r = client.post("/companion/chat",
                    json={"messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 503
    assert r.json()["category"] == "service_unavailable"
    features = client.get("/access/status").json()["features"]
    assert features["companion"]["status"] == "failed"
    assert features["mayura"]["status"] == "not_tested"
    # A fresh session scope is unaffected by the server key's failure.
    sid = connect(monkeypatch).json()["session_id"]
    features = client.get("/access/status", headers=auth(sid)).json()["features"]
    assert features["companion"]["status"] == "not_tested"
