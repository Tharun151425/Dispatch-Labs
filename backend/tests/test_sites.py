import json

import pytest

from app import sites
from app.graph import RoadGraph, metres

from .conftest import GRAPH_DIR, SITES_DIR


@pytest.fixture(scope="module")
def city():
    manifest = json.loads((GRAPH_DIR / "manifest.json").read_text(encoding="utf-8"))
    return RoadGraph.load(GRAPH_DIR / "graph.json", manifest["files"]["graph.json"]["sha256"])


@pytest.fixture(scope="module")
def generator(city):
    return sites.SiteGenerator(city)


def test_same_seed_same_sites(city, generator):
    first = generator.generate(375, 6)
    again = sites.SiteGenerator(city).generate(375, 6)  # fresh generator, same inputs
    assert first == again
    assert [h["id"] for h in first] == ["H01", "H02", "H03", "H04", "H05", "H06"]


def test_different_seed_different_sites(generator):
    assert [h["node_id"] for h in generator.generate(375, 6)] != [h["node_id"] for h in generator.generate(376, 6)]


@pytest.mark.parametrize("seed", [1, 375, 2024, 999_999])
def test_sites_are_spaced_inside_and_follow_profile(city, generator, seed):
    hubs = generator.generate(seed, 10)
    assert len({h["node_id"] for h in hubs}) == 10
    assert len({h["locality"] for h in hubs}) >= 6  # spread across localities
    for i, h in enumerate(hubs):
        assert city.inside(h["lat"], h["lon"], sites.PROFILE["boundary_inset_m"])
        assert [h["lat"], h["lon"]] == city.nodes[h["node_id"]]
        assert 20 <= h["capacity_units"] <= 45
        assert 0 <= h["booked_units"] <= 0.4 * h["capacity_units"] + 0.5
        assert h["free_units"] == h["capacity_units"] - h["booked_units"]
        assert h["dispatch_delay_s"] == sites.dispatch_delay(h["capacity_units"], h["booked_units"], 60, 150)
        for other in hubs[:i]:
            assert metres(h["lat"], h["lon"], other["lat"], other["lon"]) >= sites.PROFILE["min_spacing_m"]


def test_dispatch_delay_worked_example():
    # docs/optimization.md: 30 capacity, 12 booked, 60 s base, 150 s sensitivity -> 120 s
    assert sites.dispatch_delay(30, 12, 60, 150) == 120


def test_count_limits(generator):
    with pytest.raises(ValueError):
        generator.generate(1, 0)
    with pytest.raises(ValueError):
        generator.generate(1, 11)


def test_example_import_excludes_outside_city_and_unsourced_rows(city):
    rows = json.loads((SITES_DIR / "example-teaching-sites.json").read_text(encoding="utf-8"))
    hubs, rejected = sites.import_sites(city, rows)
    reasons = {r["name"]: r["reason"] for r in rejected}
    assert reasons == {
        "Example warehouse · Whitefield (outside study area)": "outside_study_area",
        "Example row without a source": "missing_source_url",
    }
    assert len(hubs) == 5
    labels = {h["name"]: h["source"] for h in hubs}
    assert labels["Example depot · Richmond Road"] == "published"   # verified warehouse
    assert labels["Example storefront · Frazer Town"] == "proxy"     # storefront stays a proxy
    for h in hubs:
        assert h["snap_m"] <= 300 and h["provenance"]["source_url"].startswith("https://")


def test_import_edge_cases(tiny_graph):
    base = {"role": "warehouse", "publisher": "P", "source_url": "https://example.org/a", "source_date": "2026-01-02"}
    rows = [
        {**base, "name": "ok", "lat": 12.95, "lon": 77.6001},
        {**base, "name": "dup", "lat": 12.95, "lon": 77.6002},
        {**base, "name": "far", "lat": 12.97, "lon": 77.62},
        {**base, "name": "http", "lat": 12.95, "lon": 77.646, "source_url": "http://example.org"},
        {**base, "name": "date", "lat": 12.95, "lon": 77.646, "source_date": "01/02/2026"},
        {**base, "name": "role", "lat": 12.95, "lon": 77.646, "role": "castle"},
        {**base, "name": "nan", "lat": "abc", "lon": 77.6},
        "not a row",
    ]
    hubs, rejected = sites.import_sites(tiny_graph, rows)
    assert [h["name"] for h in hubs] == ["ok"]
    assert [r["reason"] for r in rejected] == ["duplicate_site", "far_from_road", "source_url_not_https",
                                               "invalid_source_date", "unknown_role", "invalid_coordinates",
                                               "not_an_object"]
    with pytest.raises(ValueError):
        sites.import_sites(tiny_graph, {"not": "a list"})


def test_missing_source_directory_lists_nothing(tmp_path):
    catalog = sites.SourceCatalog(tmp_path / "absent")
    assert catalog.list() == []
    with pytest.raises(FileNotFoundError):
        catalog.load("example-teaching-sites")
