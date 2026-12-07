"""Prepare the pinned Bengaluru road graph, display layers and manifest.

Default: reuse the attributed OSM-derived snapshot packaged with the prototype.

    python -m tools.prepare_graph --from-json ../parcel-atlas/dist/graph.json \
        --context ../parcel-atlas/dist/context.json

Rebuild from an OSM extract (needs `pip install osmium==4.2.0`):

    python -m tools.prepare_graph --from-pbf karnataka.osm.pbf

Add --fixture to also write the small road fixture used by the tests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
OUT = ROOT / "data" / "graph"
FIXTURE = ROOT / "tests" / "fixtures" / "small-graph.json"

BOUNDARY_VERSION = "central-teaching-extent-v1"
BOUNDARY_NAME = "Central Bengaluru teaching extent"
# Fixture: about 1.3 km x 1.6 km around MG Road and Shanthala Nagar.
FIXTURE_BOX = (12.966, 77.600, 12.978, 77.615)

DISPLAY = {
    "motorway": "major", "motorway_link": "major", "trunk": "major", "trunk_link": "major",
    "primary": "primary", "primary_link": "primary",
    "secondary": "secondary", "secondary_link": "secondary",
    "tertiary": "tertiary", "tertiary_link": "tertiary",
}
ORDER = ["minor", "tertiary", "secondary", "primary", "major"]


def compact(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def fix_text(value):
    """Repair UTF-8 text that an earlier tool decoded as cp1252 (e.g. 'Â©')."""
    if isinstance(value, str) and "Â" in value:
        try:
            return value.encode("cp1252").decode("utf-8")
        except UnicodeError:
            return value
    return value


def chains(graph) -> dict[str, list[list[list[float]]]]:
    """Merge undirected road segments into display polylines grouped by class."""
    nodes = graph["nodes"]
    segs: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for a, b, _m, road, *_ in graph["edges"]:
        segs[DISPLAY.get(road, "minor")].add((min(a, b), max(a, b)))
    result = {}
    for cls in ORDER:
        adj: dict[int, list[int]] = defaultdict(list)
        for a, b in sorted(segs.get(cls, ())):
            adj[a].append(b)
            adj[b].append(a)
        used: set[tuple[int, int]] = set()
        lines = []

        def walk(start: int, nxt: int) -> list[int]:
            line = [start]
            prev, cur = start, nxt
            used.add((min(prev, cur), max(prev, cur)))
            while True:
                line.append(cur)
                if len(adj[cur]) != 2:
                    break
                step = adj[cur][0] if adj[cur][1] == prev else adj[cur][1]
                key = (min(cur, step), max(cur, step))
                if key in used:
                    break
                used.add(key)
                prev, cur = cur, step
            return line

        ends = sorted(n for n, nb in adj.items() if len(nb) != 2)
        for n in ends:
            for m in adj[n]:
                if (min(n, m), max(n, m)) not in used:
                    lines.append(walk(n, m))
        for n in sorted(adj):  # closed loops with no endpoint
            for m in adj[n]:
                if (min(n, m), max(n, m)) not in used:
                    lines.append(walk(n, m))
        result[cls] = [[[round(nodes[i][0], 5), round(nodes[i][1], 5)] for i in line] for line in lines]
    return result


def boundary_geojson(bbox) -> dict:
    s, w, n, e = bbox
    return {
        "type": "Feature",
        "properties": {"name": BOUNDARY_NAME, "version": BOUNDARY_VERSION,
                       "source": "Pinned teaching rectangle used to clip the OSM road extract"},
        "geometry": {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]},
    }


def largest_scc(nodes, edges):
    import networkx as nx

    g = nx.DiGraph()
    for a, b, m, road, *_ in edges:
        g.add_edge(a, b, length=m, road=road)
    keep = sorted(max(nx.strongly_connected_components(g), key=len))
    idx = {n: i for i, n in enumerate(keep)}
    new_edges = sorted([idx[a], idx[b], d["length"], d["road"]]
                       for a, b, d in g.subgraph(keep).edges(data=True))
    return [nodes[n] for n in keep], new_edges


def make_fixture(graph) -> dict:
    s, w, n, e = FIXTURE_BOX
    nodes = graph["nodes"]
    inside = {i for i, (lat, lon) in enumerate(nodes) if s <= lat <= n and w <= lon <= e}
    edges = [ed for ed in graph["edges"] if ed[0] in inside and ed[1] in inside]
    fnodes, fedges = largest_scc(nodes, edges)
    return {"bbox": list(FIXTURE_BOX), "nodes": fnodes, "edges": fedges, "places": graph["places"],
            "areas": [], "source": graph["source"], "license": graph["license"],
            "notes": "Test fixture clipped from the pinned Bengaluru graph; largest strongly connected component."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--from-json", type=Path, default=REPO / "parcel-atlas" / "dist" / "graph.json")
    src.add_argument("--from-pbf", type=Path)
    parser.add_argument("--context", type=Path, default=REPO / "parcel-atlas" / "dist" / "context.json")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()

    if args.from_pbf:
        built = args.out / "_built-graph.json"
        builder = REPO / "parcel-atlas" / "tools" / "build_graph.py"
        subprocess.run([sys.executable, str(builder), str(args.from_pbf), str(built)], check=True)
        source_path = built
    else:
        source_path = args.from_json
    graph = load_json(source_path)
    for key in ("source", "notes"):
        graph[key] = fix_text(graph.get(key))
    for key in ("bbox", "nodes", "edges", "places"):
        if key not in graph:
            raise SystemExit(f"{source_path} is missing '{key}'")

    args.out.mkdir(parents=True, exist_ok=True)
    graph_bytes = compact(graph)
    basemap = {"bbox": graph["bbox"], "roads": chains(graph), "areas": graph.get("areas", []),
               "places": graph["places"], "boundary": boundary_geojson(graph["bbox"])}
    basemap_bytes = compact(basemap)
    context_bytes = compact(load_json(args.context)) if args.context and args.context.exists() else compact(
        {"bbox": graph["bbox"], "areas": [], "lines": []})

    files = {"graph.json": graph_bytes, "basemap.json": basemap_bytes, "context.json": context_bytes}
    for name, data in files.items():
        (args.out / name).write_bytes(data)
    reverse = {(a, b) for a, b, *_ in graph["edges"]}
    manifest = {
        "graph_version": "bengaluru-central-" + sha256(graph_bytes)[:12],
        "boundary_version": BOUNDARY_VERSION,
        "boundary": {"name": BOUNDARY_NAME, "bbox": graph["bbox"]},
        "prepared_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "input": {"path": source_path.name, "osm_snapshot": graph.get("snapshot"),
                  "osm_source_url": graph.get("sourceUrl"), "osm_source_sha256": graph.get("sourceSHA256")},
        "attribution": graph["source"], "license": graph["license"], "license_url": graph.get("licenseUrl"),
        "counts": {"nodes": len(graph["nodes"]), "directed_edges": len(graph["edges"]),
                   "one_way_edges": sum((b, a) not in reverse for a, b, *_ in graph["edges"]),
                   "areas": len(graph.get("areas", [])), "places": len(graph["places"]),
                   "display_polylines": {k: len(v) for k, v in basemap["roads"].items()}},
        "files": {name: {"sha256": sha256(data), "bytes": len(data)} for name, data in files.items()},
        "notes": graph.get("notes"),
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"graph {manifest['counts']['nodes']:,} nodes / {manifest['counts']['directed_edges']:,} edges; "
          f"sha256 {manifest['files']['graph.json']['sha256']}")
    for name, meta in manifest["files"].items():
        print(f"  {name:13} {meta['bytes']:>10,} bytes")

    if args.fixture:
        fixture = make_fixture(graph)
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_bytes(compact(fixture))
        print(f"fixture {len(fixture['nodes'])} nodes / {len(fixture['edges'])} edges -> {FIXTURE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
