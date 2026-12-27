"""Living Family World tests.

Demo identity only: in-memory store mirrored to a temporary JSON
file (never the repo's backend/data), fictional seeded family, no
key, no network. Covers create / invite (code, WhatsApp link, QR
payload) / revoke / expire / join, session restore / lock / sign
out, shared-device profile privacy, demo-verification switching
that locks the previous session, preferences, permission-aware
universal search (Telugu + English, type/date filters, private
items hidden from everyone but their owner), demo devices, the
privacy summary, polished error JSON, and no ranking anywhere.
"""

import re

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import family, world

client = TestClient(main.app)

FORBIDDEN_KEYS = {"rank", "ranking", "score", "priority",
                  "importance_score", "closeness_score", "points"}


@pytest.fixture(autouse=True)
def fresh_world_store(tmp_path):
    world.reset_world_store(tmp_path / "world_demo.json")
    family.reset_family_store()
    yield tmp_path / "world_demo.json"
    world.reset_world_store(tmp_path / "world_demo.json")
    family.reset_family_store()


def assert_no_ranking_keys(payload):
    if isinstance(payload, dict):
        assert not (set(payload) & FORBIDDEN_KEYS), payload.keys()
        for value in payload.values():
            assert_no_ranking_keys(value)
    elif isinstance(payload, list):
        for value in payload:
            assert_no_ranking_keys(value)


def assert_polished_error(response, status):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}, body
    assert set(body["error"]) == {"title", "message", "retry"}, body
    assert body["error"]["title"] and body["error"]["message"]
    assert isinstance(body["error"]["retry"], bool)
    # No raw validation/exception leakage.
    assert "detail" not in response.text
    assert "Traceback" not in response.text
    return body["error"]


def create_family(name="Sai", family_name="Our Home"):
    r = client.post("/world/families", json={
        "family_name": family_name, "creator_name": name,
        "relationship": "son", "language": "te-IN"})
    assert r.status_code == 201, r.text
    return r.json()


def invite(family_id, created_by, expires_hours=72):
    r = client.post("/world/invitations", json={
        "family_id": family_id, "created_by": created_by,
        "expires_hours": expires_hours})
    assert r.status_code == 201, r.text
    return r.json()


def join(code, name="Amma", relationship="mother"):
    return client.post("/world/join", json={
        "code": code, "name": name, "relationship": relationship,
        "language": "Telugu"})


def search(**params):
    r = client.get("/world/search", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def result_ids(body):
    return {r["id"] for r in body["results"]}


# --- Overview / create / persistence ------------------------------------

def test_overview_is_labelled_demo_with_all_search_types():
    body = client.get("/world").json()
    assert body["demo"] is True
    assert "not real sign-in" in body["demo_note"]
    assert body["search_types"] == [
        "members", "memories", "photos", "voice", "transcripts",
        "messages", "letters", "recipes", "questions", "activities",
        "storybooks"]
    assert body["member_count"] >= 13
    assert body["seeded_item_count"] >= 20
    assert body["private_items_visible_to_others"] is False
    assert_no_ranking_keys(body)


def test_create_family_returns_profile_and_demo_session():
    body = create_family()
    assert body["demo"] is True
    assert body["family_id"] and body["member_id"]
    assert body["session_token"].startswith("demo_")
    assert body["profile"]["name"] == "Sai"
    assert body["profile"]["relationship"] == "son"
    assert body["profile"]["language"] == "te-IN"
    assert body["profile"]["language_name"] == "Telugu"
    assert body["profile"]["avatar_initial"] == "S"
    assert body["profile"]["is_creator"] is True
    assert body["family"]["name"] == "Our Home"
    assert_no_ranking_keys(body)
    # Session restores the same profile + preferences.
    restored = client.get(
        f"/world/session/{body['session_token']}").json()
    assert restored["locked"] is False
    assert restored["profile"]["member_id"] == body["member_id"]
    assert restored["preferences"]["language"] == "te-IN"


def test_demo_identity_persists_to_json_without_raw_token(
        fresh_world_store):
    body = create_family()
    saved = fresh_world_store.read_text(encoding="utf-8")
    assert "Our Home" in saved
    # Only the token hash is kept — never the raw demo token.
    assert body["session_token"] not in saved
    # Simulate a backend restart: reload from the JSON file.
    world.reset_world_store(fresh_world_store, load_existing=True)
    restored = client.get(f"/world/session/{body['session_token']}")
    assert restored.status_code == 200, restored.text
    assert restored.json()["profile"]["name"] == "Sai"
    profiles = client.get(
        f"/world/families/{body['family_id']}/profiles").json()
    assert [p["name"] for p in profiles["profiles"]] == ["Sai"]


def test_create_family_validation_errors_are_polished():
    assert_polished_error(client.post("/world/families", json={
        "family_name": "Home"}), 422)
    assert_polished_error(client.post("/world/families", json={
        "family_name": "Home", "creator_name": "Sai",
        "relationship": "son", "language": "xx-IN"}), 422)
    assert_polished_error(client.post(
        "/world/families", content="not json",
        headers={"Content-Type": "application/json"}), 422)
    assert_polished_error(client.get("/world/no-such-thing"), 404)
    # Missing query parameter on a world route: polished, not raw.
    assert_polished_error(client.get("/world/privacy-summary"), 422)


# --- Invitations: code / WhatsApp / QR / revoke / expire / join ---------

def test_invitation_code_whatsapp_qr_and_join():
    creator = create_family()
    inv = invite(creator["family_id"], creator["member_id"])
    assert re.fullmatch(r"ANV-[A-Z0-9]{4}-[A-Z0-9]{4}", inv["code"])
    assert inv["revocable"] is True
    assert inv["status"] == "active"
    assert inv["expires_at"] > inv["created_at"]
    assert inv["whatsapp_link"].startswith("https://wa.me/?text=")
    assert inv["code"] in inv["share_text"]
    # QR payload is plain text the frontend can render as a QR code.
    assert inv["code"] in inv["qr_payload"]
    assert creator["family_id"] in inv["qr_payload"]
    assert_no_ranking_keys(inv)
    # Joining works with a lowercase, dash-free code too.
    joined = join(inv["code"].lower().replace("-", ""))
    assert joined.status_code == 201, joined.text
    body = joined.json()
    assert body["family_id"] == creator["family_id"]
    assert body["profile"]["name"] == "Amma"
    assert body["profile"]["language"] == "te-IN"
    assert body["session_token"].startswith("demo_")
    assert body["member_id"] != creator["member_id"]


def test_revoked_and_expired_and_unknown_invitations_rejected():
    creator = create_family()
    inv = invite(creator["family_id"], creator["member_id"])
    revoked = client.post(f"/world/invitations/{inv['code']}/revoke",
                          json={})
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"
    assert revoked.json()["revoked_at"]
    error = assert_polished_error(join(inv["code"]), 410)
    assert "cancelled" in error["title"]
    # Revoking again is harmless; unknown codes are polished 404s.
    assert client.post(f"/world/invitations/{inv['code']}/revoke",
                       json={}).status_code == 200
    assert_polished_error(
        client.post("/world/invitations/ANV-XXXX-XXXX/revoke",
                    json={}), 404)
    # An invitation that expires at once cannot be joined.
    expired = invite(creator["family_id"], creator["member_id"],
                     expires_hours=0)
    error = assert_polished_error(join(expired["code"]), 410)
    assert "expired" in error["title"]
    assert_polished_error(join("ANV-ZZZZ-ZZZZ"), 404)


def test_invitation_requires_family_member_and_sane_expiry():
    creator = create_family()
    other = create_family(name="Other", family_name="Elsewhere")
    # A member of another family cannot invite into this one.
    assert_polished_error(client.post("/world/invitations", json={
        "family_id": creator["family_id"],
        "created_by": other["member_id"]}), 403)
    assert_polished_error(client.post("/world/invitations", json={
        "family_id": "family-nope",
        "created_by": creator["member_id"]}), 404)
    assert_polished_error(client.post("/world/invitations", json={
        "family_id": creator["family_id"],
        "created_by": creator["member_id"],
        "expires_hours": 24 * 31}), 422)
    assert_polished_error(client.post("/world/invitations", json={
        "family_id": creator["family_id"],
        "created_by": creator["member_id"],
        "expires_hours": "soon"}), 422)


# --- Session lock / sign out / profiles / switch -------------------------

def test_lock_hides_profile_details_and_signout_ends_session():
    creator = create_family()
    token = creator["session_token"]
    locked = client.post("/world/lock", json={"session_token": token})
    assert locked.status_code == 200, locked.text
    assert locked.json()["locked"] is True
    restored = client.get(f"/world/session/{token}").json()
    assert restored["locked"] is True
    assert restored["status"] == "locked"
    # Locked restore is an identity hint only — no preferences.
    assert "preferences" not in restored
    assert set(restored["profile"]) == {
        "member_id", "name", "relationship", "avatar_initial"}
    # Sign out (header token) ends the session for good.
    signed_out = client.post(
        "/world/signout", json={},
        headers={"X-World-Session": token})
    assert signed_out.status_code == 200, signed_out.text
    assert signed_out.json()["signed_out"] is True
    assert_polished_error(client.get(f"/world/session/{token}"), 401)
    assert_polished_error(client.post("/world/lock", json={}), 401)
    assert_polished_error(
        client.get("/world/session/demo_not-a-session"), 401)


def test_shared_device_profiles_expose_names_only():
    creator = create_family()
    inv = invite(creator["family_id"], creator["member_id"])
    join(inv["code"])
    body = client.get(
        f"/world/families/{creator['family_id']}/profiles").json()
    assert {p["name"] for p in body["profiles"]} == {"Sai", "Amma"}
    for profile in body["profiles"]:
        # Name / relationship / avatar initial (+ id to switch to).
        assert set(profile) == {"member_id", "name", "relationship",
                                "avatar_initial"}
    # No private content, preferences or tokens anywhere.
    text = str(body)
    for secret in ("velvetmoon", "preferences", "session_token",
                   "interests", "language"):
        assert secret not in text
    assert_polished_error(
        client.get("/world/families/family-nope/profiles"), 404)


def test_switch_locks_previous_session_with_demo_verification():
    creator = create_family()
    inv = invite(creator["family_id"], creator["member_id"])
    amma = join(inv["code"]).json()
    switched = client.post("/world/switch", json={
        "family_id": creator["family_id"],
        "member_id": amma["member_id"],
        "previous_session_token": creator["session_token"]})
    assert switched.status_code == 200, switched.text
    body = switched.json()
    assert body["profile"]["name"] == "Amma"
    assert body["demo_verification"] is True
    assert "no password" in body["verification_label"].lower() or \
        "without a password" in body["verification_label"].lower()
    assert body["locked_previous_session"] is True
    assert body["session_token"] != creator["session_token"]
    # The previous person's session is locked; the new one is active.
    previous = client.get(
        f"/world/session/{creator['session_token']}").json()
    assert previous["locked"] is True
    current = client.get(f"/world/session/{body['session_token']}").json()
    assert current["locked"] is False
    assert current["profile"]["name"] == "Amma"
    assert_no_ranking_keys(body)
    # Switching to a profile from another family is refused.
    assert_polished_error(client.post("/world/switch", json={
        "family_id": creator["family_id"], "member_id": "sai"}), 403)
    assert_polished_error(client.post("/world/switch", json={
        "family_id": creator["family_id"],
        "member_id": "member-nope"}), 404)


# --- Preferences ----------------------------------------------------------

def test_preferences_defaults_and_full_update():
    creator = create_family()
    member_id = creator["member_id"]
    defaults = client.get(
        f"/world/members/{member_id}/preferences").json()
    prefs = defaults["preferences"]
    assert prefs["language"] == "te-IN"
    assert prefs["voice_text"] == "both"
    assert prefs["font_size"] == "medium"
    assert prefs["theme"] == "warm"
    assert set(prefs["accessibility"]) == {
        "large_text", "high_contrast", "reduce_motion", "captions"}
    assert set(prefs["notifications"]) == {
        "family_messages", "reminders", "weekly_digest"}

    updated = client.put(f"/world/members/{member_id}/preferences",
                         json={
                             "language": "Hindi",
                             "voice_text": "voice",
                             "accessibility": {"large_text": True,
                                               "reduce_motion": True},
                             "font_size": "extra_large",
                             "theme": "dark",
                             "notifications": {"weekly_digest": True},
                             "interests": ["songs", "recipes"]})
    assert updated.status_code == 200, updated.text
    prefs = updated.json()["preferences"]
    assert prefs["language"] == "hi-IN"
    assert prefs["language_name"] == "Hindi"
    assert prefs["voice_text"] == "voice"
    # Partial maps merge: untouched choices keep their values.
    assert prefs["accessibility"]["large_text"] is True
    assert prefs["accessibility"]["captions"] is True
    assert prefs["accessibility"]["high_contrast"] is False
    assert prefs["font_size"] == "extra_large"
    assert prefs["theme"] == "dark"
    assert prefs["notifications"]["weekly_digest"] is True
    assert prefs["notifications"]["family_messages"] is True
    assert prefs["interests"] == ["songs", "recipes"]
    # And the update sticks (and shows on session restore).
    again = client.get(f"/world/members/{member_id}/preferences").json()
    assert again["preferences"] == prefs
    restored = client.get(
        f"/world/session/{creator['session_token']}").json()
    assert restored["preferences"]["theme"] == "dark"
    # Numeric font size and list-style accessibility also work.
    numeric = client.put(f"/world/members/{member_id}/preferences",
                         json={"font_size": 20,
                               "accessibility": ["captions"]})
    assert numeric.json()["preferences"]["font_size"] == 20
    assert numeric.json()["preferences"]["accessibility"] == {
        "large_text": False, "high_contrast": False,
        "reduce_motion": False, "captions": True}


def test_preferences_validation_is_polished():
    creator = create_family()
    member_id = creator["member_id"]
    for payload in ({"language": "xx-IN"}, {"voice_text": "shout"},
                    {"font_size": "huge"}, {"font_size": 99},
                    {"theme": "neon"}, {"interests": "songs"},
                    {"accessibility": {"telepathy": True}},
                    {"notifications": {"spam": True}},
                    {"unknown_field": 1}, {}):
        assert_polished_error(client.put(
            f"/world/members/{member_id}/preferences",
            json=payload), 422)
    assert_polished_error(
        client.get("/world/members/member-nope/preferences"), 404)
    assert_polished_error(client.put(
        "/world/members/member-nope/preferences",
        json={"theme": "dark"}), 404)


# --- Universal search -------------------------------------------------------

def test_search_browse_covers_every_type_without_ranking():
    body = search(q="", member_id="sai")
    assert set(body["counts_by_type"]) == {
        "members", "memories", "photos", "voice", "transcripts",
        "messages", "letters", "recipes", "questions", "activities",
        "storybooks"}
    assert body["total"] == len(body["results"]) >= 30
    assert body["total"] == sum(body["counts_by_type"].values())
    for result in body["results"]:
        assert result["title"] and result["type"]
        assert result["owner_id"] and result["date"]
    assert_no_ranking_keys(body)


def test_search_english_and_telugu_keywords():
    english = search(q="pongal", member_id="sai", type="recipes")
    assert "w-recipe-pongal" in result_ids(english)
    telugu = search(q="పొంగలి", member_id="sai", type="recipes")
    assert result_ids(telugu) == {"w-recipe-pongal"}
    # Telugu keyword shared by all three seeded recipes.
    recipes = search(q="వంటకం", member_id="sai", type="recipes")
    assert result_ids(recipes) == {
        "w-recipe-pongal", "w-recipe-pulusu", "w-recipe-arjun"}
    radio = search(q="రేడియో", member_id="sai")
    assert {"w-mem-radio", "w-transcript-radio",
            "w-book-radio"} <= result_ids(radio)
    # Multi-word English phrase search.
    walk = search(q="evening walk", member_id="sai",
                  type="activities")
    assert "w-act-walk" in result_ids(walk)


def test_search_members_type_and_date_filters():
    cousins = search(q="cousin", member_id="sai", type="members")
    assert result_ids(cousins) == {
        "cousin-ananya", "cousin-arjun", "cousin-meera"}
    assert all(r["type"] == "members" for r in cousins["results"])
    photos = search(q="festival", member_id="sai", type="photo")
    assert photos["type"] == "photos"  # singular alias normalised
    assert "w-photo-festival" in result_ids(photos)
    assert all(r["type"] == "photos" for r in photos["results"])
    january = search(q="", member_id="sai", type="recipes",
                     date_from="2025-01-01", date_to="2025-01-31")
    assert result_ids(january) == {"w-recipe-pongal"}
    later = search(q="mango", member_id="sai",
                   date_from="2025-06-01")
    assert "w-mem-mango" not in result_ids(later)
    assert_polished_error(client.get("/world/search", params={
        "q": "x", "member_id": "sai", "type": "secrets"}), 422)
    assert_polished_error(client.get("/world/search", params={
        "q": "x", "member_id": "sai", "date_from": "last week"}), 422)
    assert_polished_error(client.get("/world/search", params={
        "q": "x", "member_id": "sai", "date_from": "2025-02-01",
        "date_to": "2025-01-01"}), 422)
    assert_polished_error(client.get("/world/search", params={
        "q": "x", "member_id": "member-nope"}), 404)


def test_search_private_items_only_for_owner():
    # Seeded private items: owner finds them, nobody else does —
    # not family, not a newly created member, not anonymous.
    creator = create_family()
    for query, owner in (("velvetmoon", "sai"),
                         ("silverkite", "sister"),
                         ("quietharbor", "sai")):
        assert search(q=query, member_id=owner)["total"] == 1
        for viewer in ("amma", "thatha", "cousin-ananya",
                       creator["member_id"]):
            if viewer == owner:
                continue
            assert search(q=query, member_id=viewer)["total"] == 0, \
                (query, viewer)
        assert search(q=query)["total"] == 0
    # The family-architecture private journal follows the same rule.
    assert "family:item-sai-private-journal" in result_ids(
        search(q="quiet note", member_id="sai"))
    assert search(q="quiet note", member_id="sister")["total"] == 0
    assert search(q="quiet note")["total"] == 0


def test_search_member_shared_items_only_for_recipients():
    # Thatha's voice memory is shared with Sai + Keerthi only.
    for viewer in ("thatha", "sai", "sister"):
        assert "w-voice-thatha" in result_ids(search(
            q="village well", member_id=viewer, type="voice"))
    for viewer in ("amma", "cousin-arjun"):
        assert "w-voice-thatha" not in result_ids(search(
            q="village well", member_id=viewer, type="voice"))
    # Family-wide seeded content is open to a new demo member too.
    creator = create_family()
    assert "w-recipe-pongal" in result_ids(search(
        q="pongal", member_id=creator["member_id"], type="recipes"))


def test_search_never_shows_other_families_members():
    creator = create_family(name="Zoyaunique")
    # Sai (seeded demo family) cannot find another family's member.
    assert search(q="Zoyaunique", member_id="sai",
                  type="members")["total"] == 0
    assert search(q="Zoyaunique")["total"] == 0
    # The member themself, and seeded demo members, are findable.
    own = search(q="Zoyaunique", member_id=creator["member_id"],
                 type="members")
    assert result_ids(own) == {creator["member_id"]}
    seeded = search(q="Ammamma", member_id=creator["member_id"],
                    type="members")
    assert "ammamma" in result_ids(seeded)


# --- Devices & privacy -------------------------------------------------------

def test_devices_list_and_revoke_ends_session():
    creator = create_family()
    member_id = creator["member_id"]
    body = client.get(f"/world/members/{member_id}/devices",
                      params={"session_token":
                              creator["session_token"]}).json()
    assert len(body["devices"]) == 1
    device = body["devices"][0]
    assert device["status"] == "active"
    assert device["current"] is True
    assert device["demo"] is True
    # Someone else cannot revoke it.
    assert_polished_error(client.post(
        f"/world/devices/{device['device_id']}/revoke",
        json={"member_id": "sai"}), 403)
    revoked = client.post(
        f"/world/devices/{device['device_id']}/revoke",
        json={"member_id": member_id})
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"
    assert revoked.json()["sessions_ended"] == 1
    # The revoked device's session no longer restores.
    assert_polished_error(
        client.get(f"/world/session/{creator['session_token']}"), 401)
    listed = client.get(
        f"/world/members/{member_id}/devices").json()["devices"]
    assert listed[0]["status"] == "revoked"
    assert_polished_error(client.post(
        "/world/devices/device-nope/revoke", json={}), 404)
    assert_polished_error(
        client.get("/world/members/member-nope/devices"), 404)


def test_privacy_summary_counts_without_private_content():
    body = client.get("/world/members/sai/privacy-summary").json()
    assert body["demo"] is True
    assert body["private_items"]["count"] >= 2
    assert "only you" in body["private_items"]["visible_to"]
    assert body["shared_items"]["count"] >= 1
    assert body["devices"]["total"] >= 1
    assert body["controls"]
    assert "hashed demo session" in body["what_is_stored"]
    # Counts only — private titles/keywords never appear.
    text = str(body)
    assert "velvetmoon" not in text and "quietharbor" not in text
    assert_no_ranking_keys(body)
    alias = client.get("/world/privacy-summary",
                       params={"member_id": "sai"})
    assert alias.status_code == 200
    assert_polished_error(
        client.get("/world/members/member-nope/privacy-summary"), 404)


def test_existing_endpoints_still_work():
    assert client.get("/health").status_code == 200
    family_body = client.get("/family").json()
    assert family_body["demo"] is True
    # Non-world validation errors keep FastAPI's existing shape.
    r = client.post("/stories/extract", json={"transcript": "hi"})
    assert r.status_code == 422
    assert "detail" in r.json()
