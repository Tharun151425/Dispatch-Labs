"""Scenario list, rename, delete and network coverage."""


def make(client, seed=375, count=3, title=None):
    body = {"hubs": {"mode": "random", "seed": seed, "count": count}}
    if title:
        body["title"] = title
    return client.post("/api/scenarios", json=body).json()["scenario_id"]


def test_list_has_hub_count_and_newest_change_first(client):
    a = make(client, 1, 3)
    b = make(client, 2, 5)
    client.delete(f"/api/scenarios/{a}/hubs/H01", params={"expected_revision": 1})  # a changes last
    rows = client.get("/api/scenarios").json()["scenarios"]
    ids = [r["id"] for r in rows]
    assert ids.index(a) < ids.index(b)
    row = next(r for r in rows if r["id"] == a)
    assert row["hub_count"] == 2 and row["latest_revision"] == 2 and row["updated_at"]


def test_rename(client):
    sid = make(client)
    r = client.patch(f"/api/scenarios/{sid}", json={"title": "  Monday wave  "})
    assert r.status_code == 200 and r.json()["title"] == "Monday wave"
    assert next(s for s in client.get("/api/scenarios").json()["scenarios"] if s["id"] == sid)["title"] == "Monday wave"
    assert client.patch(f"/api/scenarios/{sid}", json={"title": ""}).status_code == 422
    assert client.patch("/api/scenarios/nope", json={"title": "x"}).status_code == 404


def test_delete_removes_everything(client):
    sid = make(client)
    client.patch(f"/api/scenarios/{sid}/hubs/H01", json={"expected_revision": 1, "capacity_units": 30, "booked_units": 3},
                 headers={"Idempotency-Key": "k1"})
    assert client.delete(f"/api/scenarios/{sid}").status_code == 204
    assert client.get(f"/api/scenarios/{sid}").status_code == 404
    assert client.get(f"/api/scenarios/{sid}/revisions").status_code == 404
    assert sid not in [s["id"] for s in client.get("/api/scenarios").json()["scenarios"]]
    store = client.app.state.store
    assert store.db.execute("SELECT COUNT(*) FROM revisions WHERE scenario_id=?", (sid,)).fetchone()[0] == 0
    assert store.db.execute("SELECT COUNT(*) FROM idempotency WHERE scenario_id=?", (sid,)).fetchone()[0] == 0
    assert client.delete(f"/api/scenarios/{sid}").status_code == 404


def test_coverage(client):
    sid = make(client, 375, 6)
    c = client.get(f"/api/scenarios/{sid}/coverage").json()
    assert c["nodes_total"] == 29_445 and 0 < c["nodes_covered"] <= c["nodes_total"]
    assert len(c["per_hub"]) == 6 and sum(h["new"] for h in c["per_hub"]) == c["nodes_covered"]
    blank = client.post("/api/scenarios", json={"hubs": {"mode": "empty"}}).json()["scenario_id"]
    assert client.get(f"/api/scenarios/{blank}/coverage").json()["share"] == 0
