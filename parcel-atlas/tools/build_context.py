"""Prepare a compact display-only collar around the Bengaluru routing graph."""
import argparse
import json
from itertools import pairwise
from pathlib import Path

from build_graph import BBOX as CORE, CLASSES, Extract, distance, simplify

EXTENT = [12.87, 77.45, 13.07, 77.75]
MAX_BYTES = 3_950_000
MINOR = {"residential", "living_street", "unclassified"}


def inside(coord, box):
    lat, lon = coord
    return box[0] <= lat <= box[2] and box[1] <= lon <= box[3]


def compact(obj):
    return json.dumps(obj, separators=(",", ":"))


class Context(Extract):
    def __init__(self):
        super().__init__()
        self.lines = []

    def node(self, node):
        pt = node.location.lat, node.location.lon
        if inside(pt, EXTENT):
            self.coords[node.id] = (round(pt[0], 5), round(pt[1], 5))

    def add_area(self, kind, refs):
        if len(refs) < 4 or refs[0] != refs[-1]:
            return
        pts = [self.coords[n] for n in refs]
        if all(inside(pt, CORE) for pt in pts):
            return
        reduced = [pts[i] for i in simplify(pts, 8)]
        if len(reduced) >= 4:
            self.areas.append((kind, reduced))

    def way(self, way):
        road = way.tags.get("highway")
        kind = self.area_type(way.tags)
        if way.tags.get("building") and kind is None:
            return
        refs = [n.ref for n in way.nodes]
        if len(refs) < 2 or not any(n in self.coords for n in refs):
            return
        if all(n in self.coords for n in refs):
            if refs[0] != refs[-1] or kind:
                self.area_ways[way.id] = refs
            if kind:
                self.add_area(kind, refs)
        if road not in CLASSES:
            return
        part = []
        for node in refs + [None]:
            if node in self.coords:
                part.append(self.coords[node])
                continue
            if len(part) >= 2 and not all(inside(pt, CORE) for pt in part):
                pts = [part[i] for i in simplify(part, 8)]
                length = sum(distance(a,b) for a,b in pairwise(pts))
                self.lines.append((road, pts, length))
            part = []

    def pack(self):
        # Keep arterials first. Fill the remaining budget with longer local
        # streets, which give dense neighbourhoods legible texture at this scale.
        result = {"bbox": EXTENT, "areas": self.areas, "lines": []}
        used = len(compact(result))
        for road, pts, _ in sorted(self.lines, key=lambda r:(r[0] in MINOR,-r[2])):
            line = [road, pts]
            size = len(compact(line)) + 1
            if used + size <= MAX_BYTES:
                result["lines"].append(line)
                used += size
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, nargs="?", default=Path(__file__).resolve().parents[1] / "dist/context.json")
    args = parser.parse_args()
    layer = Context()
    layer.apply_file(str(args.source))
    data = layer.pack()
    args.output.write_text(compact(data), encoding="utf-8")
    print(f"{len(data['lines']):,} polylines; {len(data['areas']):,} polygons; {args.output.stat().st_size:,} bytes")
