import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.graph import RoadGraph
from app.main import Settings, create_app

ROOT = Path(__file__).resolve().parents[1]
GRAPH_DIR = ROOT / "data" / "graph"
SITES_DIR = ROOT / "data" / "sites"
FIXTURE = Path(__file__).parent / "fixtures" / "small-graph.json"


@pytest.fixture(scope="session")
def small_graph() -> RoadGraph:
    return RoadGraph(json.loads(FIXTURE.read_text(encoding="utf-8")))


@pytest.fixture(scope="session")
def tiny_graph() -> RoadGraph:
    """Hand-made three-node line: A(0 m) - B(1000 m) - C(5000 m), two-way, plus one-way C->D."""
    return RoadGraph({
        "bbox": [12.90, 77.50, 13.00, 77.70],
        "nodes": [[12.95, 77.60], [12.95, 77.60922], [12.95, 77.64611], [12.951, 77.64611]],
        "edges": [[0, 1, 1000, "primary"], [1, 0, 1000, "primary"], [1, 2, 4000, "residential"],
                  [2, 1, 4000, "residential"], [2, 3, 111, "residential"]],
        "places": [["West", 12.95, 77.60], ["East", 12.95, 77.646]],
    })


def make_client(tmp_path, sites_dir=SITES_DIR) -> TestClient:
    return TestClient(create_app(Settings(graph_dir=GRAPH_DIR, sites_dir=sites_dir,
                                          db_path=str(tmp_path / "test.sqlite3"), frontend_dir=None)))


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    return make_client(tmp_path_factory.mktemp("db"))
