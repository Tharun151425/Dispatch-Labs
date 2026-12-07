"""Dispatch Lab API · Phase 1: pinned map, candidate sites and scenario revisions."""
from __future__ import annotations

import copy
import gzip
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import sites
from .graph import RoadGraph
from .schemas import AddHub, CreateScenario, EditHub, HubSource, Rename, ReplaceHubs, Restore, SnapRequest
from .store import Conflict, NotFound, Store

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Settings:
    graph_dir: Path = field(default_factory=lambda: Path(os.environ.get("DISPATCH_GRAPH_DIR", ROOT / "data" / "graph")))
    sites_dir: Path = field(default_factory=lambda: Path(os.environ.get("DISPATCH_SITES_DIR", ROOT / "data" / "sites")))
    db_path: Path | str = field(default_factory=lambda: os.environ.get("DISPATCH_DB", str(ROOT / "var" / "dispatch.sqlite3")))
    frontend_dir: Path | None = field(default_factory=lambda: ROOT.parent / "frontend" / "dist")


def error(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


class Layer:
    """A display file served gzipped with an ETag taken from the manifest checksum."""

    def __init__(self, path: Path, sha: str):
        self.body = gzip.compress(path.read_bytes(), 6)
        self.etag = f'"{sha[:20]}"'

    def respond(self, request: Request) -> Response:
        headers = {"ETag": self.etag, "Cache-Control": "no-cache"}
        if request.headers.get("if-none-match") == self.etag:
            return Response(status_code=304, headers=headers)
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(self.body, media_type="application/json", headers={**headers, "Content-Encoding": "gzip"})
        return Response(gzip.decompress(self.body), media_type="application/json", headers=headers)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    manifest_path = cfg.graph_dir / "manifest.json"
    if not manifest_path.exists():
        raise RuntimeError(f"{manifest_path} not found. Run `python -m tools.prepare_graph` first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    graph = RoadGraph.load(cfg.graph_dir / "graph.json", manifest["files"]["graph.json"]["sha256"])
    layers = {name: Layer(cfg.graph_dir / f"{name}.json", manifest["files"][f"{name}.json"]["sha256"])
              for name in ("basemap", "context") if f"{name}.json" in manifest["files"]}
    generator = sites.SiteGenerator(graph)
    catalog = sites.SourceCatalog(cfg.sites_dir)
    store = Store(cfg.db_path)
    versions = {"graph": manifest["graph_version"], "graph_sha256": graph.sha256,
                "boundary": manifest["boundary_version"], "generator": sites.GENERATOR_VERSION,
                "profile": sites.PROFILE["version"]}

    app = FastAPI(title="Dispatch Lab API", version="0.1.0")
    app.state.graph, app.state.store, app.state.manifest = graph, store, manifest

    def build_hubs(src: HubSource) -> tuple[list[dict], dict]:
        if src.mode == "empty":
            return [], {"kind": "manual", "rejected": []}
        if src.mode == "random":
            try:
                hubs = generator.generate(src.seed, src.count)
            except ValueError as exc:
                raise error(422, "generation_failed", str(exc)) from None
            return hubs, {"kind": "synthetic", "seed": src.seed, "count": src.count,
                          "streams": sites.streams(src.seed), "rejected": []}
        if src.mode == "curated":
            try:
                rows, sha = catalog.load(src.source_name)
            except FileNotFoundError as exc:
                raise error(404, "source_not_found", str(exc)) from None
            name = src.source_name
        else:
            rows, sha, name = src.rows, None, "upload"
        try:
            hubs, rejected = sites.import_sites(graph, rows)
        except ValueError as exc:
            raise error(422, "invalid_import", str(exc)) from None
        for r in rejected:
            r["message"] = sites.REASONS.get(r["reason"], r["reason"])
        if not hubs:
            raise error(422, "no_valid_sites", "No row passed validation inside the study area.", rejected=rejected)
        return hubs, {"kind": "curated" if src.mode == "curated" else "upload", "name": name,
                      "sha256": sha, "rows": len(rows), "rejected": rejected}

    def snapshot(hubs, source, seed) -> dict:
        return {"seed": seed, "versions": versions, "source": source, "hubs": hubs, "orders": [],
                "boundary": manifest["boundary"]}

    def respond(snap: dict, status: int = 200) -> JSONResponse:
        return JSONResponse(snap, status_code=status)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "versions": versions, "counts": manifest["counts"],
                "attribution": manifest["attribution"], "license": manifest["license"],
                "license_url": manifest["license_url"], "osm_snapshot": manifest["input"]["osm_snapshot"]}

    @app.get("/api/map/manifest")
    def map_manifest():
        return manifest

    @app.get("/api/map/profile")
    def profile():
        return {"generator": sites.GENERATOR_VERSION, "profile": sites.PROFILE,
                "import_roles": sorted(sites.IMPORT_ROLES), "reasons": sites.REASONS}

    @app.get("/api/map/{layer}")
    def map_layer(layer: str, request: Request):
        if layer not in layers:
            raise error(404, "layer_not_found", f"No map layer '{layer}'.")
        return layers[layer].respond(request)

    @app.get("/api/sources")
    def sources():
        return {"directory_present": cfg.sites_dir.is_dir(), "sources": catalog.list()}

    @app.post("/api/scenarios", status_code=201)
    def create(body: CreateScenario):
        hubs, source = build_hubs(body.hubs)
        seed = body.hubs.seed if body.hubs.mode == "random" else None
        title = body.title or (f"Seed {seed}" if seed else "Blank map" if body.hubs.mode == "empty"
                               else f"Imported · {source['name']}")
        snap = store.create(title, f"create:{body.hubs.mode}", snapshot(hubs, source, seed))
        snap["latest_revision"] = 1
        return respond(snap, 201)

    @app.get("/api/scenarios")
    def list_scenarios(limit: int = 20):
        return {"scenarios": store.list(max(1, min(limit, 100)))}

    @app.get("/api/scenarios/{sid}")
    def get(sid: str, revision: int | None = None):
        try:
            return store.get(sid, revision)
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} revision {revision or 'latest'} not found.") from None

    @app.patch("/api/scenarios/{sid}")
    def rename(sid: str, body: Rename):
        try:
            store.rename(sid, body.title.strip())
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} not found.") from None
        return {"id": sid, "title": body.title.strip()}

    @app.delete("/api/scenarios/{sid}", status_code=204)
    def delete_scenario(sid: str):
        try:
            store.delete(sid)
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} not found.") from None
        return Response(status_code=204)

    @app.get("/api/scenarios/{sid}/coverage")
    def coverage(sid: str, revision: int | None = None):
        """Share of the road network within 5 km of outbound driving from at least one hub."""
        try:
            snap = store.get(sid, revision)
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} not found.") from None
        covered: set[int] = set()
        per_hub = []
        for h in snap["hubs"]:
            reach = graph.catchment(h["node_id"], 5000)
            per_hub.append({"id": h["id"], "nodes": len(reach), "new": len(reach.keys() - covered)})
            covered.update(reach)
        total = len(graph.nodes)
        return {"cutoff_m": 5000, "nodes_total": total, "nodes_covered": len(covered),
                "share": round(len(covered) / total, 4) if total else 0, "per_hub": per_hub}

    @app.get("/api/scenarios/{sid}/revisions")
    def revisions(sid: str):
        try:
            return {"revisions": store.revisions(sid)}
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} not found.") from None

    def mutate(sid: str, expected: int, op: str, key: str | None, make) -> JSONResponse:
        replay = store.idempotent(sid, key)
        if replay is not None:
            return respond(replay)
        try:
            current = store.get(sid)
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} not found.") from None
        if current["revision"] != expected:
            raise error(409, "revision_conflict", f"Scenario is at revision {current['revision']}, not {expected}.",
                        latest_revision=current["revision"])
        snap = make(current)
        try:
            saved = store.append(sid, expected, op, snap, key)
        except Conflict as exc:
            raise error(409, "revision_conflict", str(exc), latest_revision=exc.latest) from None
        saved.setdefault("latest_revision", saved["revision"])
        return respond(saved)

    @app.post("/api/scenarios/{sid}/hubs")
    def replace_hubs(sid: str, body: ReplaceHubs, idempotency_key: str | None = Header(default=None, max_length=100)):
        def make(_current):
            hubs, source = build_hubs(body)
            # Changing candidate sites starts a new wave: orders are cleared.
            return snapshot(hubs, source, body.seed if body.mode == "random" else None)
        return mutate(sid, body.expected_revision, f"hubs:{body.mode}", idempotency_key, make)

    def carry(current: dict) -> dict:
        return {k: copy.deepcopy(current[k]) for k in ("seed", "versions", "source", "hubs", "orders", "boundary")}

    @app.patch("/api/scenarios/{sid}/hubs/{hub_id}")
    def edit_hub(sid: str, hub_id: str, body: EditHub, idempotency_key: str | None = Header(default=None, max_length=100)):
        def make(current):
            snap = carry(current)
            hub = next((h for h in snap["hubs"] if h["id"] == hub_id), None)
            if hub is None:
                raise error(404, "hub_not_found", f"No hub {hub_id} in this scenario.")
            hub["capacity_units"], hub["booked_units"] = body.capacity_units, body.booked_units
            if body.name is not None and body.name.strip():
                hub["name"] = body.name.strip()[:80]
            sites.describe(hub)
            return snap
        return mutate(sid, body.expected_revision, f"edit:{hub_id}", idempotency_key, make)

    @app.post("/api/scenarios/{sid}/restore")
    def restore(sid: str, body: Restore, idempotency_key: str | None = Header(default=None, max_length=100)):
        def make(_current):
            try:
                return carry(store.get(sid, body.revision))
            except NotFound:
                raise error(404, "not_found", f"Revision {body.revision} not found.") from None
        return mutate(sid, body.expected_revision, f"restore:r{body.revision}", idempotency_key, make)

    @app.post("/api/snap")
    def snap_point(body: SnapRequest):
        hubs = []
        if body.scenario_id:
            try:
                hubs = store.get(body.scenario_id, body.revision)["hubs"]
            except NotFound:
                raise error(404, "not_found", f"Scenario {body.scenario_id} not found.") from None
        return sites.snap(graph, body.lat, body.lon, hubs)

    @app.post("/api/scenarios/{sid}/hubs/manual")
    def add_hub(sid: str, body: AddHub, idempotency_key: str | None = Header(default=None, max_length=100)):
        def make(current):
            snap = carry(current)
            try:
                hub = sites.manual_hub(graph, body.lat, body.lon, snap["hubs"], body.name,
                                       body.capacity_units, body.booked_units)
            except ValueError as exc:
                reason = str(exc)
                raise error(422, reason, sites.REASONS.get(reason, reason)) from None
            snap["hubs"].append(hub)
            return snap
        return mutate(sid, body.expected_revision, "add:manual", idempotency_key, make)

    @app.delete("/api/scenarios/{sid}/hubs/{hub_id}")
    def remove_hub(sid: str, hub_id: str, expected_revision: int,
                   idempotency_key: str | None = Header(default=None, max_length=100)):
        def make(current):
            snap = carry(current)
            keep = [h for h in snap["hubs"] if h["id"] != hub_id]
            if len(keep) == len(snap["hubs"]):
                raise error(404, "hub_not_found", f"No hub {hub_id} in this scenario.")
            snap["hubs"] = keep
            return snap
        return mutate(sid, expected_revision, f"remove:{hub_id}", idempotency_key, make)

    @app.get("/api/scenarios/{sid}/hubs/{hub_id}/catchment")
    def catchment(sid: str, hub_id: str, revision: int | None = None):
        try:
            snap = store.get(sid, revision)
        except NotFound:
            raise error(404, "not_found", f"Scenario {sid} not found.") from None
        hub = next((h for h in snap["hubs"] if h["id"] == hub_id), None)
        if hub is None:
            raise error(404, "hub_not_found", f"No hub {hub_id} in this scenario.")
        reach = graph.catchment(hub["node_id"], 5000)
        bands = graph.catchment_bands(hub["node_id"], 5000, 1000)
        body = json.dumps({"hub_id": hub_id, "cutoff_m": 5000, "band_m": 1000, "nodes_reached": len(reach),
                           "segments": [len(b) // 4 for b in bands], "bands": bands}, separators=(",", ":"))
        return Response(gzip.compress(body.encode(), 5), media_type="application/json",
                        headers={"Content-Encoding": "gzip", "Cache-Control": "private, max-age=3600"})

    if cfg.frontend_dir and (cfg.frontend_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=cfg.frontend_dir, html=True), name="frontend")
    return app
