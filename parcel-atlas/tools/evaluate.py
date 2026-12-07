"""Compare policies on frozen demand. Run from parcel-atlas with python tools/evaluate.py."""
import hashlib
import itertools
import json
import math
from collections import Counter
from functools import lru_cache

from scipy.sparse.csgraph import dijkstra
import platform
import sys
import time
from pathlib import Path

import ortools

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from planner import RoadNetwork, run_phase

DIST = ROOT / "dist"


@lru_cache(maxsize=24)
def reachable(net, node):
    return dijkstra(net.metres, indices=node, limit=5000)


def verify(net, scenario, assignment, plan):
    pairs = {a["orderId"]: a["warehouseId"] for a in assignment["assignments"]}
    hubs = {h["id"]: h for h in scenario["warehouses"]}
    orders = {o["id"]: o for o in scenario["orders"]}
    assert set(orders) == set(pairs)
    load = Counter()
    for i, h in pairs.items():
        load[h] += orders[i]["units"]
        assert reachable(net, hubs[h]["node"])[orders[i]["node"]] <= 5000
    assert set(load) == set(assignment["active"])
    assert all(load[h] <= hubs[h]["capacity"] - hubs[h]["booked"] for h in load)
    visited = []
    for route in plan["routes"]:
        hub = hubs[route["warehouseId"]]
        assert route["points"][0] == route["points"][-1] == [hub["lat"], hub["lon"]]
        assert len(route["orderIds"]) == len(route["etas"])
        assert sorted(route["etas"]) == route["etas"]
        assert max(route["etas"]) <= scenario["minutes"]
        assert all(pairs[i] == hub["id"] for i in route["orderIds"])
        assert sum(orders[i]["units"] for i in route["orderIds"]) <= 8
        # Walk the returned geometry along outgoing CSR edges independently.
        node = hub["node"]
        distance = 0
        elapsed = math.ceil(hub["base"] + hub["beta"] * hub["booked"] / hub["capacity"])
        factor = 1.45 if scenario["traffic"] == "peak" else 1
        points = iter(route["points"][1:])
        for pos, i in enumerate([*route["orderIds"], None]):
            target = orders[i]["node"] if i else hub["node"]
            travel = 0
            while node != target:
                point = next(points)
                start, end = net.metres.indptr[node:node+2]
                edge = next(j for j in range(start, end)
                            if net.nodes[net.metres.indices[j]].tolist() == point)
                distance += int(net.metres.data[edge])
                travel += net.seconds.data[edge]
                node = net.metres.indices[edge]
            elapsed += math.ceil(round(travel * factor, 9))
            if i:
                elapsed += orders[i]["service"]
                assert elapsed == round(route["etas"][pos] * 60)
        assert next(points, None) is None
        assert elapsed == round(route["minutes"] * 60)
        assert distance == round(route["km"] * 1000)
        visited.extend(route["orderIds"])
    assert sorted(visited) == sorted(orders)
    assert len(plan["routes"]) == plan["optimized"]["drivers"]


def evaluate():
    data = (DIST / "graph.json").read_bytes()
    net = RoadNetwork(json.loads(data))
    report = dict(graphSHA256=hashlib.sha256(data).hexdigest(), ortools=ortools.__version__,
                  warehouseSolverSeconds=8, machine=platform.processor(), python=platform.python_version(), runs=[])
    saved = set()
    for seed, count in itertools.product((375, 804, 1291), (6, 30, 100, 200)):
        base = dict(seed=seed, mode="planned", warehouseCount=16, count=count, solverSeconds=1)
        sites = run_phase(net, dict(base, phase=1, activity="low"))["warehouses"]
        orders = run_phase(net, dict(base, phase=2, warehouses=sites, minutes=20, traffic="normal"))["orders"]
        for activity, traffic in itertools.product(("low", "high"), ("normal", "peak")):
            hubs = run_phase(net, dict(base, phase=1, activity=activity))["warehouses"]
            assert [h["node"] for h in hubs] == [h["node"] for h in sites]
            for site, original in zip(hubs, sites):
                site["capacity"] = original["capacity"]
            previous = 0
            for minutes in (30, 20, 10):
                spec = dict(base, activity=activity, traffic=traffic, minutes=minutes)
                scenario = dict(spec, warehouses=hubs, orders=orders)
                row = spec.copy()
                start = time.perf_counter()
                a = run_phase(net, dict(scenario, phase=3))
                row.update(status=a["status"], bound=a.get("bound"), active=len(a["active"]),
                           served=len(a["assignments"]))
                if row["served"] == count:
                    if a["status"] == "OPTIMAL":
                        assert len(a["active"]) >= previous
                        previous = len(a["active"])
                    plan = run_phase(net, dict(scenario, phase=4, assignment=a))
                    verify(net, scenario, a, plan)
                    row.update(driverStatus=plan["status"], driverBound=plan.get("bound"),
                               latest=max(max(r["etas"]) for r in plan["routes"]),
                               utilization=sum(o["units"] for o in orders)/(8 * len(plan["routes"])))
                    for key in ("baseline", "nearestBaseline", "nearestConsolidated", "optimized"):
                        row[key] = plan[key]
                row["seconds"] = round(time.perf_counter() - start, 4)
                report["runs"].append(row)
                if count == 30 and a["status"] in {"OPTIMAL", "INFEASIBLE"} and a["status"] not in saved:
                    saved.add(a["status"])
                    (DIST / (a["status"].lower()+".json")).write_text(json.dumps(scenario), encoding="utf-8")
        print(seed, count, len(report["runs"]), flush=True)
    (DIST / "evaluation.json").write_text(json.dumps(report, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    evaluate()
