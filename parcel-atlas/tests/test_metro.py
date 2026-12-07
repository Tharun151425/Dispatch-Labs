"""Integration checks against the bundled OSM snapshot and saved scenarios."""
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from planner import RoadNetwork, run_phase

DIST = ROOT / "dist"


class MetroTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (DIST / "graph.json").read_bytes()
        cls.digest = hashlib.sha256(raw).hexdigest()
        cls.network = RoadNetwork(json.loads(raw))

    def test_presets(self):
        for mode, count in (("planned", 24), ("random", 24), ("instamart", 11)):
            payload = dict(phase=1, mode=mode, warehouseCount=count, seed=375)
            hubs = run_phase(self.network, payload)["warehouses"]
            self.assertEqual(len(hubs), count)
            self.assertEqual(hubs, run_phase(self.network, payload)["warehouses"])
            for i, hub in enumerate(hubs):
                if mode == "instamart":
                    self.assertTrue(hub["sourceUrl"].startswith("https://"))
                for other in hubs[:i]:
                    self.assertGreaterEqual(math.hypot(
                        (hub["lat"] - other["lat"]) * 111195,
                        (hub["lon"] - other["lon"]) * 108360), 2850)
        with self.assertRaises(ValueError):
            run_phase(self.network, dict(phase=1, mode="instamart", warehouseCount=12))

    def test_saved_waves_and_costs(self):
        for status in ("optimal", "infeasible"):
            wave = json.loads((DIST / f"{status}.json").read_bytes())
            a = run_phase(self.network, dict(wave, phase=3))
            self.assertEqual(a["status"], status.upper())
            if status == "optimal":
                r = run_phase(self.network, dict(wave, phase=4, assignment=a))
                for key in ("baseline", "optimized"):
                    m = r[key]
                    self.assertAlmostEqual(m["cost"], m["km"] * 2.5 + m["minutes"] * 1.5 + m["hubs"] * 100)
                self.assertEqual(r["baseline"]["drivers"], len(wave["orders"]))
                self.assertAlmostEqual(r["savings"], r["baseline"]["cost"] - r["optimized"]["cost"])

    def test_evaluation_matrix(self):
        report = json.loads((DIST / "evaluation.json").read_bytes())
        self.assertEqual(report["graphSHA256"], self.digest)
        keys = ("seed", "count", "traffic", "minutes", "activity")
        self.assertEqual(len({tuple(r[k] for k in keys) for r in report["runs"]}), 144)
        for row in report["runs"]:
            if "optimized" in row:
                self.assertEqual(row["optimized"]["served"], row["count"])
                self.assertLessEqual(row["latest"], row["minutes"])
                self.assertLessEqual(row["driverBound"], row["optimized"]["drivers"])
