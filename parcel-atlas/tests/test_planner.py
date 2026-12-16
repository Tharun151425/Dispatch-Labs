"""Exact fixtures for the native delivery planner."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planner import RoadNetwork, run_phase


def road_fixture(positions, arcs=None):
    nodes = [[12.9, 77.6 + value / 1000] for value in positions]
    if arcs is None:
        arcs = [(i, j) for i in range(len(nodes)) for j in range(len(nodes)) if i != j]
    edges = [[i, j, abs(positions[i] - positions[j]) * 300, "residential"] for i, j in arcs]
    return RoadNetwork({"nodes": nodes, "edges": edges})


def warehouse(node=0, identity="H01", capacity=4):
    return {"id": identity, "node": node, "capacity": capacity, "booked": 0, "base": 60, "beta": 0}


def order(node, units=1):
    return {"id": f"P{node:03}", "node": node, "units": units, "service": 60}


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.network = road_fixture([0, 2, 3, 4, -5])
        self.payload = {
            "warehouses": [warehouse()], "orders": [order(node) for node in range(1, 5)],
        }

    def plan(self, network, payload, deadline):
        scenario = {"minutes": deadline, **payload}
        selected = run_phase(network, {"phase": 3, **scenario})
        self.assertEqual(selected["status"], "OPTIMAL")
        routes = run_phase(network, {"phase": 4, "assignment": selected, **scenario})
        self.assertEqual(routes["status"], "OPTIMAL")
        return selected, routes

    def test_four_stop_oracle_requires_two_drivers(self):
        selected, plan = self.plan(self.network, self.payload, 10)
        self.assertEqual(selected["active"], ["H01"])
        self.assertEqual(selected["bound"], 1)
        self.assertEqual(plan["bound"], 2)
        self.assertEqual(plan["optimized"]["drivers"], 2)
        self.assertEqual(plan["baseline"]["drivers"], 4)
        self.assertEqual(plan["optimized"]["served"], 4)
        self.assertAlmostEqual(plan["optimized"]["km"], 5.4)
        self.assertAlmostEqual(plan["optimized"]["minutes"], 24)
        self.assertAlmostEqual(plan["optimized"]["cost"], 149.5)
        self.assertGreater(plan["savings"], 0)
        dropoffs = [eta for route in plan["routes"] for eta in route["etas"]]
        self.assertEqual(sorted(dropoffs), [4, 6, 7, 8])
        for route in plan["routes"]:
            self.assertEqual(route["points"][0], route["points"][-1])

    def test_four_stop_oracle_accepts_handover_at_deadline(self):
        _, plan = self.plan(self.network, self.payload, 18)
        self.assertEqual(plan["bound"], 1)
        self.assertEqual(plan["routes"][0]["etas"][-1], 18)
        self.assertEqual(plan["routes"][0]["minutes"], 23)
        self.assertAlmostEqual(plan["routes"][0]["km"], 5.4)

    def test_four_stop_oracle_identifies_uncovered_address(self):
        selected = run_phase(self.network, {"phase": 3, "minutes": 6, **self.payload})
        self.assertEqual(selected["status"], "INFEASIBLE")
        self.assertEqual(selected["uncovered"], ["P004"])

    def test_two_sites_allow_coverage_when_either_lacks_capacity(self):
        payload = {
            **self.payload,
            "warehouses": [warehouse(capacity=2), warehouse(2, "H02", capacity=2)],
        }
        selected, _ = self.plan(self.network, payload, 30)
        self.assertCountEqual(selected["active"], ["H01", "H02"])

    def test_route_capacity_is_independent_of_warehouse_capacity(self):
        payload = {
            "warehouses": [warehouse(capacity=20)],
            "orders": [order(node, units=3) for node in range(1, 5)],
        }
        _, plan = self.plan(self.network, payload, 35)
        self.assertEqual(plan["optimized"]["drivers"], 2)
        self.assertTrue(all(route["units"] <= 8 for route in plan["routes"]))

    def test_inbound_route_must_follow_one_way_edges(self):
        network = road_fixture([0, 1, 2], [(0, 1), (1, 2), (2, 0)])
        _, plan = self.plan(network, {"warehouses": [warehouse()], "orders": [order(1)]}, 10)
        self.assertEqual(plan["routes"][0]["etas"], [3])
        self.assertAlmostEqual(plan["routes"][0]["km"], 1.2)
        self.assertEqual(plan["routes"][0]["points"], network.nodes[[0, 1, 2, 0]].tolist())

    def test_missing_return_blocks_assignment(self):
        network = road_fixture([0, 1], [(0, 1)])
        result = run_phase(network, {"phase": 3, "warehouses": [warehouse()], "orders": [order(1)]})
        self.assertEqual(result["status"], "INFEASIBLE")

    def test_empty_wave(self):
        _, plan = self.plan(self.network, {"warehouses": [], "orders": []}, 20)
        self.assertEqual(plan["optimized"]["cost"], 0)
        self.assertEqual(plan["bound"], 0)

    def test_replays_random_append_and_prevents_duplicate_manual_pin(self):
        payload = {"phase": 2, "warehouses": [warehouse()], "count": 2, "seed": 7}
        first = run_phase(self.network, payload)["orders"]
        self.assertEqual(first, run_phase(self.network, payload)["orders"])
        extra = run_phase(self.network, {**payload, "orders": first, "count": 1})["orders"][0]
        self.assertEqual(extra["id"], "P003")
        self.assertNotIn(extra["node"], {point["node"] for point in first})
        with self.assertRaisesRegex(ValueError, "already present"):
            run_phase(self.network, {
                **payload, "orders": first,
                "manual": [first[0]["lat"], first[0]["lon"], "Address 1"],
            })

    def test_looser_deadline_also_requires_new_assignment(self):
        assignment = run_phase(self.network, {"phase": 3, "minutes": 10, **self.payload})
        with self.assertRaisesRegex(ValueError, "stale"):
            run_phase(self.network, {
                "phase": 4, "minutes": 30, "assignment": assignment, **self.payload,
            })

    def test_longer_deadline_can_reduce_warehouses_when_reach_allows(self):
        network = road_fixture([0, 10, 1, 9])
        payload = {"phase": 3, "warehouses": [warehouse(), warehouse(1, "H02")],
                   "orders": [order(2), order(3)]}
        short = run_phase(network, {**payload, "minutes": 5})
        long = run_phase(network, {**payload, "minutes": 120})
        self.assertEqual((len(short["active"]), len(long["active"])), (2, 1))
        self.assertEqual((short["eligiblePairs"], long["eligiblePairs"]), (2, 4))
        with self.assertRaisesRegex(ValueError, "120"):
            run_phase(network, {**payload, "minutes": 121})

    def test_road_reach_is_independent_and_invalidates_assignment(self):
        network = road_fixture([0, 20, 1, 19])
        scenario = {"warehouses": [warehouse(), warehouse(1, "H02")],
                    "orders": [order(2), order(3)], "minutes": 120}
        short_reach = run_phase(network, {**scenario, "phase": 3})
        wider = {**scenario, "reachKm": 10}
        wide_reach = run_phase(network, {**wider, "phase": 3})
        self.assertEqual((len(short_reach["active"]), len(wide_reach["active"])), (2, 1))
        with self.assertRaisesRegex(ValueError, "stale"):
            run_phase(network, {**wider, "phase": 4, "assignment": short_reach})
        routes = run_phase(network, {**wider, "phase": 4, "assignment": wide_reach})
        self.assertEqual(routes["optimized"]["served"], 2)

    def test_map_warehouses_snap_without_the_automatic_spacing_rule(self):
        pins = self.network.nodes[[0, 1]].tolist()
        request = {"phase": 1, "mode": "manual", "pins": pins, "warehouseCount": 16}
        result = run_phase(self.network, request)
        self.assertEqual([h["node"] for h in result["warehouses"]], [0, 1])
        self.assertEqual(result["warehouses"], run_phase(self.network, request)["warehouses"])
        self.assertIsNone(result["spacingKm"])
        with self.assertRaisesRegex(ValueError, "same road node"):
            run_phase(self.network, {**request, "pins": [pins[0], pins[0]]})
        with self.assertRaisesRegex(ValueError, "within 300 metres"):
            run_phase(self.network, {**request, "pins": [[13.9, 77.6]]})
        with self.assertRaisesRegex(ValueError, "between 1 and 24"):
            run_phase(self.network, {**request, "pins": []})

    def test_phase_four_rejects_stale_assignment(self):
        assignment = run_phase(self.network, {"phase": 3, "minutes": 10, **self.payload})
        with self.assertRaisesRegex(ValueError, "stale"):
            run_phase(self.network, {
                "phase": 4, "minutes": 5, "assignment": assignment, **self.payload,
            })


if __name__ == "__main__":
    unittest.main()
