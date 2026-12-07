"""Build the offline Bengaluru teaching network from a Karnataka OSM extract.

Install osmium==4.2.0 and networkx, then run
    python tools/build_graph.py /path/to/karnataka.osm.pbf
Pass --download to fetch a missing extract from OpenStreetMap France. The
supplier's latest URL changes; the packaged JSON records the exact input hash.
"""
import argparse
import hashlib
import json
import math
import urllib.request
from collections import Counter
from itertools import pairwise
from pathlib import Path

import networkx as nx
import osmium

BBOX = (12.76, 77.37, 13.20, 77.85)
SOURCE = "https://download.openstreetmap.fr/extracts/asia/india/karnataka.osm.pbf"
CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential",
           "unclassified", "living_street", "motorway_link", "trunk_link",
           "primary_link", "secondary_link", "tertiary_link"}
PLACES = [
    ["Yelahanka",13.101,77.596], ["Hebbal",13.035,77.598], ["Jakkur",13.075,77.606],
    ["Hennur",13.038,77.646], ["Thanisandra",13.059,77.632], ["Horamavu",13.027,77.661],
    ["Peenya",13.029,77.519], ["Jalahalli",13.051,77.542], ["Nagasandra",13.048,77.50],
    ["Vidyaranyapura",13.081,77.556], ["Rajajinagar",12.992,77.554], ["Vijayanagar",12.971,77.534],
    ["Magadi Road",12.984,77.485], ["Kengeri",12.91,77.483], ["RR Nagar",12.925,77.519],
    ["Banashankari",12.925,77.548], ["JP Nagar",12.907,77.585], ["Gottigere",12.856,77.59],
    ["Kanakapura Road",12.867,77.539], ["Bommanahalli",12.902,77.625], ["HSR Layout",12.912,77.644],
    ["Electronic City",12.845,77.663], ["Bommasandra",12.819,77.69], ["Chandapura",12.802,77.705],
    ["Bellandur",12.928,77.678], ["Marathahalli",12.957,77.701], ["Whitefield",12.97,77.75],
    ["Varthur",12.939,77.747], ["Kadugodi",12.996,77.76], ["KR Puram",13.008,77.695],
    ["Mahadevapura",12.991,77.687], ["Sarjapur",12.861,77.786], ["Hoskote",13.072,77.797],
    ["Bagalur",13.133,77.668], ["Chikkajala",13.172,77.635], ["Nelamangala",13.098,77.395],
    ["Kumbalgodu",12.878,77.446], ["Bannerghatta",12.813,77.578],
    ["Malleshwaram", 13.003, 77.569], ["Vasanth Nagar", 12.99, 77.591],
    ["Shivajinagar", 12.984, 77.604], ["Halasuru", 12.978, 77.626],
    ["Indiranagar", 12.973, 77.641], ["Richmond Town", 12.962, 77.602],
    ["Shanthala Nagar", 12.970, 77.606], ["Chickpet", 12.968, 77.577],
    ["Shantinagar", 12.951, 77.599], ["Wilson Garden", 12.947, 77.599],
    ["Domlur", 12.959, 77.639], ["Koramangala", 12.934, 77.622],
    ["Jayanagar", 12.931, 77.584], ["Basavanagudi", 12.941, 77.574],
    ["Binnipete", 12.97, 77.559], ["Benson Town", 13.002, 77.599],
    ["Frazer Town", 12.997, 77.616], ["Cox Town", 12.998, 77.627],
    ["Seshadripuram", 12.991, 77.578], ["Austin Town", 12.953, 77.615],
]


def distance(a, b):
    # Local equirectangular projection for short road segments, metres.
    dy = (b[0] - a[0]) * 111195
    dx = (b[1] - a[1]) * 111195 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def simplify(points, tolerance):
    """Douglas–Peucker on a short local polyline in metres; return retained indices."""
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        ay, ax = points[start]
        by, bx = points[end]
        vx, vy = (bx - ax) * 108360, (by - ay) * 111195
        maximum, middle = tolerance, None
        for i in range(start + 1, end):
            y, x = points[i]
            wx, wy = (x - ax) * 108360, (y - ay) * 111195
            t = min(1, max(0, (wx * vx + wy * vy) / (vx * vx + vy * vy or 1)))
            d = math.hypot(wx - t * vx, wy - t * vy)
            if d > maximum:
                maximum, middle = d, i
        if middle is not None:
            keep.add(middle)
            stack.extend([(start, middle), (middle, end)])
    return sorted(keep)


class Extract(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.coords = {}
        self.ways = []
        self.areas = []
        self.area_ways = {}

    def node(self, node):
        lat, lon = node.location.lat, node.location.lon
        if BBOX[0] <= lat <= BBOX[2] and BBOX[1] <= lon <= BBOX[3]:
            self.coords[node.id] = (round(lat, 6), round(lon, 6))

    @staticmethod
    def area_type(tags):
        if tags.get("natural") == "water" or tags.get("water") in {"lake", "pond", "reservoir"}:
            return "water"
        if (tags.get("leisure") in {"garden", "park", "golf_course", "pitch", "recreation_ground"}
                or tags.get("landuse") in {"grass", "forest", "recreation_ground"}
                or tags.get("natural") in {"wood", "grassland"}):
            return "park"
        return None

    def add_area(self, kind, refs):
        points = [self.coords[n] for n in refs]
        if len(points) < 4 or points[0] != points[-1]:
            return
        indices = simplify(points, 4)
        if len(indices) >= 4:
            self.areas.append((kind, [points[i] for i in indices]))

    def way(self, way):
        refs = [n.ref for n in way.nodes]
        if len(refs) < 2 or not any(n in self.coords for n in refs):
            return
        tags = way.tags
        if all(n in self.coords for n in refs):
            self.area_ways[way.id] = refs
            kind = self.area_type(tags)
            if kind:
                self.add_area(kind, refs)
        road = tags.get("highway")
        access = next((tags.get(k) for k in ("motor_vehicle", "vehicle", "access") if tags.get(k)), None)
        if road not in CLASSES or access in {"no", "private"} or tags.get("area") == "yes":
            return
        oneway = tags.get("oneway") or ("yes" if tags.get("junction") == "roundabout" or road == "motorway" else "no")
        if oneway == "-1":
            refs.reverse()
        fragment = []
        for ref in refs + [None]:
            if ref in self.coords:
                fragment.append(ref)
            else:
                if len(fragment) > 1:
                    self.ways.append((fragment, road, oneway in {"-1", "yes", "true", "1"}))
                fragment = []

    def relation(self, relation):
        kind = self.area_type(relation.tags)
        if not kind or relation.tags.get("type") != "multipolygon":
            return
        parts = [self.area_ways[m.ref] for m in relation.members
                 if m.type == "w" and m.role == "outer" and m.ref in self.area_ways]
        while parts:
            ring = parts.pop()
            while ring[0] != ring[-1]:
                index = next((i for i, p in enumerate(parts) if ring[-1] in (p[0], p[-1])), None)
                if index is None:
                    break
                tail = parts.pop(index)
                ring = ring + (tail[1:] if tail[0] == ring[-1] else tail[-2::-1])
            self.add_area(kind, ring)

    def graph(self):
        uses = Counter(n for refs, _, _ in self.ways for n in refs)
        graph = nx.DiGraph()
        for refs, road, oneway in self.ways:
            anchors = [i for i, n in enumerate(refs) if i in (0, len(refs)-1) or uses[n] > 1]
            for a, b in pairwise(anchors):
                chain = [self.coords[n] for n in refs[a:b+1]]
                for i, j in pairwise(simplify(chain, 6)):
                    u, v = refs[a+i], refs[a+j]
                    if u == v:
                        continue
                    meters = max(1, round(sum(distance(x, y) for x, y in pairwise(chain[i:j+1]))))
                    for src, dst in ([(u, v)] if oneway else [(u, v), (v, u)]):
                        if not graph.has_edge(src, dst) or graph[src][dst]["length"] > meters:
                            graph.add_edge(src, dst, length=meters, road=road)
        component = max(nx.strongly_connected_components(graph), key=len)
        node_ids = sorted(component)
        idx = {node: i for i, node in enumerate(node_ids)}
        edges = [[idx[u], idx[v], e["length"], e["road"]]
                 for u, v, e in graph.subgraph(component).edges(data=True)]
        return [self.coords[n] for n in node_ids], sorted(edges)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, nargs="?", default=Path(__file__).resolve().parents[1] / "dist/graph.json")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    src, dst = args.source, args.output
    if not src.exists() and args.download:
        temporary = src.with_suffix(".partial")
        urllib.request.urlretrieve(SOURCE, temporary)
        temporary.replace(src)
    with osmium.io.Reader(str(src)) as reader:
        timestamp = reader.header().get("osmosis_replication_timestamp")
    extract = Extract()
    extract.apply_file(str(src))
    nodes, edges = extract.graph()
    with src.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    result = {"bbox": BBOX, "nodes": nodes, "edges": edges, "places": PLACES,
              "areas": extract.areas, "source": "© OpenStreetMap contributors",
              "license": "ODbL 1.0", "licenseUrl": "https://www.openstreetmap.org/copyright",
              "snapshot": timestamp, "sourceUrl": SOURCE,
              "sourceSHA256": checksum,
              "notes": "Bengaluru metropolitan study extent, public road classes only. Largest strongly connected component. One-way tags respected; turn restrictions and live conditions omitted. Directional segment lengths use unsimplified geometry. Area polygons are contextual."}
    dst.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(nodes)} nodes, {len(edges)} directed edges, {len(extract.areas)} area polygons. {dst.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
