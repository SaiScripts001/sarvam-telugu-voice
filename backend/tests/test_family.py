"""Entire Family Connection Architecture tests.

In-memory fictional demo store only: no key, no network, no real
family data. Covers the equal-importance principle (no ranking /
scores anywhere), the extended-family seed, flexible relationships,
optional circles with independent visibility, personal vs shared
context separation, private items never visible to others/circles,
revocation, the seven capabilities, and relationship-aware
companion suggestions without pressure.
"""

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services import family

client = TestClient(main.app)

FORBIDDEN_KEYS = {"rank", "ranking", "score", "priority",
                  "importance_score", "closeness_score", "points"}
GUILT_WORDS = ("overdue", "you haven't", "you have not", "missed",
               "neglect", "should have", "waiting for you")


@pytest.fixture(autouse=True)
def fresh_family_store():
    family.reset_family_store()
    yield
    family.reset_family_store()


def assert_no_ranking_keys(payload):
    if isinstance(payload, dict):
        assert not (set(payload) & FORBIDDEN_KEYS), payload.keys()
        for value in payload.values():
            assert_no_ranking_keys(value)
    elif isinstance(payload, list):
        for value in payload:
            assert_no_ranking_keys(value)


def members():
    return client.get("/family/members").json()["members"]


def items_for(viewer_id, context=None):
    params = {"viewer_id": viewer_id}
    if context:
        params["context"] = context
    r = client.get("/family/items", params=params)
    assert r.status_code == 200, r.text
    return r.json()["items"]


# --- Seed & principle ---------------------------------------------------

def test_overview_states_demo_and_equal_importance():
    body = client.get("/family").json()
    assert body["demo"] is True
    assert "In-memory demo" in body["demo_note"]
    assert body["equal_importance"] is True
    assert body["circles_are_optional"] is True
    assert body["private_items_visible_to_others"] is False
    assert body["visibility_scopes"] == [
        "private", "members", "circle", "family"]
    assert_no_ranking_keys(body)


def test_seed_is_extended_fictional_family():
    seed = members()
    by_group = {}
    for member in seed:
        by_group.setdefault(member["relation_group"], []).append(member)
        # Every profile carries relation, city, language, interests.
        assert member["relation"] and member["city"]
        assert member["language_code"] and member["language"]
        assert member["interests"]
        assert member["fictional_demo"] is True
    assert len(by_group["grandparent"]) == 2
    assert len(by_group["parent"]) == 2
    # Two siblings: Sai himself and his sister.
    assert {m["id"] for m in by_group["self"] + by_group["sibling"]} \
        == {"sai", "sister"}
    assert len(by_group["cousin"]) == 3
    assert len(by_group["uncle"]) == 1
    # Aunt / child / guardian examples are present as equals.
    assert len(by_group["aunt"]) == 1
    assert len(by_group["child"]) == 1
    assert len(by_group["guardian"]) == 1
    # Many cities and more than one language.
    assert len({m["city"] for m in seed}) >= 4
    assert len({m["language_code"] for m in seed}) >= 3
    assert_no_ranking_keys(seed)


def test_member_profile_and_unknown_member():
    sai = client.get("/family/members/sai").json()
    assert sai["name"] == "Sai"
    assert client.get("/family/members/nobody").status_code == 404


def test_flexible_member_and_relationship_creation():
    created = client.post("/family/members", json={
        "name": "Chinnamma (example)", "relation": "pinni",
        "relation_group": "aunt", "city": "Guntur",
        "language_code": "te-IN", "interests": ["songs"]})
    assert created.status_code == 201
    new_id = created.json()["id"]
    rel = client.post("/family/relationships", json={
        "from_member_id": "sai", "to_member_id": new_id,
        "label": "nephew–pinni (our family's word)"})
    assert rel.status_code == 201
    listed = client.get(
        "/family/relationships", params={"member_id": "sai"}
    ).json()["relationships"]
    assert any(r["to_member_id"] == new_id for r in listed)
    # Unknown people and self-relationships are refused cleanly.
    assert client.post("/family/relationships", json={
        "from_member_id": "sai", "to_member_id": "ghost",
        "label": "cousin"}).status_code == 404
    assert client.post("/family/relationships", json={
        "from_member_id": "sai", "to_member_id": "sai",
        "label": "self"}).status_code == 422
    assert client.post("/family/members", json={
        "name": "X", "relation": "cousin",
        "language_code": "xx-IN"}).status_code == 422


def test_seed_relationships_cover_the_family():
    rels = client.get("/family/relationships").json()["relationships"]
    labels = {r["label"] for r in rels}
    assert {"grandchild–grandparent", "siblings", "cousin–cousin",
            "nephew–uncle", "guardian of"} <= labels


# --- Circles: optional, independent visibility --------------------------

def test_circles_are_optional_with_independent_visibility():
    circles = client.get("/family/circles").json()["circles"]
    assert circles and all(c["optional"] for c in circles)
    # A non-member cannot even see a members-only circle exists...
    sai_circles = client.get(
        "/family/circles", params={"viewer_id": "amma"}
    ).json()["circles"]
    assert "cousins-corner" not in {c["id"] for c in sai_circles}
    assert client.get(
        "/family/circles/cousins-corner",
        params={"viewer_id": "amma"}).status_code == 404
    # ...but may see that a family-visible circle exists (metadata
    # only, never its items).
    cousin_view = client.get(
        "/family/circles/sunday-together",
        params={"viewer_id": "cousin-meera"})
    assert cousin_view.status_code == 200
    assert cousin_view.json()["items"] == []
    # A circle member sees that circle's items.
    member_view = client.get(
        "/family/circles/cousins-corner",
        params={"viewer_id": "sai"}).json()
    assert {i["id"] for i in member_view["items"]} == {
        "item-cousins-photo-plan"}


def test_create_circle_and_add_member():
    created = client.post("/family/circles", json={
        "name": "Book Circle", "purpose": "Swap book notes.",
        "created_by": "cousin-meera", "member_ids": ["sister"]})
    assert created.status_code == 201
    circle = created.json()
    assert circle["optional"] is True
    assert circle["visibility"] == "members_only"
    added = client.post(
        f"/family/circles/{circle['id']}/members",
        json={"member_id": "sai", "added_by": "sister"})
    assert added.status_code == 200
    assert "sai" in added.json()["member_ids"]
    # A non-member cannot add people to someone else's circle.
    assert client.post(
        f"/family/circles/{circle['id']}/members",
        json={"member_id": "amma", "added_by": "amma"}
    ).status_code == 403
    assert client.post("/family/circles", json={
        "name": "Bad", "purpose": "x", "created_by": "sai",
        "visibility": "public"}).status_code == 422


# --- Items: personal vs shared, private never visible -------------------

def test_private_items_never_visible_to_others_or_circles():
    # Sister's private draft is invisible to Sai, to grandparents,
    # and inside every circle Sai belongs to.
    for viewer in ("sai", "thatha", "cousin-ananya", "amma"):
        assert "item-sister-private-draft" not in {
            i["id"] for i in items_for(viewer)}
        assert client.get(
            "/family/items/item-sister-private-draft",
            params={"viewer_id": viewer}).status_code == 404
    # The owner still sees their own private item.
    assert client.get(
        "/family/items/item-sister-private-draft",
        params={"viewer_id": "sister"}).status_code == 200
    # A private item cannot be created with recipients or a circle.
    assert client.post("/family/items", json={
        "owner_id": "sai", "kind": "journal", "title": "Mine",
        "visibility_scope": "private",
        "approved_recipient_ids": ["sister"]}).status_code == 422
    assert client.post("/family/items", json={
        "owner_id": "sai", "kind": "journal", "title": "Mine",
        "visibility_scope": "private",
        "circle_id": "cousins-corner"}).status_code == 422


def test_shared_item_carries_owner_recipients_scope_purpose():
    created = client.post("/family/items", json={
        "owner_id": "sai", "kind": "voice_message",
        "title": "A hello for Thatha (example)",
        "body": "Namaskaram Thatha.",
        "visibility_scope": "members",
        "approved_recipient_ids": ["thatha"],
        "purpose": "Say hello in my own voice."})
    assert created.status_code == 201
    item = created.json()
    assert item["owner_id"] == "sai"
    assert item["approved_recipient_ids"] == ["thatha"]
    assert item["visibility_scope"] == "members"
    assert item["purpose"] == "Say hello in my own voice."
    assert item["revoked"] is False
    # Approved recipient sees it; everyone else does not.
    assert item["id"] in {i["id"] for i in items_for("thatha")}
    assert item["id"] not in {i["id"] for i in items_for("amma")}
    assert client.get(f"/family/items/{item['id']}",
                      params={"viewer_id": "amma"}
                      ).status_code == 404
    assert_no_ranking_keys(item)


def test_sharing_requires_purpose_and_approved_recipients():
    base = {"owner_id": "sai", "kind": "story", "title": "T"}
    assert client.post("/family/items", json={
        **base, "visibility_scope": "members",
        "approved_recipient_ids": ["amma"]}).status_code == 422
    assert client.post("/family/items", json={
        **base, "visibility_scope": "members",
        "purpose": "For Amma."}).status_code == 422
    assert client.post("/family/items", json={
        **base, "visibility_scope": "everyone",
        "purpose": "x"}).status_code == 422
    assert client.post("/family/items", json={
        **base, "owner_id": "ghost",
        "visibility_scope": "private"}).status_code == 404


def test_circle_scope_is_independent_of_other_circles_and_family():
    # Cousins-corner item: visible inside that circle only.
    assert "item-cousins-photo-plan" in {
        i["id"] for i in items_for("cousin-arjun")}
    for outsider in ("amma", "thatha", "uncle-ravi"):
        assert "item-cousins-photo-plan" not in {
            i["id"] for i in items_for(outsider)}
    # Sharing into a circle you do not belong to is refused.
    assert client.post("/family/items", json={
        "owner_id": "amma", "kind": "photo", "title": "P",
        "visibility_scope": "circle", "circle_id": "cousins-corner",
        "purpose": "For the cousins."}).status_code == 403
    # Approved recipients must belong to the circle.
    assert client.post("/family/items", json={
        "owner_id": "sai", "kind": "photo", "title": "P",
        "visibility_scope": "circle", "circle_id": "cousins-corner",
        "approved_recipient_ids": ["amma"],
        "purpose": "For the cousins."}).status_code == 422
    # Family scope reaches the whole directory.
    assert "item-amma-recipe" in {
        i["id"] for i in items_for("guardian-padma")}


def test_personal_and_shared_contexts_are_separated():
    context = client.get("/family/context/sai").json()
    personal_ids = {i["id"] for i in
                    context["personal_context"]["private_items"]}
    assert personal_ids == {"item-sai-private-journal"}
    shared_ids = {i["id"] for i in
                  context["shared_context"]["items_shared_with_me"]}
    assert "item-thatha-radio-story" in shared_ids
    assert "item-uncle-tradition" in shared_ids
    # No one else's private item appears in either context, and
    # Sai's own private item is not in the shared context.
    everything = str(context)
    assert "item-sister-private-draft" not in everything
    assert "item-sai-private-journal" not in str(
        context["shared_context"])
    assert {c["id"] for c in context["shared_context"]["my_circles"]} \
        == {"cousins-corner", "stories-with-grandparents",
            "sunday-together"}
    # Same separation through the items context filter.
    assert {i["id"] for i in items_for("sai", "personal")} == \
        personal_ids
    shared = items_for("sai", "shared")
    assert all(i["visibility_scope"] != "private" for i in shared)
    assert client.get("/family/items", params={
        "viewer_id": "sai", "context": "everything"}
    ).status_code == 422
    assert client.get("/family/context/ghost").status_code == 404
    assert_no_ranking_keys(context)


# --- Revocation & explicit sharing ---------------------------------------

def test_revoke_for_everyone_and_for_one_recipient():
    created = client.post("/family/items", json={
        "owner_id": "sai", "kind": "memory", "title": "Shared",
        "visibility_scope": "members",
        "approved_recipient_ids": ["sister", "cousin-arjun"],
        "purpose": "A memory for both of you."}).json()
    # Revoking one recipient leaves the other untouched.
    revoked_one = client.post(
        f"/family/items/{created['id']}/revoke",
        json={"owner_id": "sai", "recipient_id": "cousin-arjun"})
    assert revoked_one.status_code == 200
    assert created["id"] not in {i["id"] for i in items_for(
        "cousin-arjun")}
    assert created["id"] in {i["id"] for i in items_for("sister")}
    # Revoking everyone removes it for all recipients immediately;
    # the owner keeps their own item, marked revoked.
    revoked_all = client.post(
        f"/family/items/{created['id']}/revoke",
        json={"owner_id": "sai"})
    assert revoked_all.json()["revoked"] is True
    assert revoked_all.json()["revoked_at"]
    assert created["id"] not in {i["id"] for i in items_for("sister")}
    assert client.get(f"/family/items/{created['id']}",
                      params={"viewer_id": "sister"}
                      ).status_code == 404
    assert client.get(f"/family/items/{created['id']}",
                      params={"viewer_id": "sai"}).status_code == 200
    # Only the owner can revoke; the seeded revoked item stays hidden.
    assert client.post(
        f"/family/items/{created['id']}/revoke",
        json={"owner_id": "sister"}).status_code == 403
    assert "item-revoked-example" not in {
        i["id"] for i in items_for("cousin-arjun")}


def test_only_owner_explicit_share_moves_private_item():
    # Until Sai shares it, his journal is his alone (checked above).
    # His explicit share action — and only that — makes it visible.
    shared = client.post(
        "/family/items/item-sai-private-journal/share", json={
            "owner_id": "sai", "visibility_scope": "members",
            "approved_recipient_ids": ["sister"],
            "purpose": "I choose to share this page with my sister."})
    assert shared.status_code == 200
    assert "item-sai-private-journal" in {
        i["id"] for i in items_for("sister")}
    assert "item-sai-private-journal" not in {
        i["id"] for i in items_for("amma")}
    # Someone else cannot share Sai's item for him.
    assert client.post(
        "/family/items/item-sister-private-draft/share", json={
            "owner_id": "sai", "visibility_scope": "family",
            "purpose": "Not mine to share."}).status_code == 403


# --- Seven capabilities ---------------------------------------------------

def test_seven_capabilities_with_member_and_circle_scoping():
    body = client.get("/family/capabilities").json()
    capabilities = body["capabilities"]
    assert len(capabilities) == 7
    assert {c["id"] for c in capabilities} == {
        "one_question", "unspoken", "daily_checkin", "time_capsule",
        "same_moment", "family_missions", "generations_connect"}
    for capability in capabilities:
        assert capability["scopes"]
        assert set(capability["scopes"]) <= {
            "private", "members", "circle", "family"}
        assert capability["member_scoping"][
            "owner_can_revoke_any_time"] is True
        assert capability["circle_scoping"][
            "independent_visibility"] is True
        assert capability["circle_scoping"][
            "circle_membership_is_optional"] is True
        assert capability["user_choice_required"] is True
        assert capability["default_visibility"] in capability["scopes"]
    # Unspoken words stay member-to-member / private, never circle.
    unspoken = next(c for c in capabilities if c["id"] == "unspoken")
    assert "circle" not in unspoken["scopes"]
    assert "family" not in unspoken["scopes"]
    assert_no_ranking_keys(body)


# --- Companion suggestions -------------------------------------------------

def test_companion_suggestions_are_relationship_aware_and_gentle():
    body = client.get(
        "/family/companion/suggestions",
        params={"member_id": "sai"}).json()
    suggestions = body["suggestions"]
    kinds = {s["kind"] for s in suggestions}
    assert kinds == {
        "cousin_cousin", "siblings_childhood",
        "grandchild_grandparent_story", "uncle_tradition",
        "multi_city_activity"}
    by_kind = {s["kind"]: s for s in suggestions}
    # Cousin suggestion names all three cousins as equals.
    assert set(by_kind["cousin_cousin"]["member_ids"]) == {
        "cousin-ananya", "cousin-arjun", "cousin-meera"}
    assert by_kind["siblings_childhood"]["member_ids"] == ["sister"]
    assert set(by_kind["grandchild_grandparent_story"]
               ["member_ids"]) == {"thatha", "ammamma"}
    assert by_kind["uncle_tradition"]["member_ids"] == ["uncle-ravi"]
    assert len(by_kind["multi_city_activity"]["cities"]) >= 4
    for suggestion in suggestions:
        assert suggestion["optional"] is True
        assert "skipping is completely fine" in \
            suggestion["choice_note"]
        assert suggestion["capability_id"]
        assert suggestion["scope_options"]
        text = (suggestion["title"] + suggestion["invitation"]).lower()
        assert not any(word in text for word in GUILT_WORDS), text
    assert body["equal_importance"] is True
    assert "no importance" in body["order_note"]
    assert_no_ranking_keys(body)


def test_companion_suggestions_for_other_members():
    cousin = client.get(
        "/family/companion/suggestions",
        params={"member_id": "cousin-ananya"}).json()
    assert "cousin_cousin" in {s["kind"] for s in cousin["suggestions"]}
    assert_no_ranking_keys(cousin)
    assert client.get(
        "/family/companion/suggestions",
        params={"member_id": "ghost"}).status_code == 404
    # Default viewer is Sai.
    default = client.get("/family/companion/suggestions").json()
    assert default["for_member_id"] == "sai"


def test_family_endpoints_need_no_key_and_leak_no_secrets():
    for path in ("/family", "/family/members", "/family/circles",
                 "/family/capabilities",
                 "/family/companion/suggestions"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "SARVAM_API_KEY" not in r.text
        assert "api_key" not in r.text
