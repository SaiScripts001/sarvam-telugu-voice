from tests.test_family_ai import fam  # noqa: F401  (fixture reuse)

def test_memory_delete_revoke_collections_isolation(fam):
    c, sai, ah, amma, bh, anna, ch = fam
    msg = c.get("/family-ai/search", params={"q":"biryani"}, headers=ah).json()["results"][0]
    # Anna (not sender/recipient) cannot save it
    assert c.post("/family-ai/memories", headers=ch, json={"message_id":msg["message_id"]}).status_code == 404
    mem = c.post("/family-ai/memories", headers=ah, json={"message_id":msg["message_id"],"title":"Biryani Sunday"}).json()
    assert mem["is_owner"] and mem["source"]["message_id"] == msg["message_id"]
    # private: Anna cannot see; share -> sees; revoke -> gone
    assert c.get("/family-ai/memories", headers=ch).json()["memories"] == []
    c.post(f"/family-ai/memories/{mem['id']}/share", headers=ah, json={"member_id":anna["member"]["id"]})
    assert len(c.get("/family-ai/memories", headers=ch).json()["memories"]) == 1
    # non-owner cannot delete/revoke
    assert c.delete(f"/family-ai/memories/{mem['id']}", headers=ch).status_code == 403
    assert c.post(f"/family-ai/memories/{mem['id']}/revoke", headers=ch, json={}).status_code == 403
    c.post(f"/family-ai/memories/{mem['id']}/revoke", headers=ah, json={"member_id":anna["member"]["id"]})
    assert c.get("/family-ai/memories", headers=ch).json()["memories"] == []
    # collections
    col = c.post("/family-ai/collections", headers=ah, json={"name":"Home food"}).json()
    c.post(f"/family-ai/collections/{col['id']}/memories", headers=ah, json={"memory_id":mem["id"]})
    cols = c.get("/family-ai/collections", headers=ah).json()["collections"]
    assert cols[0]["memories"][0]["title"] == "Biryani Sunday"
    assert c.delete(f"/family-ai/collections/{col['id']}", headers=ch).status_code == 403
    # owner delete -> excluded from search, ask, digest immediately
    assert c.delete(f"/family-ai/memories/{mem['id']}", headers=ah).status_code == 200
    assert c.get("/family-ai/memories", headers=ah).json()["memories"] == []
    assert c.get("/family-ai/search", params={"q":"biryani"}, headers=ah).json()["results"] == []
    d = c.post("/family-ai/digest/preview", headers=ah, json={}).json()
    assert all(s["message_id"] != msg["message_id"] for s in d["sources"])
    # cross-family: new family sees nothing
    other = c.post("/p0/families", json={"family_name":"X","name":"Out"}).json()
    oh = {"Authorization":"Bearer "+other["token"]}
    assert c.get("/family-ai/memories", headers=oh).json()["memories"] == []
    assert c.delete(f"/family-ai/memories/{mem['id']}", headers=oh).status_code == 404
