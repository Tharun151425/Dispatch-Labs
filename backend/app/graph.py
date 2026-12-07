"""Pinned directed road graph: loading, verification, snapping and road-distance search."""
from __future__ import annotations

import hashlib
import heapq
import json
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

CELL = 0.002  # grid index cell in degrees, about 220 m
EARTH = 111_195.0  # metres per degree of latitude


class GraphMismatch(RuntimeError):
    """Raised when graph.json does not match the checksum in its manifest."""


def metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Local equirectangular distance, accurate for the short spans used here."""
    dy = (lat2 - lat1) * EARTH
    dx = (lon2 - lon1) * EARTH * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


class RoadGraph:
    def __init__(self, data: dict, sha256: str | None = None):
        self.data = data
        self.sha256 = sha256
        self.bbox: list[float] = data["bbox"]
        self.nodes: list[list[float]] = data["nodes"]
        self.places: list[list] = data["places"]
        self.out: list[list[tuple[int, int, str]]] = [[] for _ in self.nodes]
        for a, b, m, road, *_ in data["edges"]:
            self.out[a].append((b, m, road))
        self.grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, (lat, lon) in enumerate(self.nodes):
            self.grid[self._cell(lat, lon)].append(i)

    @classmethod
    def load(cls, path: Path, expected_sha256: str | None = None) -> "RoadGraph":
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 and digest != expected_sha256:
            raise GraphMismatch(f"{path.name} sha256 {digest} does not match manifest {expected_sha256}. "
                                "Run `python -m tools.prepare_graph` to regenerate the graph and manifest together.")
        return cls(json.loads(raw.decode("utf-8-sig")), digest)

    @staticmethod
    def _cell(lat: float, lon: float) -> tuple[int, int]:
        return int(math.floor(lat / CELL)), int(math.floor(lon / CELL))

    def inside(self, lat: float, lon: float, inset_m: float = 0.0) -> bool:
        s, w, n, e = self.bbox
        dlat = inset_m / EARTH
        dlon = inset_m / (EARTH * math.cos(math.radians(lat)))
        return s + dlat <= lat <= n - dlat and w + dlon <= lon <= e - dlon

    def nearest(self, lat: float, lon: float) -> tuple[int, float]:
        """Nearest graph node and its distance in metres (expanding grid rings)."""
        ci, cj = self._cell(lat, lon)
        best, best_d = -1, math.inf
        ring = 0
        while ring < 400:
            for i in range(ci - ring, ci + ring + 1):
                for j in range(cj - ring, cj + ring + 1):
                    if max(abs(i - ci), abs(j - cj)) != ring:
                        continue
                    for n in self.grid.get((i, j), ()):
                        d = metres(lat, lon, *self.nodes[n])
                        if d < best_d or (d == best_d and n < best):
                            best, best_d = n, d
            # Anything in ring r+1 is at least r*CELL away.
            if best >= 0 and best_d <= ring * CELL * EARTH * 0.97:
                break
            ring += 1
        return best, best_d

    def locality(self, lat: float, lon: float) -> str:
        return min(self.places, key=lambda p: (metres(lat, lon, p[1], p[2]), p[0]))[0]

    def road_classes(self, node: int) -> list[str]:
        return sorted({road for _, _, road in self.out[node]})

    @lru_cache(maxsize=64)
    def catchment(self, src: int, cutoff_m: int = 5000) -> dict[int, int]:
        """Directed outbound road distance (m) to every node within cutoff_m, inclusive."""
        dist = {src: 0}
        queue = [(0, src)]
        while queue:
            d, a = heapq.heappop(queue)
            if d != dist[a]:
                continue
            for b, m, _ in self.out[a]:
                nd = d + m
                if nd <= cutoff_m and nd < dist.get(b, math.inf):
                    dist[b] = nd
                    heapq.heappush(queue, (nd, b))
        return dist

    def catchment_bands(self, src: int, cutoff_m: int = 5000, band_m: int = 1000) -> list[list[float]]:
        """Reachable road segments as flat [lat,lon,lat,lon,...] arrays, one per distance band."""
        dist = self.catchment(src, cutoff_m)
        bands: list[list[float]] = [[] for _ in range(math.ceil(cutoff_m / band_m))]
        seen = set()
        for a, da in dist.items():
            for b, _, _ in self.out[a]:
                if b not in dist:
                    continue
                key = (min(a, b), max(a, b))
                if key in seen:
                    continue
                seen.add(key)
                # Bands are (0,1000], (1000,2000], ... by the farther endpoint.
                band = min(len(bands) - 1, max(0, max(da, dist[b]) - 1) // band_m)
                (la, oa), (lb, ob) = self.nodes[a], self.nodes[b]
                bands[band].extend((round(la, 5), round(oa, 5), round(lb, 5), round(ob, 5)))
        return bands
