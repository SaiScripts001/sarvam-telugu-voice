"""Main-build products: Vision letter reading, Dictate/Batch long
story, Own Voice consent/preview/delete, companion purposes.
Everything Sarvam is mocked — no real key, no network."""

import base64
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import sarvam

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)


def connect(monkeypatch):
    monkeypatch.setattr(
        main, "validate_api_key", lambda key: {"translated_text": "x"})
    r = client.post("/access/key", json={"api_key": "test-key-1234"})
    assert r.status_code == 200, r.text
    return {"X-Anvaya-Session": r.json()["session_id"]}


# --- adapter units (raw HTTP mocked) -----------------------------------

def test_vision_adapter_job_flow(monkeypatch):
    calls = []

    def fake_http(method, path, api_key, **kwargs):
        calls.append((method, path, kwargs))
        if path == "/doc-ai/v1/job/parse":
            assert kwargs["form_fields"]["model"] == "sarvam-vision-v1"
            assert kwargs["form_fields"]["language"] == "te-IN"
            return {"job_id": "job-1", "status": "pending"}
        if path.endswith("/status"):
            return {"status": "completed"}
        return {"blocks": [{"text": "Dear Sai,"},
                            {"text": "Amma is well."}]}

    monkeypatch.setattr(sarvam, "_http_json", fake_http)
    result = sarvam.read_letter_with_vision(b"img", "letter.jpg", "te-IN",
                                            api_key="k")
    assert result["text"] == "Dear Sai,\nAmma is well."
    assert [c[1] for c in calls] == [
        "/doc-ai/v1/job/parse", "/doc-ai/v1/job/job-1/status",
        "/doc-ai/v1/job/job-1/results"]


def test_dictate_odia_stays_or_in_and_long_job(monkeypatch):
    seen = {}

    def fake_http(method, path, api_key, **kwargs):
        seen[path] = kwargs
        if path == "/v2/dictate":
            return {"text": "Finished story.", "transcript": "raw"}
        if path == "/v2/dictate/jobs":
            return {"job_id": "d1"}
        return {"status": "Completed", "text": "Long finished story."}

    monkeypatch.setattr(sarvam, "_http_json", fake_http)
    out = sarvam.dictate_audio(b"a", "s.webm", "or-IN", api_key="k")
    assert out["text"] == "Finished story."
    assert seen["/v2/dictate"]["form_fields"]["language_code"] == "or-IN"
    assert seen["/v2/dictate"]["form_fields"]["model"] == "dictate-v1"
    out = sarvam.dictate_audio(b"a", "s.webm", "te-IN", api_key="k",
                               long_form=True)
    assert out["text"] == "Long finished story."


def test_own_voice_adapters_and_urdu_rejected(monkeypatch):
    def fake_http(method, path, api_key, **kwargs):
        if path == "/voices/create":
            assert kwargs["form_fields"]["language"] == "te-IN"
            return {"data": {"voice_id": "svc-1",
                             "reference_text": "Namaskaram"}}
        if path == "/voices/clone":
            return {"audio_b64": base64.b64encode(b"wav").decode()}
        if method == "DELETE":
            return {}
        raise AssertionError(path)

    monkeypatch.setattr(sarvam, "_http_json", fake_http)
    created = sarvam.create_own_voice(b"a", "v.wav", "Sai", "te-IN",
                                      api_key="k")
    assert created["voice_id"] == "svc-1"
    assert sarvam.speak_own_voice("svc-1", "Hello", "te-IN",
                                  api_key="k") == b"wav"
    assert sarvam.delete_own_voice("svc-1", api_key="k")["deleted"]
    with pytest.raises(sarvam.SarvamLanguageUnsupported):
        sarvam.create_own_voice(b"a", "v.wav", "Sai", "ur-IN", api_key="k")
    with pytest.raises(sarvam.SarvamLanguageUnsupported):
        sarvam.speak_own_voice("svc-1", "Hello", "ur-IN", api_key="k")


def test_batch_adapter_sdk_job(monkeypatch, tmp_path):
    import json as _json

    class FakeJob:
        def upload_files(self, file_paths):
            assert file_paths

        def start(self):
            pass

        def wait_until_complete(self, timeout):
            assert timeout

        def download_outputs(self, output_dir):
            from pathlib import Path
            Path(output_dir, "0.json").write_text(
                _json.dumps({"transcript": "Long family story."}))

    fake = SimpleNamespace(speech_to_text_job=SimpleNamespace(
        create_job=lambda **kw: FakeJob()))
    monkeypatch.setattr(sarvam, "_client", lambda api_key=None: fake)
    out = sarvam.batch_transcribe(b"audio", "story.mp3", "te-IN",
                                  api_key="k")
    assert out["transcript"] == "Long family story."


# --- endpoints: consent, session key, free preview, invalid key -------

def test_vision_endpoint_consent_and_session(monkeypatch):
    headers = connect(monkeypatch)
    r = client.post("/vision/read", headers=headers,
                    files={"file": ("l.jpg", b"img", "image/jpeg")},
                    data={"language_code": "te-IN",
                          "consent_confirmed": "false"})
    assert r.status_code == 403
    monkeypatch.setattr(
        main, "read_letter_with_vision",
        lambda data, name, lang, api_key=None: {
            "text": "Dear Sai", "language_code": lang})
    r = client.post("/vision/read", headers=headers,
                    files={"file": ("l.jpg", b"img", "image/jpeg")},
                    data={"language_code": "te-IN",
                          "consent_confirmed": "true"})
    assert r.status_code == 200
    assert r.json()["text"] == "Dear Sai" and r.json()["live"] is True


def test_dictate_and_batch_endpoints(monkeypatch):
    headers = connect(monkeypatch)
    monkeypatch.setattr(
        main, "dictate_audio",
        lambda data, name, lang, api_key=None, long_form=False: {
            "text": "Finished.", "transcript": "raw",
            "language_code": lang})
    r = client.post("/dictate", headers=headers,
                    files={"file": ("s.webm", b"a", "audio/webm")},
                    data={"language_code": "or-IN",
                          "consent_confirmed": "true"})
    assert r.status_code == 200 and r.json()["text"] == "Finished."
    monkeypatch.setattr(
        main, "batch_transcribe",
        lambda data, name, lang, api_key=None: {
            "transcript": "Long story.", "language_code": lang})
    r = client.post("/batch/transcribe", headers=headers,
                    files={"file": ("s.mp3", b"a", "audio/mpeg")},
                    data={"language_code": "te-IN",
                          "consent_confirmed": "true"})
    assert r.status_code == 200
    assert r.json()["transcript"] == "Long story."


def test_own_voice_endpoints_consent_preview_delete(monkeypatch):
    headers = connect(monkeypatch)
    r = client.post("/voices/create", headers=headers,
                    files={"file": ("v.wav", b"a", "audio/wav")},
                    data={"name": "Sai", "language_code": "te-IN",
                          "consent_confirmed": "false"})
    assert r.status_code == 403
    monkeypatch.setattr(
        main, "create_own_voice",
        lambda data, name, who, lang, api_key=None: {
            "voice_id": "svc-9", "reference_text": "hi"})
    r = client.post("/voices/create", headers=headers,
                    files={"file": ("v.wav", b"a", "audio/wav")},
                    data={"name": "Sai", "language_code": "te-IN",
                          "consent_confirmed": "true"})
    assert r.status_code == 200 and r.json()["voice_id"] == "svc-9"
    monkeypatch.setattr(main, "speak_own_voice",
                        lambda vid, text, lang, api_key=None: b"RIFF")
    r = client.post("/voices/clone", headers=headers, json={
        "voice_id": "svc-9", "text": "Namaskaram",
        "language_code": "te-IN"})
    assert r.status_code == 200 and r.content == b"RIFF"
    monkeypatch.setattr(main, "delete_own_voice",
                        lambda vid, api_key=None: {
                            "deleted": True, "voice_id": vid})
    r = client.delete("/voices/svc-9", headers=headers)
    assert r.status_code == 200 and r.json()["deleted"] is True


def test_free_preview_and_invalid_key_polished(monkeypatch):
    # No key: labelled demo fallback, never a faked live result.
    r = client.post("/vision/read",
                    files={"file": ("l.jpg", b"img", "image/jpeg")},
                    data={"language_code": "en-IN",
                          "consent_confirmed": "true"})
    assert r.status_code in (429, 503)
    assert r.json()["demo_fallback"] is True
    assert "key" not in r.text.lower().split("api key")[0][-20:]
    # Invalid session key upstream: clean category, no raw error.
    headers = connect(monkeypatch)

    class FakeApiError(Exception):
        status_code = 401

    def boom(*args, **kwargs):
        raise FakeApiError()

    monkeypatch.setattr(main, "dictate_audio", boom)
    r = client.post("/dictate", headers=headers,
                    files={"file": ("s.webm", b"a", "audio/webm")},
                    data={"language_code": "en-IN",
                          "consent_confirmed": "true"})
    assert r.status_code == 401
    assert r.json()["category"] == "invalid_key"
    assert r.json()["demo_fallback"] is True


def test_companion_purposes(monkeypatch):
    headers = connect(monkeypatch)
    seen = {}

    def fake_chat(messages, language_code, context, api_key=None,
                  purpose="companion"):
        seen["purpose"] = purpose
        return {"reply": "gentle words", "model": "m",
                "language_code": language_code}

    monkeypatch.setattr(main, "companion_chat", fake_chat)
    r = client.post("/companion/chat", headers=headers, json={
        "messages": [{"role": "user", "content": "hi"}],
        "purpose": "gentle"})
    assert r.status_code == 200 and seen["purpose"] == "gentle"
    r = client.post("/companion/chat", headers=headers, json={
        "messages": [{"role": "user", "content": "hi"}],
        "purpose": "nope"})
    assert r.status_code == 422
