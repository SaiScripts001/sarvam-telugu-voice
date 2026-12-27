"""Day 2 API tests with a mocked Sarvam layer.

No real key, no network: every Sarvam call is monkeypatched.
Live Saaras/105B/Bulbul can only be proven with a real key on Sai's laptop.
"""

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import stories as stories_service
from app.services.sarvam import SarvamNotConfigured

client = TestClient(main.app)
ORIGIN = {"Origin": "http://127.0.0.1:8080"}


@pytest.fixture(autouse=True)
def tmp_story_file(tmp_path, monkeypatch):
    monkeypatch.setattr(stories_service, "STORY_FILE", tmp_path / "stories.json")


def test_health_demo_mode_without_key(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["sarvam_configured"] is False
    assert body["mode"] == "demo"
    assert "SARVAM_API_KEY" not in r.text


def test_health_developer_mode_with_key(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "fake-server-key-for-test")
    body = client.get("/health").json()
    assert body["sarvam_configured"] is True
    assert body["mode"] == "developer"
    assert body["products"]


def test_cors_preflight_from_local_frontend():
    r = client.options(
        "/stories",
        headers={**ORIGIN, "Access-Control-Request-Method": "POST"},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://127.0.0.1:8080"


def test_cors_header_on_actual_request():
    r = client.get("/health", headers=ORIGIN)
    assert r.headers["access-control-allow-origin"] == "http://127.0.0.1:8080"


def test_languages_and_next_question():
    assert list(client.get("/languages").json()["languages"]) == [
        "te-IN", "hi-IN", "en-IN", "kn-IN", "ta-IN",
        "ml-IN", "bn-IN", "gu-IN", "or-IN", "ur-IN",
    ]
    body = client.get("/questions/next", params={"language_code": "te-IN", "index": 0}).json()
    assert body["language_code"] == "te-IN"
    assert body["question"]


def test_transcribe_refuses_without_consent():
    r = client.post(
        "/stories/transcribe",
        files={"audio": ("story.webm", b"fake-audio", "audio/webm")},
        data={"language_code": "te-IN", "consent_confirmed": "false"},
    )
    assert r.status_code == 403


def test_transcribe_missing_key_is_demo_fallback_not_500(monkeypatch):
    def no_key(*args, **kwargs):
        raise SarvamNotConfigured("not configured")

    monkeypatch.setattr(main, "transcribe_with_saaras", no_key)
    r = client.post(
        "/stories/transcribe",
        files={"audio": ("story.webm", b"fake-audio", "audio/webm")},
        data={"language_code": "te-IN", "consent_confirmed": "true"},
    )
    assert r.status_code == 503
    assert r.json()["demo_fallback"] is True
    assert r.json()["error"] == "sarvam_not_configured"


def test_transcribe_mocked_success(monkeypatch):
    monkeypatch.setattr(
        main, "transcribe_with_saaras",
        lambda audio, name, lang, **kwargs: {"transcript": "Amma navvindi", "language_code": lang},
    )
    r = client.post(
        "/stories/transcribe",
        files={"audio": ("story.webm", b"fake-audio", "audio/webm")},
        data={"language_code": "te-IN", "consent_confirmed": "true"},
    )
    assert r.status_code == 200
    assert r.json()["transcript"] == "Amma navvindi"


def test_extract_refuses_without_consent():
    r = client.post("/stories/extract", json={
        "transcript": "Amma laughed", "language_code": "en-IN",
        "family_member": "Amma", "consent_confirmed": False,
    })
    assert r.status_code == 422


def test_extract_missing_key_is_demo_fallback(monkeypatch):
    def no_key(*args, **kwargs):
        raise SarvamNotConfigured("not configured")

    monkeypatch.setattr(main, "extract_memory_with_sarvam_llm", no_key)
    r = client.post("/stories/extract", json={
        "transcript": "Amma laughed", "language_code": "en-IN",
        "family_member": "Amma", "consent_confirmed": True,
    })
    assert r.status_code == 503
    assert r.json()["demo_fallback"] is True


def test_extract_save_list_flow_mocked(monkeypatch):
    monkeypatch.setattr(
        main, "extract_memory_with_sarvam_llm",
        lambda transcript, lang, member, **kwargs: {
            "people": ["Amma"], "places": ["Warangal"],
            "memories": ["Amma laughed about the old radio"],
            "emotion": "joy", "follow_up_question": "What made you laugh?",
        },
    )
    extracted = client.post("/stories/extract", json={
        "transcript": "Amma laughed about the old radio today",
        "language_code": "en-IN", "family_member": "Amma",
        "consent_confirmed": True,
    }).json()
    assert extracted["people"] == ["Amma"]

    saved = client.post("/stories", json={
        "family_member": "Amma", "language_code": "en-IN",
        "question": "What made you smile?",
        "transcript": "Amma laughed about the old radio today",
        "consent_confirmed": True, **extracted,
    })
    assert saved.status_code == 201
    assert saved.json()["id"]

    listed = client.get("/stories").json()["stories"]
    assert len(listed) == 1
    assert listed[0]["family_member"] == "Amma"
    assert listed[0]["follow_up_question"] == "What made you laugh?"


def test_save_refuses_without_consent():
    r = client.post("/stories", json={
        "family_member": "Amma", "language_code": "en-IN",
        "question": "Q?", "transcript": "A story", "consent_confirmed": False,
    })
    assert r.status_code == 422
    assert client.get("/stories").json()["stories"] == []


def test_read_aloud_missing_key_is_demo_fallback(monkeypatch):
    def no_key(*args, **kwargs):
        raise SarvamNotConfigured("not configured")

    monkeypatch.setattr(main, "read_aloud_with_bulbul", no_key)
    r = client.post("/stories/read-aloud", json={"text": "Namaskaram", "language_code": "te-IN"})
    assert r.status_code == 503
    assert r.json()["demo_fallback"] is True


def test_read_aloud_mocked_success(monkeypatch):
    monkeypatch.setattr(main, "read_aloud_with_bulbul", lambda text, lang, **kwargs: b"RIFF-fake-wav")
    r = client.post("/stories/read-aloud", json={"text": "Namaskaram", "language_code": "te-IN"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/wav")
    assert r.content == b"RIFF-fake-wav"


ALL_CODES = [
    "te-IN", "hi-IN", "en-IN", "kn-IN", "ta-IN",
    "ml-IN", "bn-IN", "gu-IN", "or-IN", "ur-IN",
]


def test_next_question_in_every_language():
    for code in ALL_CODES:
        body = client.get(
            "/questions/next", params={"language_code": code, "index": 1}
        ).json()
        assert body["language_code"] == code
        assert body["question"].strip()


def test_extract_and_save_accept_every_language(monkeypatch):
    monkeypatch.setattr(
        main, "extract_memory_with_sarvam_llm",
        lambda transcript, lang, member, **kwargs: {
            "people": [], "places": [], "memories": ["kept"],
            "emotion": "joy", "follow_up_question": "And then?",
        },
    )
    for code in ALL_CODES:
        r = client.post("/stories/extract", json={
            "transcript": "A small moment", "language_code": code,
            "family_member": "Amma", "consent_confirmed": True,
        })
        assert r.status_code == 200, code
        saved = client.post("/stories", json={
            "family_member": "Amma", "language_code": code,
            "question": "Q?", "transcript": "A small moment",
            "consent_confirmed": True,
        })
        assert saved.status_code == 201, code
        assert saved.json()["language_code"] == code


def test_read_aloud_urdu_is_honest_demo_fallback():
    # Bulbul has no Urdu voice (Sarvam docs, checked 26 Dec 2026):
    # even the real service function must refuse cleanly, never fake audio.
    from app.services.sarvam import (
        SarvamLanguageUnsupported, read_aloud_with_bulbul,
    )
    try:
        read_aloud_with_bulbul("سلام", "ur-IN")
        raise AssertionError("Urdu TTS must not fake a live result")
    except SarvamLanguageUnsupported:
        pass
    r = client.post("/stories/read-aloud",
                    json={"text": "سلام", "language_code": "ur-IN"})
    assert r.status_code == 503
    assert r.json()["demo_fallback"] is True


def test_odia_code_maps_to_sarvam_od_in():
    from app.services.sarvam import sarvam_language_code
    assert sarvam_language_code("or-IN") == "od-IN"
    assert sarvam_language_code("ur-IN") == "ur-IN"
    assert sarvam_language_code("te-IN") == "te-IN"


def test_transcribe_rejects_unknown_language():
    r = client.post(
        "/stories/transcribe",
        files={"audio": ("story.webm", b"fake-audio", "audio/webm")},
        data={"language_code": "xx-IN", "consent_confirmed": "true"},
    )
    assert r.status_code == 422
