import heapq
import math

import pytest

from app.graph import GraphMismatch, RoadGraph, metres


def brute_force(graph: RoadGraph, src: int) -> dict[int, int]:
    dist = {src: 0}
    queue = [(0, src)]
    while queue:
        d, a = heapq.heappop(queue)
        if d > dist[a]:
            continue
        for b, m, _ in graph.out[a]:
            if d + m < dist.get(b, math.inf):
                dist[b] = d + m
                heapq.heappush(queue, (d + m, b))
    return dist


def test_fixture_is_strongly_connected(small_graph):
    assert 100 < len(small_graph.nodes) < 1000
    for src in (0, len(small_graph.nodes) // 2):
        assert len(brute_force(small_graph, src)) == len(small_graph.nodes)


def test_nearest_matches_linear_scan(small_graph):
    s, w, n, e = small_graph.bbox
    for k in range(25):
        lat = s + (n - s) * ((k * 7) % 25) / 25
        lon = w + (e - w) * ((k * 11) % 25) / 25
        node, d = small_graph.nearest(lat, lon)
        expected = min(range(len(small_graph.nodes)), key=lambda i: (metres(lat, lon, *small_graph.nodes[i]), i))
        assert node == expected
        assert d == pytest.approx(metres(lat, lon, *small_graph.nodes[expected]))


def test_catchment_matches_unbounded_search_within_cutoff(small_graph):
    for src in (0, 50, 200):
        full = brute_force(small_graph, src)
        for cutoff in (300, 800):
            got = small_graph.catchment(src, cutoff)
            assert got == {n: d for n, d in full.items() if d <= cutoff}


def test_catchment_cutoff_is_inclusive_and_directed(tiny_graph):
    assert tiny_graph.catchment(0, 5000) == {0: 0, 1: 1000, 2: 5000}  # exactly 5,000 m is inside
    assert 2 not in tiny_graph.catchment(0, 4999)
    assert 3 in tiny_graph.catchment(2, 5000)          # one-way C->D
    assert 2 not in tiny_graph.catchment(3, 5000)      # but D cannot reach C


def test_catchment_bands_cover_all_reached_segments(tiny_graph):
    bands = tiny_graph.catchment_bands(0, 5000, 1000)
    assert len(bands) == 5
    assert len(bands[0]) == 4 and len(bands[4]) == 4  # A-B in band 0, B-C (5,000 m) in the last band


def test_locality_and_inside(tiny_graph):
    assert tiny_graph.locality(12.95, 77.601) == "West"
    assert tiny_graph.inside(12.95, 77.6)
    assert not tiny_graph.inside(12.95, 77.75)
    assert not tiny_graph.inside(12.9005, 77.6, inset_m=300)


def test_checksum_mismatch_refuses_to_load(tmp_path):
    path = tmp_path / "graph.json"
    path.write_text('{"bbox":[0,0,1,1],"nodes":[],"edges":[],"places":[]}', encoding="utf-8")
    with pytest.raises(GraphMismatch):
        RoadGraph.load(path, "0" * 64)
