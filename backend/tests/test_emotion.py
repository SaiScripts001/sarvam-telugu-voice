"""Emotional upgrade tests (journeys 1-4 and friends).

In-memory fictional demo store only: no key, no network, no real
family data (the one live-translation test monkeypatches the
existing Mayura adapter). Covers A Voice from Home with the original
preserved, Remember Us? chronological memories with pending-approval
versions, Things I Never Said owner-only drafts with explicit
confirmation, One Question Between Generations with time-machine
approval, traditions, same-moment invitations (never live),
voluntary missions, conversations without delivery/read receipts,
presence and personalisation, sharing consent with revocation,
identical 404s for private/missing items, and no guilt or ranking
anywhere.
"""

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import emotion, family

client = TestClient(main.app)

FORBIDDEN_KEYS = {
    "rank", "ranking", "score", "priority", "points", "streak",
    "importance_score", "closeness_score", "guilt", "overdue",
    "delivered_at", "read_at", "seen_at",
}
GUILT_WORDS = ("overdue", "you haven't", "you have not", "neglect",
               "should have", "waiting for you", "missed out",
               "falling behind")
NOT_FOUND = {"error": {"title": "Not found",
                       "message": "That could not be found.",
                       "retry": False}}


@pytest.fixture(autouse=True)
def fresh_emotion_store():
    family.reset_family_store()
    emotion.reset_emotion_store()
    yield
    family.reset_family_store()
    emotion.reset_emotion_store()


def assert_no_ranking_or_guilt(payload):
    if isinstance(payload, dict):
        assert not (set(payload) & FORBIDDEN_KEYS), payload.keys()
        for value in payload.values():
            assert_no_ranking_or_guilt(value)
    elif isinstance(payload, list):
        for value in payload:
            assert_no_ranking_or_guilt(value)
    elif isinstance(payload, str):
        lowered = payload.lower()
        for word in GUILT_WORDS:
            assert word not in lowered, payload


def get(url, **params):
    response = client.get(url, params=params or None)
    assert response.status_code == 200, response.text
    return response.json()


def post(url, body, status=200):
    response = client.post(url, json=body)
    assert response.status_code == status, response.text
    return response.json()


# --- Overview, journeys, presence, personalisation ----------------------

def test_overview_is_demo_labelled_and_pressure_free():
    body = get("/emotion")
    assert body["demo"] is True
    assert "In-memory demo" in body["demo_note"]
    assert body["private_items_visible_to_others"] is False
    assert body["original_words_always_preserved"] is True
    assert body["drafts_sent_automatically"] is False
    assert body["activities_are_live"] is False
    assert body["delivery_or_read_receipts"] is False
    assert_no_ranking_or_guilt(body)


def test_journeys_one_to_four_are_described():
    body = get("/emotion/journeys")
    journeys = body["journeys"]
    assert [j["id"] for j in journeys] == ["1", "2", "3", "4"]
    assert [j["name"] for j in journeys] == [
        "A Voice from Home", "Remember Us?",
        "Things I Never Said",
        "One Question Between Generations"]
    for journey in journeys:
        assert journey["steps"] and journey["endpoints"]
        single = get(f"/emotion/journeys/{journey['id']}")
        assert single["journey"]["seed_example_id"] == \
            journey["seed_example_id"]
    assert client.get("/emotion/journeys/9").json() == NOT_FOUND
    assert_no_ranking_or_guilt(body)


def test_presence_is_self_written_and_never_live():
    members = get("/emotion/members")["members"]
    assert len(members) == len(family.list_members())
    for member in members:
        assert member["presence"]["is_live"] is False
    updated = client.put(
        "/emotion/members/amma/presence",
        json={"actor_id": "amma",
              "status_text": "Home this evening (example)",
              "sharing": "family"})
    assert updated.status_code == 200, updated.text
    profile = get("/emotion/members/amma/presence")["profile"]
    assert profile["presence"]["status_text"].startswith("Home")
    # Nobody can write someone else's presence.
    refused = client.put("/emotion/members/amma/presence",
                         json={"actor_id": "sai",
                               "status_text": "Not mine to write"})
    assert refused.status_code == 403
    assert "error" in refused.json()
    # Circles are reused from the family service.
    circles = get("/emotion/circles", viewer_id="sai")["circles"]
    assert {c["id"] for c in circles} >= {"cousins-corner"}


def test_personalization_preview_then_apply_per_member():
    before = get("/emotion/members/sai/personalization")
    preview = post(
        "/emotion/members/sai/personalization/preview",
        {"elder_mode": True, "language_code": "hi-IN"})
    assert preview["saved"] is False
    assert preview["proposed"]["elder_mode"] is True
    # Preview changed nothing.
    assert get("/emotion/members/sai/personalization") == before
    applied = client.put(
        "/emotion/members/sai/personalization",
        json={"actor_id": "sai", "elder_mode": True,
              "language_code": "hi-IN"})
    assert applied.status_code == 200, applied.text
    saved = get("/emotion/members/sai/personalization")
    assert saved["personalization"]["elder_mode"] is True
    assert saved["personalization"]["language"] == "Hindi"
    # Another member's personalisation is untouched and protected.
    other = get("/emotion/members/amma/personalization")
    assert other["personalization"]["elder_mode"] is False
    refused = client.put(
        "/emotion/members/amma/personalization",
        json={"actor_id": "sai", "elder_mode": True})
    assert refused.status_code == 403


# --- Journey 1: A Voice from Home ----------------------------------------

def test_voice_from_home_original_preserved_reply_and_collection():
    created = post("/emotion/voice-from-home", {
        "owner_id": "amma", "kind": "voice",
        "title": "Evening hello",
        "original_text": "Original words, exactly as said.",
        "transcript": "Original words, exactly as said.",
        "language_code": "te-IN",
        "media": {"filename": "hello.wav", "mime_type": "audio/wav",
                  "duration_seconds": 12},
        "recipient_ids": ["sai"],
        "purpose": "So Sai can hear home.",
        "translated_text": "Supplied translation.",
        "target_language_code": "en-IN",
    }, status=201)
    assert created["demo"] is True
    assert created["original"]["preserved"] is True
    assert created["original"]["original_text"] == \
        "Original words, exactly as said."
    assert created["translations"][0]["status"] == "supplied"
    assert created["translations"][0]["live"] is False
    assert created["permission"]["owner_id"] == "amma"
    assert created["permission"]["approved_recipient_ids"] == ["sai"]
    assert created["permission"]["purpose"] == "So Sai can hear home."
    message_id = created["id"]

    # The recipient can listen and reply; a third person cannot
    # even learn that the message exists.
    assert get(f"/emotion/voice-from-home/{message_id}",
               viewer_id="sai")["id"] == message_id
    hidden = client.get(f"/emotion/voice-from-home/{message_id}",
                        params={"viewer_id": "cousin-arjun"})
    missing = client.get("/emotion/voice-from-home/voice-nope",
                         params={"viewer_id": "cousin-arjun"})
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json() == NOT_FOUND

    reply = post(f"/emotion/voice-from-home/{message_id}/reply",
                 {"author_id": "sai", "kind": "text",
                  "text": "Reply in my own words.",
                  "language_code": "te-IN"})
    assert reply["reply"]["original_text"] == \
        "Reply in my own words."

    # More translation history never touches the original.
    updated = post(
        f"/emotion/voice-from-home/{message_id}/translations",
        {"actor_id": "sai", "translated_text": "Second translation.",
         "target_language_code": "hi-IN"})
    assert updated["original"]["original_text"] == \
        "Original words, exactly as said."
    assert len(updated["translations"]) == 2

    # Collections: Sai keeps it close; the collection is private.
    collection = post("/emotion/collections",
                      {"owner_id": "sai", "name": "Home voices"},
                      status=201)
    filled = post(
        f"/emotion/collections/{collection['id']}/messages",
        {"owner_id": "sai", "message_id": message_id})
    assert [m["id"] for m in filled["messages"]] == [message_id]
    assert client.get(f"/emotion/collections/{collection['id']}",
                      params={"viewer_id": "amma"}).json() == \
        NOT_FOUND
    listed = get("/emotion/voice-from-home", viewer_id="sai",
                 collection_id=collection["id"])
    assert [m["id"] for m in listed["messages"]] == [message_id]
    assert_no_ranking_or_guilt(created)


def test_voice_demo_translation_is_labelled_not_fabricated():
    created = post("/emotion/voice-from-home", {
        "owner_id": "amma", "kind": "text",
        "original_text": "Words without a live translation.",
        "language_code": "te-IN", "recipient_ids": ["sai"],
        "purpose": "A hello.",
        "request_translation": True,
        "target_language_code": "en-IN",
    }, status=201)
    entry = created["translations"][0]
    assert entry["status"] == "demo_unavailable"
    assert entry["live"] is False
    assert entry["translated_text"] is None
    assert created["original"]["original_text"] == \
        "Words without a live translation."


def test_voice_live_translation_uses_existing_adapter(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")
    seen = {}

    def fake_translate(text, source, target, api_key=None):
        seen.update(text=text, source=source, target=target,
                    has_key=bool(api_key))
        return {"translated_text": "Live translated words.",
                "model": "mayura:v1"}

    monkeypatch.setattr(main, "translate_with_mayura",
                        fake_translate)
    created = post("/emotion/voice-from-home", {
        "owner_id": "amma", "kind": "text",
        "original_text": "Words to translate live.",
        "language_code": "te-IN", "recipient_ids": ["sai"],
        "purpose": "A hello.", "request_translation": True,
        "target_language_code": "en-IN",
    }, status=201)
    assert seen == {"text": "Words to translate live.",
                    "source": "te-IN", "target": "en-IN",
                    "has_key": True}
    entry = created["translations"][0]
    assert entry["status"] == "live" and entry["live"] is True
    assert entry["translated_text"] == "Live translated words."
    assert "test-key-not-real" not in str(created)


def test_provider_failure_is_polished_and_never_raw(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")

    def failing_translate(text, source, target, api_key=None):
        raise RuntimeError("raw provider detail with secret text")

    monkeypatch.setattr(main, "translate_with_mayura",
                        failing_translate)
    response = client.post("/emotion/voice-from-home", json={
        "owner_id": "amma", "kind": "text",
        "original_text": "Words that stay original.",
        "language_code": "te-IN", "recipient_ids": ["sai"],
        "purpose": "A hello.", "request_translation": True,
        "target_language_code": "en-IN"})
    assert response.status_code == 201, response.text
    assert "raw provider detail" not in response.text
    assert "test-key-not-real" not in response.text
    entry = response.json()["translations"][0]
    assert entry["status"] == "demo_unavailable"
    assert entry["translated_text"] is None


# --- Journey 2: Remember Us? ----------------------------------------------

def test_memories_chronological_questions_and_version_approval():
    later = post("/emotion/memories", {
        "owner_id": "sai", "title": "Later memory",
        "body": "The newer one.", "occurred_at": "2024-05-01",
        "people_ids": ["sister"], "places": ["Hyderabad"],
        "recipient_ids": ["sister", "amma"],
        "purpose": "Remember together."}, status=201)
    earlier = post("/emotion/memories", {
        "owner_id": "sai", "title": "Earlier memory",
        "body": "The older one.", "occurred_at": "2015-05-01",
        "recipient_ids": ["sister"],
        "purpose": "Remember together."}, status=201)
    listed = get("/emotion/remember-us", viewer_id="sister")
    titles = [m["title"] for m in listed["memories"]]
    assert titles.index("Earlier memory") < \
        titles.index("Later memory")
    assert listed["order"] == "chronological"

    questions = get(
        f"/emotion/memories/{later['id']}/questions",
        viewer_id="sister")
    assert questions["source"] == "demo_contextual_prompts"
    assert questions["questions"]
    assert all(q["optional"] for q in questions["questions"])
    assert_no_ranking_or_guilt(questions)

    # Sister's version waits for Sai's approval and is hidden from
    # Amma meanwhile; the original version is never overwritten.
    added = post(f"/emotion/memories/{later['id']}/versions",
                 {"author_id": "sister",
                  "body": "How I remember it."}, status=201)
    version_id = added["new_version"]["id"]
    assert added["new_version"]["status"] == "pending_approval"
    amma_view = get(f"/emotion/memories/{later['id']}",
                    viewer_id="amma")
    assert all(v["id"] != version_id
               for v in amma_view["versions"])
    assert amma_view["current_version"]["body"] == "The newer one."
    # Only the owner can approve.
    refused = client.post(
        f"/emotion/memories/{later['id']}/versions/"
        f"{version_id}/approve", json={"owner_id": "amma"})
    assert refused.status_code == 403
    approved = post(
        f"/emotion/memories/{later['id']}/versions/"
        f"{version_id}/approve", {"owner_id": "sai"})
    assert approved["current_version"]["body"] == \
        "How I remember it."
    bodies = [v["body"] for v in approved["versions"]]
    assert "The newer one." in bodies  # original preserved

    # A declined version stays out.
    second = post(f"/emotion/memories/{earlier['id']}/versions",
                  {"author_id": "sister", "body": "Another take."},
                  status=201)
    declined = post(
        f"/emotion/memories/{earlier['id']}/versions/"
        f"{second['new_version']['id']}/decline",
        {"owner_id": "sai"})
    assert declined["current_version"]["body"] == "The older one."


# --- Journey 3: Things I Never Said ----------------------------------------

def test_never_said_is_owner_only_and_needs_explicit_confirm():
    draft = post("/emotion/never-said", {
        "owner_id": "sai", "title": "For Amma, one day",
        "body": "Words I have not said yet.",
        "language_code": "te-IN"}, status=201)
    assert draft["status"] == "private_draft"
    assert draft["auto_send"] is False
    draft_id = draft["id"]

    # Even the intended reader sees the identical 404 for now.
    hidden = client.get(f"/emotion/never-said/{draft_id}",
                        params={"viewer_id": "amma"})
    missing = client.get("/emotion/never-said/draft-nope",
                         params={"viewer_id": "amma"})
    assert hidden.json() == missing.json() == NOT_FOUND
    assert get("/emotion/never-said", owner_id="amma")["drafts"] \
        == []

    edited = client.put(f"/emotion/never-said/{draft_id}", json={
        "owner_id": "sai", "body": "Words, shaped a little more."})
    assert edited.status_code == 200, edited.text

    # No confirmation, no send — and nothing changes.
    refused = client.post(f"/emotion/never-said/{draft_id}/send",
                          json={"owner_id": "sai",
                                "recipient_ids": ["amma"]})
    assert refused.status_code == 422
    assert "Nothing has been sent" in \
        refused.json()["error"]["message"]
    assert client.get(f"/emotion/never-said/{draft_id}",
                      params={"viewer_id": "amma"}).json() == \
        NOT_FOUND

    sent = post(f"/emotion/never-said/{draft_id}/send", {
        "owner_id": "sai", "confirm": True,
        "recipient_ids": ["amma"],
        "purpose": "Words I chose to share with you."})
    assert sent["status"] == "sent_demo"
    assert "nothing was delivered" in sent["message"]
    assert get(f"/emotion/never-said/{draft_id}",
               viewer_id="amma")["body"] == \
        "Words, shaped a little more."
    # Everyone else still gets the identical 404.
    assert client.get(f"/emotion/never-said/{draft_id}",
                      params={"viewer_id": "sister"}).json() == \
        NOT_FOUND
    assert_no_ranking_or_guilt(sent)


# --- Journey 4: One Question Between Generations ---------------------------

def test_generation_question_answer_and_time_machine_approval():
    question = post("/emotion/generation-questions", {
        "asker_id": "sai", "recipient_id": "ammamma",
        "question": "Ammamma, how did festival mornings begin "
                    "in your childhood?",
        "language_code": "te-IN"}, status=201)
    question_id = question["id"]
    assert question["status"] == "invited"
    # Nobody else can see the question or answer it.
    assert client.get(
        f"/emotion/generation-questions/{question_id}",
        params={"viewer_id": "cousin-meera"}).json() == NOT_FOUND
    refused = client.post(
        f"/emotion/generation-questions/{question_id}/answer",
        json={"answerer_id": "sai", "answer": "Not mine to say."})
    assert refused.status_code == 403

    answered = post(
        f"/emotion/generation-questions/{question_id}/answer",
        {"answerer_id": "ammamma",
         "answer": "Answer in Ammamma's own words.",
         "language_code": "te-IN",
         "translated_text": "Supplied translation.",
         "target_language_code": "en-IN"})
    assert answered["status"] == "answered_pending_approval"
    assert answered["answer"]["original_text"] == \
        "Answer in Ammamma's own words."
    # Not in the time machine, and not visible to the family yet.
    assert get("/emotion/time-machine",
               viewer_id="cousin-meera")["entries"] == []
    assert client.get(
        f"/emotion/generation-questions/{question_id}",
        params={"viewer_id": "cousin-meera"}).json() == NOT_FOUND
    # The asker cannot approve someone else's answer.
    refused = client.post(
        f"/emotion/generation-questions/{question_id}/"
        "approve-time-machine", json={"actor_id": "sai"})
    assert refused.status_code == 403

    approved = post(
        f"/emotion/generation-questions/{question_id}/"
        "approve-time-machine", {"actor_id": "ammamma"})
    assert approved["status"] == "in_time_machine"
    entries = get("/emotion/time-machine",
                  viewer_id="cousin-meera")["entries"]
    assert len(entries) == 1
    assert entries[0]["answer"]["original_text"] == \
        "Answer in Ammamma's own words."
    assert entries[0]["sharing"]["owner_id"] == "sai"
    assert entries[0]["sharing"]["purpose"]
    assert_no_ranking_or_guilt(entries)


def test_generation_answer_can_stay_between_the_two_of_them():
    question = post("/emotion/generation-questions", {
        "asker_id": "sister", "recipient_id": "thatha",
        "question": "Thatha, one small story?"}, status=201)
    post(f"/emotion/generation-questions/{question['id']}/answer",
         {"answerer_id": "thatha", "answer": "A quiet answer."})
    kept = post(
        f"/emotion/generation-questions/{question['id']}/"
        "keep-between-us", {"actor_id": "thatha"})
    assert kept["status"] == "answered_kept_between_us"
    assert get("/emotion/time-machine",
               viewer_id="sai")["entries"] == []
    assert client.get(
        f"/emotion/generation-questions/{question['id']}",
        params={"viewer_id": "sai"}).json() == NOT_FOUND


# --- Traditions, same moment, missions --------------------------------------

def test_tradition_contribution_needs_owner_approval():
    tradition = post("/emotion/traditions", {
        "owner_id": "amma", "name": "Sunday tiffin",
        "description": "How Sunday mornings go at home.",
        "scope": "family",
        "purpose": "So the tradition travels with everyone."},
        status=201)
    added = post(
        f"/emotion/traditions/{tradition['id']}/contributions",
        {"author_id": "sister", "body": "My small addition."},
        status=201)
    assert added["new_contribution"]["status"] == \
        "pending_approval"
    cousin_view = get(f"/emotion/traditions/{tradition['id']}",
                      viewer_id="cousin-arjun")
    assert cousin_view["contributions"] == []
    approved = post(
        f"/emotion/traditions/{tradition['id']}/contributions/"
        f"{added['new_contribution']['id']}/approve",
        {"owner_id": "amma"})
    assert approved["contributions"][0]["body"] == \
        "My small addition."


def test_same_moment_is_invitation_only_never_live():
    activity = post("/emotion/same-moment", {
        "owner_id": "sai", "title": "Same song, three cities",
        "activity_kind": "song",
        "invited_ids": ["sister", "cousin-ananya"],
        "purpose": "A small shared moment."}, status=201)
    assert activity["is_live"] is False
    assert "Not live" in activity["live_note"]
    joined = post(f"/emotion/same-moment/{activity['id']}/respond",
                  {"member_id": "sister", "response": "joined"})
    statuses = {i["member_id"]: i["status"]
                for i in joined["invitations"]}
    assert statuses == {"sister": "joined",
                        "cousin-ananya": "invited"}
    declined = post(
        f"/emotion/same-moment/{activity['id']}/respond",
        {"member_id": "cousin-ananya", "response": "declined"})
    assert "Of course" in declined["message"]
    # Someone not invited cannot see it at all.
    assert client.get(f"/emotion/same-moment/{activity['id']}",
                      params={"viewer_id": "amma"}).json() == \
        NOT_FOUND
    assert_no_ranking_or_guilt(declined)


def test_missions_are_voluntary_without_scores():
    mission = post("/emotion/missions", {
        "owner_id": "sister", "title": "One old photo",
        "description": "Share the story behind one old photo, "
                       "only if you would like.",
        "recipient_ids": ["sai"],
        "purpose": "A gentle shared mission."}, status=201)
    assert mission["voluntary"] is True
    joined = post(f"/emotion/missions/{mission['id']}/join",
                  {"member_id": "sai"})
    assert joined["participants"][0]["status"] == "joined"
    done = post(f"/emotion/missions/{mission['id']}/done",
                {"member_id": "sai"})
    assert done["participants"][0]["status"] == "done"
    left = post(f"/emotion/missions/{mission['id']}/leave",
                {"member_id": "sai"})
    assert left["participants"] == []
    listed = get("/emotion/missions", viewer_id="sai")
    assert listed["voluntary"] is True
    assert_no_ranking_or_guilt(listed)


# --- Conversations ------------------------------------------------------------

def test_conversations_kinds_translation_history_and_search():
    conversation = post("/emotion/conversations", {
        "owner_id": "sai",
        "participant_ids": ["amma", "sister"],
        "title": "Home group (example)"}, status=201)
    assert conversation["kind"] == "group"
    conversation_id = conversation["id"]

    text = post(f"/emotion/conversations/{conversation_id}/messages",
                {"author_id": "amma", "kind": "text",
                 "original_text": "Festival shopping list words.",
                 "language_code": "te-IN"}, status=201)
    assert text["message"]["status"] == \
        "demo_saved_not_delivered"
    assert text["message"]["receipts"] == \
        "not_available_in_demo"
    voice = post(
        f"/emotion/conversations/{conversation_id}/messages",
        {"author_id": "sai", "kind": "voice",
         "transcript": "Voice note about the festival train.",
         "language_code": "te-IN",
         "media": {"filename": "note.wav",
                   "mime_type": "audio/wav",
                   "duration_seconds": 9}}, status=201)
    image = post(
        f"/emotion/conversations/{conversation_id}/messages",
        {"author_id": "sister", "kind": "image",
         "original_text": "Courtyard photo caption.",
         "media": {"filename": "courtyard.jpg",
                   "mime_type": "image/jpeg",
                   "alt_text": "The courtyard at festival time"}},
        status=201)
    assert image["message"]["media"]["stored"] is False

    # Translation history appends; originals never change.
    message_id = text["message"]["id"]
    translated = post(
        f"/emotion/conversations/{conversation_id}/messages/"
        f"{message_id}/translations",
        {"actor_id": "sai",
         "translated_text": "Supplied translation.",
         "target_language_code": "en-IN"})
    assert translated["message"]["original_text"] == \
        "Festival shopping list words."
    assert len(translated["message"]["translations"]) == 1

    found = get(f"/emotion/conversations/{conversation_id}/search",
                viewer_id="sister", q="festival")
    assert len(found["messages"]) == 3
    assert voice["message"]["id"] in \
        [m["id"] for m in found["messages"]]

    # Non-participants: identical 404, and global search cannot
    # leak the conversation to them.
    assert client.get(f"/emotion/conversations/{conversation_id}",
                      params={"viewer_id": "cousin-arjun"}
                      ).json() == NOT_FOUND
    leaked = get("/emotion/search", viewer_id="cousin-arjun",
                 q="festival shopping")
    assert leaked["results"] == []
    mine = get("/emotion/search", viewer_id="sai",
               q="festival shopping")
    assert mine["results"][0]["type"] == "conversation_message"
    assert_no_ranking_or_guilt(
        get(f"/emotion/conversations/{conversation_id}",
            viewer_id="sai"))


def test_one_to_one_conversation_rules():
    conversation = post("/emotion/conversations", {
        "owner_id": "sai", "participant_ids": ["amma"]},
        status=201)
    assert conversation["kind"] == "one_to_one"
    refused = client.post("/emotion/conversations", json={
        "owner_id": "sai", "participant_ids": ["amma"],
        "kind": "group"})
    assert refused.status_code == 422
    assert "error" in refused.json()


# --- Sharing consent ------------------------------------------------------------

def test_sharing_consent_and_revocation():
    memory = post("/emotion/memories", {
        "owner_id": "sai", "title": "Private at first",
        "body": "Only mine for now."}, status=201)
    memory_id = memory["id"]
    assert memory["sharing"]["scope"] == "private"
    assert client.get(f"/emotion/memories/{memory_id}",
                      params={"viewer_id": "sister"}).json() == \
        NOT_FOUND

    # Sharing needs a purpose and approved recipients.
    refused = client.post(
        f"/emotion/sharing/memory/{memory_id}/share",
        json={"owner_id": "sai", "scope": "members",
              "recipient_ids": ["sister"]})
    assert refused.status_code == 422
    shared = post(f"/emotion/sharing/memory/{memory_id}/share", {
        "owner_id": "sai", "scope": "members",
        "recipient_ids": ["sister", "amma"],
        "purpose": "Remember this together."})
    assert shared["permission"]["approved_recipient_ids"] == \
        ["sister", "amma"]
    assert get(f"/emotion/memories/{memory_id}",
               viewer_id="sister")["id"] == memory_id

    # Revoke one person, then everyone; access ends immediately.
    post(f"/emotion/sharing/memory/{memory_id}/revoke",
         {"owner_id": "sai", "recipient_id": "sister"})
    assert client.get(f"/emotion/memories/{memory_id}",
                      params={"viewer_id": "sister"}).json() == \
        NOT_FOUND
    assert get(f"/emotion/memories/{memory_id}",
               viewer_id="amma")["id"] == memory_id
    revoked = post(f"/emotion/sharing/memory/{memory_id}/revoke",
                   {"owner_id": "sai"})
    assert revoked["permission"]["revoked"] is True
    assert client.get(f"/emotion/memories/{memory_id}",
                      params={"viewer_id": "amma"}).json() == \
        NOT_FOUND
    # The owner always keeps their own memory.
    assert get(f"/emotion/memories/{memory_id}",
               viewer_id="sai")["id"] == memory_id
    # A non-owner cannot share someone else's private item, and
    # cannot learn that it exists.
    refused = client.post(
        f"/emotion/sharing/memory/{memory_id}/share",
        json={"owner_id": "sister", "scope": "family",
              "purpose": "Not mine to share."})
    assert refused.json() == NOT_FOUND


def test_circle_sharing_reuses_family_circles():
    voice = post("/emotion/voice-from-home", {
        "owner_id": "sai", "kind": "text",
        "original_text": "For the cousins circle.",
        "scope": "circle", "circle_id": "cousins-corner",
        "purpose": "A hello for our circle."}, status=201)
    assert get(f"/emotion/voice-from-home/{voice['id']}",
               viewer_id="cousin-meera")["id"] == voice["id"]
    # Amma is not in that circle: identical 404.
    assert client.get(f"/emotion/voice-from-home/{voice['id']}",
                      params={"viewer_id": "amma"}).json() == \
        NOT_FOUND


# --- Polished errors, secrets, seed privacy ------------------------------------

def test_errors_are_polished_and_secrets_refused():
    missing_viewer = client.get("/emotion/memories")
    assert missing_viewer.status_code == 422
    assert set(missing_viewer.json()["error"]) == \
        {"title", "message", "retry"}
    unknown_member = client.get("/emotion/memories",
                                params={"viewer_id": "nobody"})
    assert unknown_member.status_code == 404
    assert "error" in unknown_member.json()
    bad_body = client.post("/emotion/never-said",
                           content=b"not json",
                           headers={"Content-Type":
                                    "application/json"})
    assert bad_body.status_code == 422
    assert "error" in bad_body.json()

    secret = client.post("/emotion/never-said", json={
        "owner_id": "sai", "body": "Words.",
        "api_key": "should-never-appear"})
    assert secret.status_code == 422
    assert "should-never-appear" not in secret.text
    assert "error" in secret.json()


def test_seed_examples_are_fictional_and_private_seed_stays_private():
    drafts = get("/emotion/never-said", owner_id="sai")["drafts"]
    assert drafts and all(d["fictional_demo"] for d in drafts)
    assert get("/emotion/never-said", owner_id="amma")["drafts"] \
        == []
    voices = get("/emotion/voice-from-home",
                 viewer_id="sai")["messages"]
    assert voices[0]["fictional_demo"] is True
    assert_no_ranking_or_guilt(voices)
    assert_no_ranking_or_guilt(
        get("/emotion/traditions", viewer_id="sai"))
    assert_no_ranking_or_guilt(
        get("/emotion/same-moment", viewer_id="sai"))
