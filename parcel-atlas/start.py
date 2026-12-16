"""Serve the static planner and its native CP-SAT API on localhost."""
import argparse
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Timer
import webbrowser

from types import SimpleNamespace

from dist.engine import action, normalize
from planner import RoadNetwork, run_phase
from report import scenario_pdf


DIST = Path(__file__).resolve().parent / "dist"


@lru_cache(maxsize=1)
def legacy_network():
    sys.path.insert(0, str(DIST))
    from engine import Network, action
    return Network(json.loads((DIST / "graph.json").read_text(encoding="utf-8-sig"))), action


class Handler(SimpleHTTPRequestHandler):
    network = None

    def send_json(self, body, status=200):
        raw = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path not in ("/api/action", "/api/planner", "/api/report"):
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", 0))
            size_limit = 8 * 1024 * 1024 if self.path == "/api/report" else 200000
            if not 1 <= size <= size_limit:
                raise ValueError("Scenario must have a body within the size limit.")
            payload = json.loads(self.rfile.read(size))
            if self.path == "/api/report":
                result = scenario_pdf(payload)
            elif self.path == "/api/planner":
                result = run_phase(self.network, payload)
            elif payload.get("op") == "import":
                # Reuse the original provenance checks with the fast metro spatial index.
                adapter = SimpleNamespace(data={"bbox": self.network.bbox},
                                          nearest=self.network.snap, nodes=self.network.nodes)
                result = action(adapter, {"op": "import", "rows": payload.get("rows")})
                for hub in result["hubs"]:
                    hub.update(self.network.location(hub["node"]), sourceUrl=hub["provenance"]["url"])
            elif payload.get("op") == "normalize":
                raw = payload.get("raw")
                if not isinstance(raw, str) or not raw.strip() or len(raw) > 500:
                    raise ValueError("Enter an address up to 500 characters.")
                result = normalize(raw)
            else:
                if not 0 <= int(payload.get("count", 0)) <= 200:
                    raise ValueError("Count must be between 0 and 200.")
                network, legacy_action = legacy_network()
                result = legacy_action(network, payload)
        except (ValueError, AttributeError, TypeError, OverflowError) as exc:
            self.send_json({"error": str(exc)}, 422)
        except Exception as exc:
            self.log_error("Planner failure: %r", exc)
            self.send_json({"error": "The planner failed. See the server console for details."}, 500)
        else:
            if self.path == "/api/report":
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", 'attachment; filename="dispatch-lab-report.pdf"')
                self.send_header("Content-Length", str(len(result)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(result)
            else:
                self.send_json({"result": result})

    def do_GET(self):
        if self.path == "/api/native":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"parcel-atlas-native")
        else:
            super().do_GET()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", nargs="?", type=int, default=8750)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    Handler.network = RoadNetwork(json.loads((DIST / "graph.json").read_text(encoding="utf-8-sig")))
    handler = partial(Handler, directory=str(DIST))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if not args.no_browser:
            Timer(.5, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
