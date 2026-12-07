"""Phase 2 gate: generated and manual orders stay within 5,000 m of directed road driving from a hub."""
import heapq
import math

import pytest

from app.graph import RoadGraph
from app.orders import OrderGenerator

# ---------- exact boundary checks on a hand-made graph ----------


@pytest.fixture(scope="module")
def edge_graph() -> RoadGraph:
    """A=0 hub. B is exactly 5,000 m away, C is 5,001 m away, D sits 15 m from A but its only road is one-way INTO A."""
    return RoadGraph({
        "bbox": [12.90, 77.50, 13.00, 77.70],
        "nodes": [[12.95, 77.60], [12.95, 77.64611], [12.92, 77.60], [12.95013, 77.60004]],
        "edges": [[0, 1, 5000, "primary"], [1, 0, 5000, "primary"],
                  [0, 2, 5001, "primary"], [2, 0, 5001, "primary"],
                  [3, 0, 15, "residential"]],
        "places": [["West", 12.95, 77.60], ["East", 12.95, 77.646]],
    })


HUB = [{"id": "H01", "node_id": 0, "free_units": 10}]


def test_exactly_5000_m_is_in_and_5001_m_is_out(edge_graph):
    gen = OrderGenerator(edge_graph)
    assert gen.reach_of(1, HUB) == {"H01": 5000}
    assert gen.reach_of(2, HUB) == {}
    assert gen.preview(12.95, 77.64611, HUB)["ok"] is True
    p = gen.preview(12.92, 77.60, HUB)
    assert p["ok"] is False and p["reason"] == "not_covered"


def test_close_point_on_disconnected_one_way_road_is_rejected(edge_graph):
    gen = OrderGenerator(edge_graph)
    p = gen.preview(12.95013, 77.60004, HUB)
    assert p["node_id"] == 3 and p["reason"] == "not_covered"


def test_generated_orders_only_use_reachable_nodes(edge_graph):
    gen = OrderGenerator(edge_graph)
    snap = {"hubs": HUB, "orders": []}
    gen.generate(snap, seed=7, count=40)
    assert {o["node_id"] for o in snap["orders"]} <= {0, 1}
    assert all(o["distance_m"] <= 5000 for o in snap["orders"])


def test_no_hubs_and_zero_orders(edge_graph):
    gen = OrderGenerator(edge_graph)
    snap = {"hubs": [], "orders": []}
    gen.generate(snap, seed=1, count=0)
    assert snap["orders"] == []
    with pytest.raises(ValueError, match="no_hubs"):
        gen.generate(snap, seed=1, count=3)
    assert gen.preview(12.95, 77.60, [])["reason"] == "no_hubs"


# ---------- API on the pinned Bengaluru graph ----------


def scenario(client, seed=375, count=6):
    return client.post("/api/scenarios", json={"hubs": {"mode": "random", "seed": seed, "count": count}}).json()


def orders(client, sid, rev, key=None, **body):
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(f"/api/scenarios/{sid}/orders", json={"expected_revision": rev, **body}, headers=headers)


def road_distance(graph, src, dst, cutoff=5000):
    """Independent Dijkstra (no cache) for re-checking the generator."""
    dist, queue = {src: 0}, [(0, src)]
    while queue:
        d, a = heapq.heappop(queue)
        if a == dst:
            return d
        if d > dist[a]:
            continue
        for b, m, _ in graph.out[a]:
            if d + m <= cutoff and d + m < dist.get(b, math.inf):
                dist[b] = d + m
                heapq.heappush(queue, (d + m, b))
    return None


def test_wave_of_30_independently_checked(client):
    s = scenario(client)
    r = orders(client, s["scenario_id"], 1, operation="generate", seed=375, count=30)
    assert r.status_code == 200
    body = r.json()
    assert body["revision"] == 2 and len(body["orders"]) == 30
    assert body["demand"]["requested"] == 30 and body["demand"]["accepted"] == 30 and body["demand"]["next_index"] == 30
    graph = client.app.state.graph
    hubs = {h["id"]: h for h in body["hubs"]}
    for o in body["orders"]:
        assert o["id"].startswith("O") and 1 <= o["units"] <= 3 and 120 <= o["handover_s"] <= 240
        assert graph.inside(o["lat"], o["lon"])
        d = road_distance(graph, hubs[o["generated_from"]]["node_id"], o["node_id"])
        assert d is not None and d <= 5000 and d == o["distance_m"]
        for hid, metres in o["reach"].items():
            assert road_distance(graph, hubs[hid]["node_id"], o["node_id"]) == metres
    # Overlapping catchments: some orders are reachable from more than one hub.
    assert any(len(o["reach"]) > 1 for o in body["orders"])
    assert [o["id"] for o in body["orders"]] == [f"O{k:03}" for k in range(1, 31)]


def test_same_seed_same_wave_and_wave_equals_appends(client):
    a, b = scenario(client), scenario(client)
    wave = orders(client, a["scenario_id"], 1, operation="generate", seed=99, count=5).json()["orders"]
    again = orders(client, b["scenario_id"], 1, operation="generate", seed=99, count=0).json()
    rev = again["revision"]
    for _ in range(5):
        r = orders(client, b["scenario_id"], rev, operation="append").json()
        rev = r["revision"]
    keyset = lambda os: [(o["id"], o["node_id"], o["units"], o["handover_s"], o["address"]) for o in os]
    assert keyset(r["orders"]) == keyset(wave)


def test_append_is_idempotent(client):
    s = scenario(client)
    sid = s["scenario_id"]
    first = orders(client, sid, 1, key="append-1", operation="append").json()
    retry = orders(client, sid, 1, key="append-1", operation="append").json()
    assert first == retry and len(retry["orders"]) == 1
    assert client.get(f"/api/scenarios/{sid}").json()["revision"] == 2
    # A different key with a stale revision is a conflict, not a second order.
    assert orders(client, sid, 1, key="append-2", operation="append").status_code == 409


def test_no_hubs_gives_actionable_message(client):
    blank = client.post("/api/scenarios", json={"hubs": {"mode": "empty"}}).json()
    r = orders(client, blank["scenario_id"], 1, operation="generate", seed=1, count=10)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_hubs" and "hub" in r.json()["detail"]["message"]
    ok = orders(client, blank["scenario_id"], 1, operation="generate", seed=1, count=0)
    assert ok.status_code == 200 and ok.json()["orders"] == []


def test_manual_pin_preview_and_add(client):
    s = scenario(client)
    sid = s["scenario_id"]
    hub = s["hubs"][0]
    p = client.post("/api/snap", json={"lat": hub["lat"] + 0.002, "lon": hub["lon"], "scenario_id": sid, "kind": "order"}).json()
    assert p["ok"] and hub["id"] in p["reach"]
    out = client.post("/api/snap", json={"lat": 12.5, "lon": 77.0, "scenario_id": sid, "kind": "order"}).json()
    assert out["ok"] is False and out["reason"] == "outside_study_area"
    r = orders(client, sid, 1, operation="manual", lat=hub["lat"] + 0.002, lon=hub["lon"], units=2, handover_s=150)
    o = r.json()["orders"][0]
    assert o["source"] == "manual" and o["units"] == 2 and o["handover_s"] == 150 and o["node_id"] == p["node_id"]
    bad = orders(client, sid, 2, operation="manual", lat=12.5, lon=77.0)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "outside_study_area"


def test_remove_hub_drops_only_unreachable_orders(client):
    s = scenario(client)
    sid = s["scenario_id"]
    wave = orders(client, sid, 1, operation="generate", seed=5, count=60).json()["orders"]
    only_h1 = {o["id"] for o in wave if set(o["reach"]) == {"H01"}}
    after = client.delete(f"/api/scenarios/{sid}/hubs/H01", params={"expected_revision": 2}).json()
    kept = {o["id"] for o in after["orders"]}
    assert kept == {o["id"] for o in wave} - only_h1
    assert set(after["dropped_orders"]) == only_h1
    assert all("H01" not in o["reach"] for o in after["orders"])


def test_replace_hubs_starts_new_wave_and_clear_and_remove_order(client):
    s = scenario(client)
    sid = s["scenario_id"]
    orders(client, sid, 1, operation="generate", seed=5, count=8)
    gone = client.delete(f"/api/scenarios/{sid}/orders/O003", params={"expected_revision": 2}).json()
    assert [o["id"] for o in gone["orders"]] == ["O001", "O002", "O004", "O005", "O006", "O007", "O008"]
    nxt = orders(client, sid, 3, operation="append").json()
    assert nxt["orders"][-1]["id"] == "O009"  # IDs are never reused
    cleared = client.delete(f"/api/scenarios/{sid}/orders", params={"expected_revision": 4}).json()
    assert cleared["orders"] == []
    orders(client, sid, 5, operation="generate", seed=5, count=4)
    replaced = client.post(f"/api/scenarios/{sid}/hubs", json={"expected_revision": 6, "mode": "random", "seed": 8, "count": 4}).json()
    assert replaced["orders"] == [] and replaced["demand"]["next_index"] == 0
    revs = client.get(f"/api/scenarios/{sid}/revisions").json()["revisions"]
    by_rev = {r["revision"]: r["order_count"] for r in revs}
    assert [by_rev[n] for n in range(1, 8)] == [0, 8, 7, 8, 0, 4, 0]
