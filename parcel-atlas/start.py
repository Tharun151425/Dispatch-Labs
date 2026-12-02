"""Start the classroom site and native Python planner. No packages or internet required."""
import json
import sys
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Timer

DIST=Path(__file__).resolve().parent/"dist"
sys.path.insert(0,str(DIST))
from engine import Network, action
network=Network(json.loads((DIST/"graph.json").read_text(encoding="utf-8-sig")))
class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path!="/api/action":return self.send_error(404)
        try:
            size=int(self.headers.get("Content-Length",0))
            if size>200000:raise ValueError("Scenario exceeds size limit")
            p=json.loads(self.rfile.read(size))
            if not 0<=int(p.get("count",0))<=200:raise ValueError("Count must be between 0 and 200")
            result={"result":action(network,p)};status=200
        except Exception as exc:result={"error":str(exc)};status=422
        raw=json.dumps(result).encode()
        self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path=="/api/native":
            self.send_response(200);self.send_header("Content-Type","text/plain");self.end_headers();self.wfile.write(b"parcel-atlas-native");return
        super().do_GET()
if __name__=="__main__":
    port=int(sys.argv[1]) if len(sys.argv)>1 else 8750
    server=ThreadingHTTPServer(("127.0.0.1",port),partial(Handler,directory=str(DIST)))
    url=f"http://127.0.0.1:{port}/"
    print(url,flush=True)
    if "--no-browser" not in sys.argv:Timer(.5,lambda:webbrowser.open(url)).start()
    server.serve_forever()
