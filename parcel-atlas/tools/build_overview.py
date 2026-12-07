"""Derive a small offline street layer from the same snapshot used for routing."""
import json
from pathlib import Path

DIST = Path(__file__).resolve().parents[1] / "dist"


def overview(graph):
    nodes = graph["nodes"]
    neighbors = {}
    for u, v, _, road in graph["edges"]:
        if road.split("_")[0] not in {"primary", "secondary", "trunk", "motorway", "tertiary"}:
            continue
        neighbors.setdefault(u, set()).add(v)
        neighbors.setdefault(v, set()).add(u)

    # Join degree-two chains so Leaflet only has to draw one path per street section.
    junctions = {u for u, adj in neighbors.items() if len(adj) != 2}
    roads = []
    for u in sorted(junctions) + sorted(neighbors.keys() - junctions):
        while neighbors[u]:
            line = [nodes[u]]
            v = u
            while neighbors[v]:
                w = neighbors[v].pop()
                neighbors[w].remove(v)
                line.append(nodes[w])
                v = w
                if v in junctions:
                    break
            roads.append(line)
    areas = []
    for kind, ring in graph["areas"]:
        # Omit pocket parks and ponds that are subpixel at the overview scale.
        lat, lon = zip(*ring)
        if (max(lat) - min(lat)) * (max(lon) - min(lon)) >= 0.000003:
            areas.append([kind, ring])
    places = [["Bengaluru", 12.972, 77.594], *graph["places"]]
    return dict(roads=roads, places=places, areas=areas)


if __name__ == "__main__":
    graph = json.loads((DIST / "graph.json").read_text(encoding="utf-8"))
    source = {k: v for k, v in graph.items() if k not in {"nodes", "edges", "areas", "places"}}
    (DIST / "graph-source.json").write_text(json.dumps(source, indent=2), encoding="utf-8")
    (DIST / "overview.json").write_text(json.dumps(overview(graph), separators=(",", ":")), encoding="utf-8")
