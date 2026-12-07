"""Seeded candidate-site generation and curated location import."""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from .graph import RoadGraph, metres

GENERATOR_VERSION = "sites-v1"
PROFILE = {
    "version": "teaching-profile-v1",
    "capacity_units": [20, 45],
    "booked_share": [0.0, 0.4],
    "base_dispatch_s": 60,
    "beta_s": 150,
    "min_spacing_m": 900,
    "boundary_inset_m": 300,
    "max_snap_m": 300,
    "max_sites": 10,
}
IMPORT_ROLES = {"warehouse", "dark_store", "storefront", "pickup_counter", "sort_centre", "other"}
SOURCE_LABEL = {
    "synthetic": "Synthetic candidate",
    "proxy": "Candidate proxy",
    "published": "Published service location",
    "manual": "Placed on map",
}


def dispatch_delay(capacity: int, booked: int, base: int, beta: int) -> int:
    return math.ceil(base + beta * booked / capacity)


def describe(hub: dict) -> dict:
    """Fill derived fields so every hub carries the same explainable profile."""
    cap, booked = hub["capacity_units"], hub["booked_units"]
    hub["free_units"] = cap - booked
    hub["activity_ratio"] = round(booked / cap, 4)
    hub["dispatch_delay_s"] = dispatch_delay(cap, booked, hub["base_dispatch_s"], hub["beta_s"])
    return hub


def streams(seed: int) -> dict[str, str]:
    return {"location": f"{GENERATOR_VERSION}:location:{seed}", "profile": f"{GENERATOR_VERSION}:profile:{seed}"}


class SiteGenerator:
    def __init__(self, graph: RoadGraph):
        self.graph = graph
        inset = PROFILE["boundary_inset_m"]
        by_place: dict[str, list[int]] = defaultdict(list)
        # Stable order: node index follows OSM node id in the pinned graph.
        for i, (lat, lon) in enumerate(graph.nodes):
            if len(graph.out[i]) >= 2 and graph.inside(lat, lon, inset):
                by_place[graph.locality(lat, lon)].append(i)
        self.by_place = dict(sorted(by_place.items()))

    def generate(self, seed: int, count: int) -> list[dict]:
        if not 1 <= count <= PROFILE["max_sites"]:
            raise ValueError(f"Candidate count must be between 1 and {PROFILE['max_sites']}.")
        names = streams(seed)
        loc_rng = random.Random(names["location"])
        profile_rng = random.Random(names["profile"])
        places = list(self.by_place)
        loc_rng.shuffle(places)
        chosen: list[int] = []
        spacing = PROFILE["min_spacing_m"]

        def far_enough(n: int) -> bool:
            lat, lon = self.graph.nodes[n]
            return all(metres(lat, lon, *self.graph.nodes[c]) >= spacing for c in chosen)

        for _round in range(4):
            for place in places:
                if len(chosen) == count:
                    break
                pool = self.by_place[place]
                for _ in range(30):
                    n = pool[loc_rng.randrange(len(pool))]
                    if far_enough(n):
                        chosen.append(n)
                        break
            if len(chosen) == count:
                break
        if len(chosen) < count:
            raise ValueError("Could not place that many well-spaced candidates inside the study area.")

        hubs = []
        lo, hi = PROFILE["capacity_units"]
        s_lo, s_hi = PROFILE["booked_share"]
        for k, n in enumerate(chosen):
            lat, lon = self.graph.nodes[n]
            cap = profile_rng.randint(lo, hi)
            booked = round(cap * profile_rng.uniform(s_lo, s_hi))
            hubs.append(describe({
                "id": f"H{k + 1:02}", "name": f"{self.graph.locality(lat, lon)} candidate",
                "node_id": n, "lat": lat, "lon": lon, "locality": self.graph.locality(lat, lon),
                "road_classes": self.graph.road_classes(n), "snap_m": 0.0,
                "role": "candidate", "source": "synthetic", "source_label": SOURCE_LABEL["synthetic"],
                "capacity_units": cap, "booked_units": booked,
                "base_dispatch_s": PROFILE["base_dispatch_s"], "beta_s": PROFILE["beta_s"],
                "provenance": None,
            }))
        return hubs


def _text(row: dict, key: str, limit: int = 120) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing_{key}")
    return value.strip()[:limit]


def import_sites(graph: RoadGraph, rows) -> tuple[list[dict], list[dict]]:
    """Validate curated rows; return admitted hubs and per-row rejections with reasons."""
    if not isinstance(rows, list):
        raise ValueError("Upload a JSON array of site rows.")
    if len(rows) > 2000:
        raise ValueError("Use at most 2,000 rows per file.")
    hubs: list[dict] = []
    rejected: list[dict] = []
    used: set[int] = set()
    for index, row in enumerate(rows):
        label = row.get("name") if isinstance(row, dict) and isinstance(row.get("name"), str) else f"Row {index + 1}"
        try:
            if not isinstance(row, dict):
                raise ValueError("not_an_object")
            name = _text(row, "name", 80)
            try:
                lat, lon = float(row["lat"]), float(row["lon"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("invalid_coordinates") from None
            if not (math.isfinite(lat) and math.isfinite(lon)):
                raise ValueError("invalid_coordinates")
            role = _text(row, "role", 40).lower()
            if role not in IMPORT_ROLES:
                raise ValueError("unknown_role")
            publisher = _text(row, "publisher")
            url = _text(row, "source_url", 300)
            if not re.match(r"^https://[^\s/]+\.[^\s]+$", url):
                raise ValueError("source_url_not_https")
            try:
                when = date.fromisoformat(_text(row, "source_date", 10))
            except ValueError:
                raise ValueError("invalid_source_date") from None
            accuracy = row.get("accuracy_m")
            if accuracy is not None and (not isinstance(accuracy, (int, float)) or accuracy < 0):
                raise ValueError("invalid_accuracy")
            if not graph.inside(lat, lon):
                raise ValueError("outside_study_area")
            node, snap = graph.nearest(lat, lon)
            if snap > PROFILE["max_snap_m"]:
                raise ValueError("far_from_road")
            if node in used:
                raise ValueError("duplicate_site")
            if len(hubs) >= PROFILE["max_sites"]:
                raise ValueError("site_limit_reached")
        except ValueError as exc:
            rejected.append({"row": index + 1, "name": str(label)[:80], "reason": str(exc)})
            continue
        verified = role == "warehouse" and row.get("verified") is True
        kind = "published" if verified else "proxy"
        nlat, nlon = graph.nodes[node]
        used.add(node)
        hubs.append(describe({
            "id": f"H{len(hubs) + 1:02}", "name": name, "node_id": node, "lat": nlat, "lon": nlon,
            "locality": graph.locality(nlat, nlon), "road_classes": graph.road_classes(node),
            "snap_m": round(snap, 1), "role": role, "source": kind, "source_label": SOURCE_LABEL[kind],
            "capacity_units": 40, "booked_units": 8,
            "base_dispatch_s": PROFILE["base_dispatch_s"], "beta_s": PROFILE["beta_s"],
            "provenance": {"publisher": publisher, "source_url": url, "source_date": when.isoformat(),
                           "accuracy_m": accuracy, "verified_role": verified,
                           "original": {"lat": lat, "lon": lon}},
        }))
    return hubs, rejected


def snap(graph: RoadGraph, lat: float, lon: float, hubs: list[dict] | None = None) -> dict:
    """Preview where a clicked point lands on the road graph, with a reason if it cannot be used."""
    if not (math.isfinite(lat) and math.isfinite(lon)) or not graph.inside(lat, lon):
        return {"ok": False, "reason": "outside_study_area", "message": REASONS["outside_study_area"]}
    node, dist = graph.nearest(lat, lon)
    nlat, nlon = graph.nodes[node]
    result = {"ok": True, "node_id": node, "lat": nlat, "lon": nlon, "snap_m": round(dist, 1),
              "locality": graph.locality(nlat, nlon), "road_classes": graph.road_classes(node)}
    hubs = hubs or []
    if len(hubs) >= PROFILE["max_sites"]:
        result.update(ok=False, reason="site_limit_reached")
    elif dist > PROFILE["max_snap_m"]:
        result.update(ok=False, reason="far_from_road")
    elif any(h["node_id"] == node for h in hubs):
        result.update(ok=False, reason="duplicate_site")
    if not result["ok"]:
        result["message"] = REASONS[result["reason"]]
    return result


def manual_hub(graph: RoadGraph, lat: float, lon: float, hubs: list[dict], name: str | None,
               capacity: int, booked: int) -> dict:
    """A hub placed by hand on the map, snapped to the nearest routable road node."""
    where = snap(graph, lat, lon, hubs)
    if not where["ok"]:
        raise ValueError(where["reason"])
    number = max((int(h["id"][1:]) for h in hubs if h["id"][1:].isdigit()), default=0) + 1
    return describe({
        "id": f"H{number:02}", "name": (name or "").strip()[:80] or f"{where['locality']} site",
        "node_id": where["node_id"], "lat": where["lat"], "lon": where["lon"], "locality": where["locality"],
        "road_classes": where["road_classes"], "snap_m": where["snap_m"],
        "role": "candidate", "source": "manual", "source_label": SOURCE_LABEL["manual"],
        "capacity_units": capacity, "booked_units": booked,
        "base_dispatch_s": PROFILE["base_dispatch_s"], "beta_s": PROFILE["beta_s"],
        "provenance": {"placed_at": {"lat": lat, "lon": lon}},
    })


REASONS = {
    "not_an_object": "Row is not a JSON object",
    "missing_name": "Name is missing", "missing_role": "Role is missing",
    "missing_publisher": "Publisher is missing", "missing_source_url": "Source URL is missing",
    "missing_source_date": "Source date is missing",
    "invalid_coordinates": "Latitude/longitude are not numbers",
    "unknown_role": "Role is not one of " + ", ".join(sorted(IMPORT_ROLES)),
    "source_url_not_https": "Source URL must be https",
    "invalid_source_date": "Source date must be YYYY-MM-DD",
    "invalid_accuracy": "accuracy_m must be a non-negative number",
    "outside_study_area": "Outside the central Bengaluru study area",
    "far_from_road": f"More than {PROFILE['max_snap_m']} m from a routable road",
    "duplicate_site": "Snaps to the same road node as an existing hub",
    "site_limit_reached": f"A scenario holds at most {PROFILE['max_sites']} hubs",
}


class SourceCatalog:
    """Optional curated location files in a directory. Missing directory → no sources."""

    def __init__(self, directory: Path):
        self.directory = directory

    def list(self) -> list[dict]:
        if not self.directory.is_dir():
            return []
        out = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                raw = path.read_bytes()
                rows = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(rows, list):
                    continue
            except (OSError, ValueError):
                continue
            out.append({"name": path.stem, "rows": len(rows), "sha256": hashlib.sha256(raw).hexdigest()})
        return out

    def load(self, name: str) -> tuple[list, str]:
        match = next((s for s in self.list() if s["name"] == name), None)
        if not match:
            raise FileNotFoundError(f"No curated source named '{name}'.")
        raw = (self.directory / f"{name}.json").read_bytes()
        return json.loads(raw.decode("utf-8-sig")), hashlib.sha256(raw).hexdigest()
