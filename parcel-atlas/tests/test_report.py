import re
import unittest

from report import scenario_pdf


def completed_wave(count=1):
    warehouse = {"id": "H01", "lat": 12.95, "lon": 77.60, "name": "Test Warehouse"}
    orders, assignments, routes = [], [], []
    for index in range(count):
        stop = {"id": f"P{index + 1:03}", "lat": 12.94 + index / 10000, "lon": 77.61}
        orders.append(stop)
        assignments.append({"orderId": stop["id"], "warehouseId": warehouse["id"]})
        hub_point = [warehouse["lat"], warehouse["lon"]]
        routes.append({
            "warehouseId": warehouse["id"], "orderIds": [stop["id"]],
            "points": [hub_point, [stop["lat"], stop["lon"]], hub_point],
            "etas": [25], "minutes": 45, "km": 5,
        })
    comparison = {
        "drivers": count, "served": count, "km": 5 * count, "minutes": 45 * count,
        "latestMinutes": 25, "fuelCost": 10 * count, "driverCost": 30 * count,
        "warehouseCost": 100, "cost": 40 * count + 100,
    }
    return {
        "format": "dispatch-lab-planner", "version": 1,
        "scenario": {
            "placement": {"mode": "manual", "warehouses": [warehouse]},
            "demand": {"minutes": 120, "reachKm": 30, "traffic": "normal", "orders": orders},
            "assignment": {
                "active": [warehouse["id"]], "assignments": assignments, "status": "OPTIMAL", "bound": 1,
            },
            "routing": {
                "status": "OPTIMAL", "bound": count, "routes": routes, "baseline": comparison,
                "optimized": comparison,
                "assumptions": {"fuelPrice": 100, "mileage": 40, "driverRate": 90, "warehouseCost": 100},
            },
        },
    }


class ScenarioReportTest(unittest.TestCase):
    def test_two_page_report_for_old_export(self):
        payload = completed_wave()
        del payload["scenario"]["demand"]["reachKm"]
        report = scenario_pdf(payload)
        self.assertTrue(report.startswith(b"%PDF-"))
        self.assertEqual(len(re.findall(rb"/Type /Page\b", report)), 2)

    def test_maximum_wave_paginates(self):
        report = scenario_pdf(completed_wave(200))
        self.assertGreater(len(re.findall(rb"/Type /Page\b", report)), 2)

    def test_rejects_stale_routes(self):
        payload = completed_wave()
        payload["scenario"]["routing"]["routes"][0]["orderIds"] = ["P999"]
        with self.assertRaisesRegex(ValueError, "do not match"):
            scenario_pdf(payload)

    def test_rejects_handover_after_deadline(self):
        payload = completed_wave()
        payload["scenario"]["demand"]["minutes"] = 20
        with self.assertRaisesRegex(ValueError, "handover time"):
            scenario_pdf(payload)
