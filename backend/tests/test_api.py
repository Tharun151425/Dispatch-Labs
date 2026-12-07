import json
import shutil

import pytest

from app.graph import GraphMismatch
from app.main import Settings, create_app

from .conftest import GRAPH_DIR, make_client

RANDOM = {"mode": "random", "seed": 375, "count": 6}


def test_health_reports_pinned_versions(client):
    body = client.get("/api/health").json()
    manifest = json.loads((GRAPH_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert body["versions"]["graph_sha256"] == manifest["files"]["graph.json"]["sha256"]
    assert body["versions"]["boundary"] == "central-teaching-extent-v1"
    assert "OpenStreetMap" in body["attribution"]


def test_map_layers_are_gzipped_and_cacheable(client):
    r = client.get("/api/map/basemap")
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    data = r.json()
    assert set(data["roads"]) == {"minor", "tertiary", "secondary", "primary", "major"}
    assert data["boundary"]["geometry"]["type"] == "Polygon"
    again = client.get("/api/map/basemap", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    assert client.get("/api/map/nope").status_code == 404


def test_same_seed_twice_gives_identical_scenarios(client):
    a = client.post("/api/scenarios", json={"hubs": RANDOM})
    b = client.post("/api/scenarios", json={"hubs": RANDOM})
    assert a.status_code == b.status_code == 201
    a, b = a.json(), b.json()
    assert a["scenario_id"] != b["scenario_id"]
    assert a["hubs"] == b["hubs"]
    assert a["versions"] == b["versions"] and a["source"] == b["source"]
    assert a["source"]["streams"] == {"location": "sites-v1:location:375", "profile": "sites-v1:profile:375"}


def test_revisions_conflicts_and_replay(client):
    s = client.post("/api/scenarios", json={"hubs": RANDOM}).json()
    sid = s["scenario_id"]
    r2 = client.post(f"/api/scenarios/{sid}/hubs", json={"expected_revision": 1, "mode": "random", "seed": 9, "count": 4})
    assert r2.status_code == 200 and r2.json()["revision"] == 2 and len(r2.json()["hubs"]) == 4
    stale = client.post(f"/api/scenarios/{sid}/hubs", json={"expected_revision": 1, **RANDOM})
    assert stale.status_code == 409 and stale.json()["detail"]["latest_revision"] == 2
    old = client.get(f"/api/scenarios/{sid}", params={"revision": 1}).json()
    assert old["hubs"] == s["hubs"] and old["latest_revision"] == 2
    revs = client.get(f"/api/scenarios/{sid}/revisions").json()["revisions"]
    assert [r["revision"] for r in revs] == [2, 1]
    assert client.get(f"/api/scenarios/{sid}", params={"revision": 7}).status_code == 404


def test_idempotency_key_applies_once(client):
    sid = client.post("/api/scenarios", json={"hubs": RANDOM}).json()["scenario_id"]
    body = {"expected_revision": 1, "capacity_units": 30, "booked_units": 12}
    headers = {"Idempotency-Key": "edit-h01-once"}
    first = client.patch(f"/api/scenarios/{sid}/hubs/H01", json=body, headers=headers)
    retry = client.patch(f"/api/scenarios/{sid}/hubs/H01", json=body, headers=headers)
    assert first.status_code == retry.status_code == 200
    assert first.json()["revision"] == retry.json()["revision"] == 2
    hub = first.json()["hubs"][0]
    assert (hub["free_units"], hub["activity_ratio"], hub["dispatch_delay_s"]) == (18, 0.4, 120)
    assert client.get(f"/api/scenarios/{sid}").json()["revision"] == 2


def test_edit_validation(client):
    sid = client.post("/api/scenarios", json={"hubs": RANDOM}).json()["scenario_id"]
    bad = client.patch(f"/api/scenarios/{sid}/hubs/H01", json={"expected_revision": 1, "capacity_units": 10, "booked_units": 11})
    assert bad.status_code == 422
    missing = client.patch(f"/api/scenarios/{sid}/hubs/H99", json={"expected_revision": 1, "capacity_units": 10, "booked_units": 1})
    assert missing.status_code == 404


def test_curated_source_import(client):
    listed = client.get("/api/sources").json()
    assert listed["directory_present"] and listed["sources"][0]["name"] == "example-teaching-sites"
    s = client.post("/api/scenarios", json={"hubs": {"mode": "curated", "source_name": "example-teaching-sites"}})
    assert s.status_code == 201
    body = s.json()
    assert len(body["hubs"]) == 5
    assert {r["reason"] for r in body["source"]["rejected"]} == {"outside_study_area", "missing_source_url"}
    assert body["source"]["sha256"] == listed["sources"][0]["sha256"]


def test_upload_with_no_valid_rows(client):
    r = client.post("/api/scenarios", json={"hubs": {"mode": "upload", "rows": [{"name": "x", "lat": 12.97, "lon": 77.75}]}})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_valid_sites"


def test_missing_sources_directory_keeps_synthetic_generation(tmp_path):
    c = make_client(tmp_path, sites_dir=tmp_path / "no-such-dir")
    assert c.get("/api/sources").json() == {"directory_present": False, "sources": []}
    assert c.post("/api/scenarios", json={"hubs": RANDOM}).status_code == 201
    r = c.post("/api/scenarios", json={"hubs": {"mode": "curated", "source_name": "example-teaching-sites"}})
    assert r.status_code == 404


def test_catchment_endpoint(client):
    s = client.post("/api/scenarios", json={"hubs": RANDOM}).json()
    r = client.get(f"/api/scenarios/{s['scenario_id']}/hubs/H01/catchment")
    assert r.status_code == 200
    body = r.json()
    assert body["cutoff_m"] == 5000 and len(body["bands"]) == 5
    assert body["nodes_reached"] > 1000 and all(len(b) % 4 == 0 for b in body["bands"])


def test_startup_refuses_mismatched_graph(tmp_path):
    graph_dir = tmp_path / "graph"
    shutil.copytree(GRAPH_DIR, graph_dir)
    with (graph_dir / "graph.json").open("ab") as f:
        f.write(b" ")
    with pytest.raises(GraphMismatch):
        create_app(Settings(graph_dir=graph_dir, db_path=":memory:", frontend_dir=None))
