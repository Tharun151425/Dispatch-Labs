"""Hubs placed by clicking the map: snap preview, add, rename, remove."""

ROAD = (12.9719, 77.6412)       # Indiranagar, on a street
OUTSIDE = (12.9698, 77.7500)    # Whitefield, outside the study area


def blank(client) -> dict:
    r = client.post("/api/scenarios", json={"hubs": {"mode": "empty"}})
    assert r.status_code == 201
    body = r.json()
    assert body["hubs"] == [] and body["source"]["kind"] == "manual"
    return body


def add(client, sid, rev, lat, lon, **extra):
    return client.post(f"/api/scenarios/{sid}/hubs/manual",
                       json={"expected_revision": rev, "lat": lat, "lon": lon, **extra})


def test_snap_preview(client):
    ok = client.post("/api/snap", json={"lat": ROAD[0], "lon": ROAD[1]}).json()
    assert ok["ok"] and ok["snap_m"] < 60 and ok["locality"] == "Indiranagar"
    out = client.post("/api/snap", json={"lat": OUTSIDE[0], "lon": OUTSIDE[1]}).json()
    assert out == {"ok": False, "reason": "outside_study_area", "message": "Outside the central Bengaluru study area"}


def test_add_rename_and_remove(client):
    s = blank(client)
    sid = s["scenario_id"]
    r = add(client, sid, 1, *ROAD, name="  Indiranagar depot ", capacity_units=30, booked_units=12)
    assert r.status_code == 200
    body = r.json()
    hub = body["hubs"][0]
    assert body["revision"] == 2 and body["op"] == "add:manual"
    assert hub["id"] == "H01" and hub["name"] == "Indiranagar depot" and hub["source"] == "manual"
    assert (hub["free_units"], hub["dispatch_delay_s"]) == (18, 120)
    assert hub["provenance"]["placed_at"] == {"lat": ROAD[0], "lon": ROAD[1]}

    # Same road node again is refused, and the preview says so.
    dup = add(client, sid, 2, hub["lat"], hub["lon"])
    assert dup.status_code == 422 and dup.json()["detail"]["code"] == "duplicate_site"
    pre = client.post("/api/snap", json={"lat": hub["lat"], "lon": hub["lon"], "scenario_id": sid}).json()
    assert pre["reason"] == "duplicate_site"

    second = add(client, sid, 2, 12.9352, 77.6245).json()  # Koramangala
    assert [h["id"] for h in second["hubs"]] == ["H01", "H02"]

    renamed = client.patch(f"/api/scenarios/{sid}/hubs/H02",
                           json={"expected_revision": 3, "capacity_units": 40, "booked_units": 0, "name": "Kora hub"})
    assert renamed.json()["hubs"][1]["name"] == "Kora hub"

    gone = client.delete(f"/api/scenarios/{sid}/hubs/H01", params={"expected_revision": 4})
    assert gone.status_code == 200 and [h["id"] for h in gone.json()["hubs"]] == ["H02"]
    assert gone.json()["op"] == "remove:H01"
    # IDs stay stable: the next hub continues the numbering.
    third = add(client, sid, 5, *ROAD).json()
    assert [h["id"] for h in third["hubs"]] == ["H02", "H03"]
    assert client.delete(f"/api/scenarios/{sid}/hubs/H99", params={"expected_revision": 6}).status_code == 404


def test_restore_brings_back_an_earlier_revision(client):
    sid = client.post("/api/scenarios", json={"hubs": {"mode": "random", "seed": 375, "count": 6}}).json()["scenario_id"]
    original = client.get(f"/api/scenarios/{sid}").json()["hubs"]
    client.delete(f"/api/scenarios/{sid}/hubs/H03", params={"expected_revision": 1})
    r = client.post(f"/api/scenarios/{sid}/restore", json={"expected_revision": 2, "revision": 1})
    assert r.status_code == 200
    assert r.json()["revision"] == 3 and r.json()["op"] == "restore:r1" and r.json()["hubs"] == original
    assert client.post(f"/api/scenarios/{sid}/restore", json={"expected_revision": 3, "revision": 9}).status_code == 404


def test_add_refuses_outside_far_and_stale(client):
    sid = blank(client)["scenario_id"]
    out = add(client, sid, 1, *OUTSIDE)
    assert out.status_code == 422 and out.json()["detail"]["code"] == "outside_study_area"
    stale = add(client, sid, 7, *ROAD)
    assert stale.status_code == 409


def test_far_from_road_is_refused(client):
    # Find a point inside the area that is more than 300 m from any road node (a large park or lake).
    graph = client.app.state.graph
    s, w, n, e = graph.bbox
    far = next(((lat, lon) for lat in [s + i * 0.002 for i in range(1, 44)] for lon in [w + j * 0.002 for j in range(1, 48)]
                if graph.nearest(lat, lon)[1] > 320), None)
    assert far, "expected at least one point more than 300 m from a road"
    sid = blank(client)["scenario_id"]
    r = add(client, sid, 1, *far)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "far_from_road"


def test_hub_limit(client):
    sid = client.post("/api/scenarios", json={"hubs": {"mode": "random", "seed": 11, "count": 10}}).json()["scenario_id"]
    r = add(client, sid, 1, *ROAD)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "site_limit_reached"
