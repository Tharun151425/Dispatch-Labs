"""Phase 2 · synthetic parcel orders inside the 5 km road catchment of the scenario's hubs.

Every order k draws from its own string-seeded streams, so a wave of n orders is exactly
n "append one" operations, and changing one stream (say the address text) never moves a pin.
"""
from __future__ import annotations

import random
from functools import lru_cache

from .graph import RoadGraph

GENERATOR_VERSION = "orders-v1"
PROFILE = {
    "version": "demand-profile-v1",
    "cutoff_m": 5000,
    "units": [1, 3],
    "handover_s": [120, 240],
    "handover_step_s": 10,
    "default_count": 30,
    "max_orders": 200,
    "max_snap_m": 300,
    "source_weight": "free_units",
}
STREAMS = ("source", "destination", "load", "address")
SOURCE_LABEL = {"synthetic": "Synthetic order", "manual": "Pin placed on map"}

REASONS = {
    "no_hubs": "Add at least one hub first: orders must be within 5 km of a hub by road",
    "outside_study_area": "Outside the central Bengaluru study area",
    "far_from_road": f"More than {PROFILE['max_snap_m']} m from a routable road",
    "not_covered": "No hub can reach this point within 5 km of road driving",
    "order_limit_reached": f"A scenario holds at most {PROFILE['max_orders']} orders",
}

BUILDINGS = ["Sai Residency", "Lakeview Apartments", "Green Park Enclave", "Sri Krishna Nilaya", "Prestige Court",
             "Shanti Towers", "Brindavan Homes", "Lotus Apartments", "Annapoorna Nivas", "Silver Oak Residency",
             "Ganesh Mansion", "Palm Grove", "Sunrise Heights", "Vinayaka Layout", "Rose Garden Flats"]


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def stream(seed: int, name: str, k: int) -> random.Random:
    return random.Random(f"{GENERATOR_VERSION}:{name}:{seed}:{k}")


def initial_state(seed: int | None = None) -> dict:
    return {"generator": GENERATOR_VERSION, "profile": PROFILE["version"], "seed": seed,
            "next_index": 0, "next_id": 1, "requested": 0, "accepted": 0}


def ensure_state(snap: dict) -> dict:
    """Older Phase 1 snapshots have no demand state; give them an empty one."""
    if not snap.get("demand"):
        snap["demand"] = initial_state()
    snap.setdefault("orders", [])
    return snap["demand"]


class OrderGenerator:
    def __init__(self, graph: RoadGraph):
        self.graph = graph

    def reach_of(self, node: int, hubs: list[dict]) -> dict[str, int]:
        """Directed road metres from each hub that reaches `node` within the cutoff."""
        out = {}
        for h in hubs:
            d = self.graph.catchment(h["node_id"], PROFILE["cutoff_m"]).get(node)
            if d is not None:
                out[h["id"]] = d
        return out

    @lru_cache(maxsize=64)
    def pool(self, hub_node: int) -> tuple[int, ...]:
        """Eligible delivery nodes for one hub: reachable, inside the study area, can be driven out of."""
        g = self.graph
        reach = g.catchment(hub_node, PROFILE["cutoff_m"])
        return tuple(sorted(n for n in reach if g.out[n] and g.inside(*g.nodes[n])))

    def make(self, seed: int, k: int, hubs: list[dict], number: int) -> dict:
        ordered = sorted(hubs, key=lambda h: h["id"])
        weights = [max(0, h.get("free_units", 0)) for h in ordered]
        if sum(weights) == 0:
            weights = [1] * len(ordered)
        hub = stream(seed, "source", k).choices(ordered, weights=weights)[0]
        pool = self.pool(hub["node_id"])
        if not pool:
            raise ValueError("not_covered")
        node = pool[stream(seed, "destination", k).randrange(len(pool))]
        load = stream(seed, "load", k)
        lo, hi = PROFILE["units"]
        h_lo, h_hi = PROFILE["handover_s"]
        units = load.randint(lo, hi)
        handover = load.randrange(h_lo, h_hi + 1, PROFILE["handover_step_s"])
        return self._order(number, node, units, handover, hubs, "synthetic", hub["id"],
                           address=self._address(seed, k, node), seed=seed, index=k)

    def _address(self, seed: int, k: int, node: int) -> str:
        rng = stream(seed, "address", k)
        locality = self.graph.locality(*self.graph.nodes[node])
        cross, main = ordinal(rng.randint(1, 18)), ordinal(rng.randint(1, 12))
        if rng.random() < 0.45:
            return f"Flat {rng.randint(1, 6)}0{rng.randint(1, 4)}, {rng.choice(BUILDINGS)}, {cross} Cross, {locality}, Bengaluru"
        return f"No. {rng.randint(1, 420)}, {cross} Cross, {main} Main, {locality}, Bengaluru"

    def _order(self, number: int, node: int, units: int, handover: int, hubs: list[dict], source: str,
               generated_from: str | None, address: str, **extra) -> dict:
        lat, lon = self.graph.nodes[node]
        reach = self.reach_of(node, hubs)
        return {
            "id": f"O{number:03}", "node_id": node, "lat": lat, "lon": lon,
            "locality": self.graph.locality(lat, lon), "units": units, "handover_s": handover,
            "generated_from": generated_from,
            "distance_m": reach.get(generated_from) if generated_from else min(reach.values()),
            "reach": dict(sorted(reach.items())), "address": address,
            "source": source, "source_label": SOURCE_LABEL[source], **extra,
        }

    # ---- operations on a snapshot (mutate in place) ----

    def generate(self, snap: dict, seed: int, count: int) -> None:
        """Replace the wave with `count` orders from `seed`."""
        hubs = snap["hubs"]
        if count and not hubs:
            raise ValueError("no_hubs")
        snap["orders"] = [self.make(seed, k, hubs, k + 1) for k in range(count)]
        snap["demand"] = {**initial_state(seed), "next_index": count, "next_id": count + 1,
                          "requested": count, "accepted": count}

    def append(self, snap: dict, seed: int | None = None) -> dict:
        """Add one generated order, advancing the saved stream state."""
        state = ensure_state(snap)
        if not snap["hubs"]:
            raise ValueError("no_hubs")
        if len(snap["orders"]) >= PROFILE["max_orders"]:
            raise ValueError("order_limit_reached")
        if state["seed"] is None:
            state["seed"] = seed or 1
        order = self.make(state["seed"], state["next_index"], snap["hubs"], state["next_id"])
        snap["orders"].append(order)
        state["next_index"] += 1
        state["next_id"] += 1
        state["requested"] += 1
        state["accepted"] += 1
        return order

    def preview(self, lat: float, lon: float, hubs: list[dict], orders: list[dict] | None = None) -> dict:
        """Where a clicked order pin lands, which hubs reach it, or why it is refused."""
        g = self.graph
        if not g.inside(lat, lon):
            return {"ok": False, "reason": "outside_study_area", "message": REASONS["outside_study_area"]}
        node, dist = g.nearest(lat, lon)
        nlat, nlon = g.nodes[node]
        reach = self.reach_of(node, hubs)
        result = {"ok": True, "node_id": node, "lat": nlat, "lon": nlon, "snap_m": round(dist, 1),
                  "locality": g.locality(nlat, nlon), "road_classes": g.road_classes(node),
                  "reach": dict(sorted(reach.items()))}
        if orders is not None and len(orders) >= PROFILE["max_orders"]:
            result.update(ok=False, reason="order_limit_reached")
        elif not hubs:
            result.update(ok=False, reason="no_hubs")
        elif dist > PROFILE["max_snap_m"]:
            result.update(ok=False, reason="far_from_road")
        elif not reach:
            result.update(ok=False, reason="not_covered")
        if not result["ok"]:
            result["message"] = REASONS[result["reason"]]
        return result

    def manual(self, snap: dict, lat: float, lon: float, units: int, handover: int) -> dict:
        state = ensure_state(snap)
        where = self.preview(lat, lon, snap["hubs"], snap["orders"])
        if not where["ok"]:
            raise ValueError(where["reason"])
        order = self._order(state["next_id"], where["node_id"], units, handover, snap["hubs"], "manual", None,
                            address=f"Map pin near {where['locality']}", placed_at={"lat": lat, "lon": lon},
                            snap_m=where["snap_m"])
        snap["orders"].append(order)
        state["next_id"] += 1
        return order

    def refresh(self, snap: dict) -> list[str]:
        """Recompute reach after a hub change; drop orders no hub can reach. Returns dropped IDs."""
        ensure_state(snap)
        kept, dropped = [], []
        for o in snap["orders"]:
            reach = self.reach_of(o["node_id"], snap["hubs"])
            if not reach:
                dropped.append(o["id"])
                continue
            o["reach"] = dict(sorted(reach.items()))
            if o.get("generated_from") and o["generated_from"] not in reach:
                # The generating hub is gone; keep the record of where it came from.
                o["generated_from_removed"] = True
            kept.append(o)
        snap["orders"] = kept
        if dropped:
            snap["demand"]["accepted"] = max(0, snap["demand"]["accepted"] - len(dropped))
        return dropped
