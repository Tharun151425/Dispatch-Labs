"""Native Bengaluru delivery planner with exact CP-SAT formulations."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import random
import time

from dist.engine import normalize

import numpy as np
from ortools.sat.python import cp_model
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree


ROAD_SPEED = {
    "motorway": 42, "trunk": 36, "primary": 30, "secondary": 26,
    "tertiary": 23, "residential": 18,
}
TRAFFIC = {"normal": 1.0, "peak": 1.45}
DRIVER_CAPACITY = 8
RADIUS_METRES = 5000
MIN_WAREHOUSE_SPACING = 2850
COST_DEFAULTS = {"fuelPrice": 100, "mileage": 40, "driverRate": 90, "warehouseCost": 100}

# Candidates near neighbourhood centres with coverage across the city. The third
# mode reads documented sites when available, with clear sample-site provenance.
PLANNED = (
    ("Majestic", 12.977, 77.572), ("Yelahanka", 13.100, 77.594),
    ("Electronic City", 12.847, 77.661), ("Whitefield", 12.969, 77.750),
    ("Kengeri", 12.913, 77.482), ("Peenya", 13.028, 77.519),
    ("Sarjapur Road", 12.910, 77.699), ("KR Puram", 13.008, 77.698),
    ("Bannerghatta Road", 12.866, 77.594), ("Jakkur", 13.079, 77.625),
    ("JP Nagar", 12.905, 77.576), ("Marathahalli", 12.956, 77.698),
    ("Banashankari", 12.924, 77.548), ("Hebbal", 13.047, 77.599),
    ("Hennur", 13.048, 77.647), ("Magadi Road", 12.977, 77.496),
    ("Rajarajeshwari Nagar", 12.927, 77.516), ("Malleshwaram", 13.006, 77.568),
    ("Indiranagar", 12.977, 77.637), ("Koramangala", 12.935, 77.622),
    ("Jigani", 12.782, 77.638), ("Bommasandra", 12.819, 77.691),
    ("Budigere Cross", 13.064, 77.762), ("Kadugodi", 12.999, 77.766),
    ("Thanisandra", 13.057, 77.627), ("Nagarbhavi", 12.960, 77.509),
    ("Uttarahalli", 12.905, 77.542), ("Chikkabanavara", 13.081, 77.505),
    ("Hesaraghatta Road", 13.070, 77.538), ("Bagalur", 13.132, 77.663),
    ("Dommasandra", 12.879, 77.755), ("Varthur", 12.936, 77.747),
    ("Kanakapura Road", 12.870, 77.541), ("Byatarayanapura", 13.073, 77.590),
    ("Doddaballapur Road", 13.132, 77.557), ("Avalahalli", 13.038, 77.758),
    ("Attibele", 12.776, 77.772), ("Hulimavu", 12.883, 77.607),
    ("Hoskote", 13.070, 77.801), ("Kadabagere", 12.997, 77.436),
)


class RoadNetwork:
    def __init__(self, data):
        self.nodes = np.asarray(data["nodes"], dtype=float)
        self.bbox = data.get("bbox")
        self.snapshot = data.get("snapshot")
        self.xy = self.nodes * (111195, 108360)
        self.index = cKDTree(self.xy)
        starts, ends, lengths, seconds = [], [], [], []
        for start, end, metres, road, *_ in data["edges"]:
            starts.append(start)
            ends.append(end)
            lengths.append(metres)
            seconds.append(3.6 * metres / ROAD_SPEED.get(road, 18))
        n = len(self.nodes)
        self.metres = csr_matrix((lengths, (starts, ends)), shape=(n, n))
        self.seconds = csr_matrix((seconds, (starts, ends)), shape=(n, n))
        self.backwards = self.seconds.T.tocsr()
        # Shared CSR indices allow constant-time slicing and cheap length lookups.
        assert np.array_equal(self.metres.indices, self.seconds.indices)
        assert np.array_equal(self.metres.indptr, self.seconds.indptr)

    def snap(self, lat, lon):
        _, node = self.index.query((lat * 111195, lon * 108360))
        return int(node)

    @lru_cache(maxsize=24)
    def catchment(self, node, reach=RADIUS_METRES):
        return dijkstra(self.metres, indices=node, limit=reach)

    def outbound(self, node, limit):
        return dijkstra(self.seconds, indices=node, limit=limit)

    @lru_cache(maxsize=24)
    def inbound(self, node):
        return dijkstra(self.backwards, indices=node)

    @lru_cache(maxsize=512)
    def path(self, origin, target, limit):
        if origin == target:
            return [origin], 0
        _, parents = dijkstra(self.seconds, indices=origin, limit=limit + 1e-6, return_predecessors=True)
        nodes = [target]
        metres = 0
        while nodes[-1] != origin:
            end = nodes[-1]
            start = int(parents[end])
            if start < 0:
                raise ValueError("A selected route leg has no directed road path.")
            low, high = self.metres.indptr[start:start + 2]
            offset = low + np.searchsorted(self.metres.indices[low:high], end)
            metres += int(self.metres.data[offset])
            nodes.append(start)
        return list(reversed(nodes)), metres

    def location(self, node):
        lat, lon = self.nodes[node].tolist()
        return {"node": node, "lat": lat, "lon": lon}


def number(value, name, lower, upper, integer=False):
    try:
        parsed = int(value) if integer else float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} must be a number between {lower} and {upper}.") from None
    if not lower <= parsed <= upper or integer and float(value) != parsed:
        raise ValueError(f"{name} must be between {lower} and {upper}.")
    return parsed


def scenario_conditions(payload):
    minutes = number(payload.get("minutes", 25), "Delivery deadline", 5, 120)
    factor = TRAFFIC.get(payload.get("traffic", "normal"))
    if factor is None:
        raise ValueError("Traffic must be normal or peak.")
    return math.floor(60 * minutes), factor


def dispatch(site):
    return math.ceil(site["base"] + site["beta"] * site["booked"] / site["capacity"])


def spare(site):
    return site["capacity"] - site["booked"]


def instamart_sites():
    source = Path(__file__).resolve().parent / "dist" / "instamart.json"
    if not source.is_file():
        raise ValueError("The Instamart sample is missing. Choose another placement strategy.")
    records = json.loads(source.read_text(encoding="utf-8-sig"))
    return [
        (site["name"], site["lat"], site["lon"], site["source"], site["sourceUrl"])
        for site in records
    ]


def snap_pin(network, lat, lon, *, within_study_area=False):
    lat = number(lat, "Latitude", -90, 90)
    lon = number(lon, "Longitude", -180, 180)
    if within_study_area and network.bbox:
        south, west, north, east = network.bbox
        if not (south <= lat <= north and west <= lon <= east):
            raise ValueError("Choose a warehouse pin within the Bengaluru study area.")
    node = network.snap(lat, lon)
    if np.linalg.norm(network.xy[node] - np.array([lat * 111195, lon * 108360])) > 300:
        raise ValueError("The pin must be within 300 metres of the road network.")
    return node


def generate_warehouses(network, payload):
    seed = number(payload.get("seed", 2026), "Seed", 0, 2**32 - 1, integer=True)
    mode = payload.get("mode", "planned")
    sample = instamart_sites() if mode == "instamart" else []
    maximum = len(sample) if mode == "instamart" else 24
    if mode == "manual":
        pins = payload.get("pins")
        if not isinstance(pins, list) or not 1 <= len(pins) <= maximum:
            raise ValueError("Pick between 1 and 24 warehouse pins.")
        count = len(pins)
    else:
        count = number(payload.get("warehouseCount", min(16, maximum)), "Warehouse count", 1, maximum, True)
    activity = payload.get("activity", "low")
    if activity not in ("low", "high"):
        raise ValueError("Warehouse activity must be low or high.")
    rng = random.Random(seed)
    planned = [(name, lat, lon, "Planned candidate") for name, lat, lon in PLANNED]
    if mode == "planned":
        candidates = planned
    elif mode == "random":
        candidates = [
            (name, lat + rng.uniform(-.012, .012), lon + rng.uniform(-.012, .012),
             "Seeded locality candidate")
            for name, lat, lon in PLANNED
        ]
        rng.shuffle(candidates)
        candidates += planned
    elif mode == "instamart":
        candidates = sample
    elif mode == "manual":
        candidates = []
        for i, pin in enumerate(pins, 1):
            if not isinstance(pin, list) or len(pin) != 2:
                raise ValueError(f"Warehouse pin {i} must contain latitude and longitude.")
            candidates.append((f"Map warehouse {i}", *pin, "Map-picked candidate"))
    else:
        raise ValueError("Unknown warehouse placement mode.")

    warehouses, used_nodes = [], set()
    for name, lat, lon, source, *source_links in candidates:
        if mode == "manual":
            try:
                node = snap_pin(network, lat, lon, within_study_area=True)
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from None
            if node in used_nodes:
                raise ValueError(f"{name} snaps to the same road node as an earlier pin.")
            used_nodes.add(node)
        else:
            node = network.snap(lat, lon)
            if any(np.linalg.norm(network.xy[node] - network.xy[h["node"]]) < MIN_WAREHOUSE_SPACING
                   for h in warehouses):
                continue
        capacity = rng.randint(38, 48)
        booked = rng.randint(4, 10) if activity == "low" else rng.randint(16, 24)
        warehouses.append({
            "id": f"H{len(warehouses) + 1:02}", "name": name, "source": source,
            "capacity": capacity, "booked": booked, "base": 60, "beta": 150,
            **network.location(node),
        })
        if source_links and source_links[0]:
            warehouses[-1]["sourceUrl"] = source_links[0]
        if len(warehouses) == count:
            break
    if len(warehouses) < count:
        raise ValueError("Too few separated sites on this map. Reduce the warehouse count.")
    return {
        "warehouses": warehouses, "seed": seed, "mode": mode, "activity": activity,
        "spacingKm": None if mode == "manual" else MIN_WAREHOUSE_SPACING / 1000,
    }


def read_points(network, payload, key, limit):
    raw = payload.get(key)
    if not isinstance(raw, list) or len(raw) > limit:
        raise ValueError(f"{key.capitalize()} must be a list of up to {limit} points.")
    output = []
    seen = set()
    for source in raw:
        if not isinstance(source, dict):
            raise ValueError("Each point must be an object.")
        identity = source.get("id")
        if not isinstance(identity, str) or not identity or len(identity) > 60 or identity in seen:
            raise ValueError(f"{key.capitalize()} must have unique IDs.")
        seen.add(identity)
        node = number(source.get("node"), "Road node", 0, len(network.nodes) - 1, integer=True)
        row = {"id": identity, **network.location(node)}
        if key == "warehouses":
            capacity = number(source.get("capacity", 44), "Warehouse capacity", 1, 400, integer=True)
            row.update(
                capacity=capacity, booked=number(source.get("booked", 6), "Bookings", 0, capacity, True),
                base=number(source.get("base", 60), "Dispatch seconds", 0, 600, True),
                beta=number(source.get("beta", 150), "Congestion seconds", 0, 600, True),
            )
        else:
            row.update(
                units=number(source.get("units", 1), "Order units", 1, DRIVER_CAPACITY, True),
                service=number(source.get("service", 60), "Handover seconds", 0, 600, True),
            )
        output.append(row)
    return output


def generate_orders(network, warehouses, payload, deadline, traffic, start, existing, reach):
    seed = number(payload.get("seed", 2027), "Seed", 0, 2**32 - 1, integer=True)
    count = number(payload.get("count", 48), "Order count", 0, 200 - start, integer=True)
    if count and not warehouses:
        raise ValueError("Generate warehouses first.")
    rng = random.Random(seed + start * 200003)
    pools = []
    for warehouse in warehouses:
        node = warehouse["node"]
        remaining = (deadline - dispatch(warehouse) - 120) / traffic
        if remaining < 0 or not spare(warehouse):
            continue
        lengths = network.catchment(node, reach)
        times = network.outbound(node, remaining)
        picks = np.flatnonzero(
            np.isfinite(lengths) & np.isfinite(times)
            & np.isfinite(network.inbound(node)) & (lengths >= 100)
        )
        if len(picks):
            pools.append((warehouse, picks.tolist()))
    if count and not pools:
        raise ValueError("No random addresses fit these settings. Increase the delivery deadline.")
    taken = {point["node"] for point in existing}
    excluded = {warehouse["node"] for warehouse in warehouses}
    orders = []
    for index in range(count):
        while pools:
            pool_index = rng.randrange(len(pools))
            warehouse, choices = pools[pool_index]
            choice = rng.randrange(len(choices))
            node = choices[choice]
            choices[choice] = choices[-1]
            choices.pop()
            if not choices:
                pools.pop(pool_index)
            if node not in taken and node not in excluded:
                break
        else:
            raise ValueError("Too few distinct addresses fit this scenario.")
        taken.add(node)
        orders.append({
            "id": f"P{start + index + 1:03}", **network.location(node),
            "units": rng.choice([1, 1, min(2, spare(warehouse))]),
            "service": rng.choice([60, 90, 120]),
        })
    return {"orders": orders, "seed": seed, "demandSource": "Synthetic road-node addresses"}


def singleton_options(network, warehouses, orders, deadline, traffic, reach=RADIUS_METRES):
    destinations = [order["node"] for order in orders]
    options = {}
    if not orders:
        return options
    for hub, warehouse in enumerate(warehouses):
        origin = warehouse["node"]
        start = dispatch(warehouse)
        if start > deadline:
            continue
        lengths = network.catchment(origin, reach)[destinations]
        times = network.outbound(origin, (deadline - start) / traffic)[destinations]
        returns = network.inbound(origin)[destinations]
        for i, order in enumerate(orders):
            if not (np.isfinite(lengths[i]) and np.isfinite(times[i]) and np.isfinite(returns[i])):
                continue
            eta = start + math.ceil(round(times[i] * traffic, 9)) + order["service"]
            if eta <= deadline and order["units"] <= spare(warehouse):
                options[hub, i] = eta
    return options


def make_solver(seconds):
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_search_workers = 4
    solver.parameters.random_seed = 1
    return solver


def choose_warehouses(network, warehouses, orders, deadline, traffic, reach):
    options = singleton_options(network, warehouses, orders, deadline, traffic, reach)
    missing = [
        order["id"] for i, order in enumerate(orders)
        if not any((hub, i) in options for hub in range(len(warehouses)))
    ]
    result = {"active": [], "assignments": [], "uncovered": missing, "bound": None,
              "eligiblePairs": len(options)}
    if missing:
        return {
            **result, "status": "INFEASIBLE",
            "reason": "Some orders have no eligible on-time single delivery.",
        }
    model = cp_model.CpModel()
    active = [model.new_bool_var(f"open_{i}") for i in range(len(warehouses))]
    x = {(h, i): model.new_bool_var(f"assign_{h}_{i}") for h, i in options}
    for i in range(len(orders)):
        model.add_exactly_one(x[h, i] for h in range(len(warehouses)) if (h, i) in x)
    for h, site in enumerate(warehouses):
        choices = [(variable, orders[i]["units"]) for (hub, i), variable in x.items() if hub == h]
        model.add(sum(variable * units for variable, units in choices) <= spare(site) * active[h])
        model.add(sum(variable for variable, _ in choices) >= active[h])

    weight = deadline * len(orders) + 1
    model.minimize(weight * sum(active) + sum(x[key] * eta for key, eta in options.items()))
    solver = make_solver(8.0)
    status = solver.solve(model)
    result["status"] = solver.status_name(status)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result["active"] = [site["id"] for h, site in enumerate(warehouses) if solver.value(active[h])]
        result["bound"] = math.floor(solver.best_objective_bound / weight)
        if result["bound"] == len(result["active"]):
            result["status"] = "OPTIMAL"
        result["assignments"] = [
            {"orderId": orders[i]["id"], "warehouseId": warehouses[h]["id"], "minutes": eta / 60}
            for (h, i), eta in options.items() if solver.value(x[h, i])
        ]
        result["assignments"].sort(key=lambda record: record["orderId"])
    elif status == cp_model.INFEASIBLE:
        result["reason"] = "Warehouse capacity and delivery deadlines cannot serve all orders."
    else:
        result["reason"] = "The solver stopped before finding a complete assignment."
    return result


@dataclass(frozen=True)
class Trip:
    stops: tuple[int, ...]
    handovers: tuple[int, ...]
    seconds: int


class WarehouseRoutes:
    """Travel matrix and route restrictions for one fixed set of assigned orders."""

    def __init__(self, network, warehouse, orders, deadline, traffic):
        self.warehouse = warehouse
        self.orders = orders
        self.deadline = deadline
        self.delay = dispatch(warehouse)
        self.nodes = [warehouse["node"], *(order["node"] for order in orders)]
        max_leg = max(0, deadline - self.delay) / traffic
        destinations = self.nodes[1:]
        self.legs = {}
        for i, origin in enumerate(self.nodes):
            for j, seconds in enumerate(network.outbound(origin, max_leg)[destinations], 1):
                if i != j and np.isfinite(seconds):
                    self.legs[i, j] = math.ceil(round(seconds * traffic, 9))
        for i, seconds in enumerate(network.inbound(self.nodes[0])[destinations], 1):
            if np.isfinite(seconds):
                self.legs[i, 0] = math.ceil(round(seconds * traffic, 9))

    def trip(self, sequence):
        current, elapsed, load = 0, self.delay, 0
        handovers = []
        for i in sequence:
            order = self.orders[i - 1]
            leg = self.legs.get((current, i))
            if leg is None:
                return None
            elapsed += leg + order["service"]
            load += order["units"]
            if elapsed > self.deadline or load > DRIVER_CAPACITY:
                return None
            handovers.append(elapsed)
            current = i
        back = self.legs.get((current, 0))
        return None if back is None else Trip(tuple(sequence), tuple(handovers), elapsed + back)

    def consolidate_greedily(self):
        trips = []
        for i in range(1, len(self.nodes)):
            insertions = []
            for p, trip in enumerate(trips):
                for j in range(len(trip.stops) + 1):
                    trial = self.trip((*trip.stops[:j], i, *trip.stops[j:]))
                    if trial is not None:
                        insertions.append((trial.seconds - trip.seconds, p, j, trial))
            if insertions:
                _, position, _, trip = min(insertions, key=lambda row: row[:3])
                trips[position] = trip
            else:
                trips.append(self.trip((i,)))
        return trips

    def solve(self, seconds):
        model = cp_model.CpModel()
        n = len(self.orders)
        if n == 1:
            return [self.trip((1,))], 1, True
        earliest = [0, *(self.delay + self.legs[0, i] + o["service"]
                         for i, o in enumerate(self.orders, 1))]
        handovers = [None, *(model.new_int_var(earliest[i], self.deadline, f"eta_{i}")
                             for i in range(1, n + 1))]
        load = [None, *(model.new_int_var(order["units"], DRIVER_CAPACITY, f"load_{i}")
                        for i, order in enumerate(self.orders, 1))]
        arcs = {}
        for (i, j), travel in self.legs.items():
            if i and j:
                if earliest[i] + travel + self.orders[j - 1]["service"] > self.deadline:
                    continue
                if self.orders[i - 1]["units"] + self.orders[j - 1]["units"] > DRIVER_CAPACITY:
                    continue
            chosen = arcs[i, j] = model.new_bool_var(f"take_{i}_{j}")
            if not j:
                continue
            order = self.orders[j - 1]
            model.add(handovers[j] == (handovers[i] if i else self.delay)
                      + travel + order["service"]).only_enforce_if(chosen)
            model.add(load[j] == (load[i] if i else 0)
                      + order["units"]).only_enforce_if(chosen)
        model.add_multiple_circuit((i, j, take) for (i, j), take in arcs.items())
        drivers = sum(take for (i, _), take in arcs.items() if i == 0)
        bound = math.ceil(sum(order["units"] for order in self.orders) / DRIVER_CAPACITY)
        model.add(drivers >= bound)
        latest = model.new_int_var(0, self.deadline, "latest_handover")
        model.add_max_equality(latest, handovers[1:])
        travel_weight = 2 * n * max(self.legs.values()) + self.delay * n + 1
        driver_weight = travel_weight * (self.deadline + 1)
        model.minimize(
            (driver_weight + self.delay) * drivers + travel_weight * latest
            + sum(take * self.legs[key] for key, take in arcs.items())
        )
        # Hint a feasible insertion plan and retain it if the solver times out.
        fallback = self.consolidate_greedily()
        hint_edges = set()
        for route in fallback:
            current = 0
            running_load = 0
            for stop, eta in zip(route.stops, route.handovers):
                hint_edges.add((current, stop))
                current = stop
                running_load += self.orders[stop - 1]["units"]
                model.add_hint(handovers[stop], eta)
                model.add_hint(load[stop], running_load)
            hint_edges.add((current, 0))
        for key, take in arcs.items():
            model.add_hint(take, int(key in hint_edges))
        model.add_hint(latest, max(trip.handovers[-1] for trip in fallback))

        solver = make_solver(seconds)
        status = solver.solve(model)
        if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL, cp_model.UNKNOWN):
            raise RuntimeError(f"Driver model returned {solver.status_name(status)} with a feasible hint.")
        if status in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            successors = {i: j for (i, j), take in arcs.items() if i and solver.value(take)}
            result = []
            for (i, j), take in arcs.items():
                if i or not solver.value(take):
                    continue
                stops = [j]
                while successors[stops[-1]]:
                    stops.append(successors[stops[-1]])
                result.append(self.trip(stops))
            if self.plan_score(result) < self.plan_score(fallback):
                fallback = result
        bound = max(bound, math.floor(solver.best_objective_bound / driver_weight))
        return fallback, bound, len(fallback) == bound

    @staticmethod
    def plan_score(routes):
        return len(routes), max(t.handovers[-1] for t in routes), sum(t.seconds for t in routes)



class RouteMetrics:
    """Use one fastest path for the geometry and distance displayed per leg."""

    def __init__(self, network, traffic):
        self.network = network
        self.traffic = traffic
        self.paths = {}

    def route(self, group, trip, geometry=False):
        points = []
        metres = 0
        origin = 0
        for target in (*trip.stops, 0):
            key = (group.nodes[origin], group.nodes[target])
            if key not in self.paths:
                self.paths[key] = self.network.path(*key, group.legs[origin, target] / self.traffic)
            nodes, distance = self.paths[key]
            if geometry:
                points.extend(nodes if not points else nodes[1:])
            metres += distance
            origin = target
        return {
            "warehouseId": group.warehouse["id"],
            "orderIds": [group.orders[i - 1]["id"] for i in trip.stops],
            "points": self.network.nodes[points].tolist(),
            "etas": [value / 60 for value in trip.handovers],
            "units": sum(group.orders[i - 1]["units"] for i in trip.stops),
            "km": metres / 1000, "minutes": trip.seconds / 60,
        }


def summarize(routes, assumptions, unserved=()):
    km = sum(route["km"] for route in routes)
    minutes = sum(route["minutes"] for route in routes)
    hubs = len({route["warehouseId"] for route in routes})
    liters = km / assumptions["mileage"]
    fuel = liters * assumptions["fuelPrice"]
    driver = minutes / 60 * assumptions["driverRate"]
    warehouse = hubs * assumptions["warehouseCost"]
    return {
        "drivers": len(routes), "km": km, "minutes": minutes, "hubs": hubs,
        "latestMinutes": max((max(route["etas"]) for route in routes), default=0),
        "fuelLiters": liters, "fuelCost": fuel, "driverCost": driver, "warehouseCost": warehouse,
        "cost": fuel + driver + warehouse,
        "served": sum(len(route["orderIds"]) for route in routes), "unserved": list(unserved),
    }


def verify_assignment(result, warehouses, orders, singleton):
    if not isinstance(result, dict) or result.get("status") not in ("OPTIMAL", "FEASIBLE"):
        raise ValueError("Run a feasible warehouse assignment first.")
    by_hub = {site["id"]: i for i, site in enumerate(warehouses)}
    by_order = {point["id"]: i for i, point in enumerate(orders)}
    assignments = result.get("assignments")
    if not isinstance(assignments, list):
        raise ValueError("Invalid warehouse assignment.")
    allocated = set()
    groups = defaultdict(list)
    for row in assignments:
        if not isinstance(row, dict):
            raise ValueError("Invalid warehouse assignment row.")
        h = by_hub.get(row.get("warehouseId"))
        i = by_order.get(row.get("orderId"))
        if h is None or i is None or (h, i) not in singleton or i in allocated:
            raise ValueError("The assignment is stale or includes an ineligible order.")
        groups[h].append(i)
        allocated.add(i)
    if len(allocated) != len(orders):
        raise ValueError("The warehouse assignment must cover every order.")
    for h, indices in groups.items():
        if sum(orders[i]["units"] for i in indices) > spare(warehouses[h]):
            raise ValueError("The warehouse assignment exceeds spare capacity.")
    return groups


def nearest_assignment(singleton, warehouses, orders):
    remaining = [spare(warehouse) for warehouse in warehouses]
    groups = defaultdict(list)
    unserved = []
    for i, order in enumerate(orders):
        candidates = [
            (singleton[h, i], warehouses[h]["id"], h) for h in range(len(warehouses))
            if (h, i) in singleton and order["units"] <= remaining[h]
        ]
        if candidates:
            _, _, h = min(candidates)
            remaining[h] -= order["units"]
            groups[h].append(i)
        else:
            unserved.append(order["id"])
    return groups, unserved


def optimize_routes(network, warehouses, orders, deadline, traffic, payload, reach):
    assumptions = {
        key: number(payload.get(key, default), key, .1 if key == "mileage" else 0, 10000)
        for key, default in COST_DEFAULTS.items()
    }
    singleton = singleton_options(network, warehouses, orders, deadline, traffic, reach)
    assignment = verify_assignment(payload.get("assignment"), warehouses, orders, singleton)
    nearest, missed = nearest_assignment(singleton, warehouses, orders)
    metrics = RouteMetrics(network, traffic)
    optimized, baseline, nearest_singles, nearest_multi = [], [], [], []
    groups = {}

    def matrix(h, indices):
        key = h, tuple(sorted(indices))
        if key not in groups:
            groups[key] = WarehouseRoutes(
                network, warehouses[h], [orders[i] for i in key[1]], deadline, traffic
            )
        return groups[key]

    lower_bound = 0
    exact = True
    solver_budget = number(payload.get("solverSeconds", 8), "Solver seconds", .01, 30)
    total = len(orders) or 1
    for h, indices in sorted(assignment.items()):
        group = matrix(h, indices)
        routes, bound, optimal = group.solve(max(.05, solver_budget * len(indices) / total))
        lower_bound += bound
        exact &= optimal
        for trip in routes:
            route = metrics.route(group, trip, geometry=True)
            optimized.append({"id": f"R{len(optimized) + 1:02}", **route})
        baseline.extend(metrics.route(group, group.trip((i,))) for i in range(1, len(group.nodes)))

    for h, indices in sorted(nearest.items()):
        group = matrix(h, indices)
        nearest_singles.extend(metrics.route(group, group.trip((i,))) for i in range(1, len(group.nodes)))
        nearest_multi.extend(metrics.route(group, trip) for trip in group.consolidate_greedily())

    base_stats = summarize(baseline, assumptions)
    optimized_stats = summarize(optimized, assumptions)
    return {
        "status": "OPTIMAL" if exact else "FEASIBLE", "bound": lower_bound,
        "candidatesComplete": True, "routes": optimized, "baseline": base_stats,
        "optimized": optimized_stats,
        "nearestBaseline": summarize(nearest_singles, assumptions, missed),
        "nearestConsolidated": summarize(nearest_multi, assumptions, missed),
        "savings": base_stats["cost"] - optimized_stats["cost"], "assumptions": assumptions,
    }


def manual_order(network, warehouses, raw, start, deadline, traffic, reach):
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValueError("Supply a map pin and address.")
    lat, lon, address = raw
    if not isinstance(address, str) or not address.strip() or len(address) > 500:
        raise ValueError("Enter an address up to 500 characters.")
    node = snap_pin(network, lat, lon)
    order = {
        "id": f"P{start + 1:03}", **network.location(node), "units": 1,
        "service": 60, "raw": address, "clean": normalize(address)["clean"],
        "address": " ".join(address.split()), "source": "Confirmed map pin",
    }
    if not singleton_options(network, warehouses, [order], deadline, traffic, reach):
        raise ValueError("No warehouse can reach this address within the road limit and deadline.")
    return order


def run_phase(network, payload):
    if not isinstance(payload, dict):
        raise ValueError("Scenario must be an object.")
    started = time.monotonic()
    phase = number(payload.get("phase"), "Phase", 1, 4, True)
    if phase == 1:
        result = generate_warehouses(network, payload)
    else:
        warehouses = read_points(network, payload, "warehouses", 24)
        deadline, traffic = scenario_conditions(payload)
        reach = math.floor(number(payload.get("reachKm", 5), "Maximum road reach", 1, 30) * 1000)
        if phase == 2:
            result = generate_demand(network, warehouses, payload, deadline, traffic, reach)
        else:
            orders = read_points(network, payload, "orders", 200)
            # A looser deadline can leave an old solution feasible but no longer minimal.
            inputs = [network.snapshot, warehouses, orders, deadline, traffic]
            if reach != RADIUS_METRES:  # Keep saved assignments at the original 5 km setting valid.
                inputs.append(reach)
            revision = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
            if phase == 3:
                result = choose_warehouses(network, warehouses, orders, deadline, traffic, reach)
                result["revision"] = revision
            else:
                assignment = payload.get("assignment")
                if not isinstance(assignment, dict) or assignment.get("revision") != revision:
                    raise ValueError("The assignment is stale. Solve warehouse placement again.")
                result = optimize_routes(network, warehouses, orders, deadline, traffic, payload, reach)
    return {**result, "elapsedSeconds": time.monotonic() - started}


def generate_demand(network, warehouses, payload, deadline, traffic, reach):
    existing = read_points(network, payload, "orders", 200) if "orders" in payload else []
    start = number(payload.get("start", len(existing)), "Existing order count", 0, 200, True)
    if existing and len(existing) != start:
        raise ValueError("Existing order count does not match the supplied orders.")
    if payload.get("manual") is not None:
        if start >= 200:
            raise ValueError("The order limit is 200.")
        order = manual_order(network, warehouses, payload["manual"], start, deadline, traffic, reach)
        if any(order["node"] == point["node"] for point in existing):
            raise ValueError("An order is already present at this road pin.")
        return {"orders": [order], "demandSource": "Confirmed map pin"}
    return generate_orders(network, warehouses, payload, deadline, traffic, start, existing, reach)
