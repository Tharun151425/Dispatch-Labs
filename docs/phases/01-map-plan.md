# Phase 1 implementation plan · Map and scenario on the specified stack

## Context

`docs/phases/01-map.md` asks for a replayable Bengaluru road-map workspace built on the stack in `docs/architecture.md`: React/TypeScript/Vite/Leaflet, FastAPI, SQLite revisions, and a graph preparation command. The existing `parcel-atlas/` prototype proves the data and the look, but it is plain JS with a stdlib server and localStorage. Phase 1 starts the migration. `parcel-atlas/` stays untouched as the reference prototype; the new code lives in `backend/` and `frontend/`.

Phase 1 covers **hubs only** (no orders, no solver). Those belong to phases 2–3.

## Target layout

```
backend/
  requirements.txt          pinned runtime + test deps
  app/
    main.py                 FastAPI app, routes, startup compatibility check, gzip
    config.py               paths and versions (graph, boundary, generator profile)
    graph.py                RoadGraph: load + checksum verify, grid-index nearest node,
                            locality lookup, distance-cutoff Dijkstra, catchment cache
    sites.py                seeded candidate generator, curated-import validator
    store.py                SQLite: scenarios, revisions, idempotency keys
    schemas.py              Pydantic request/response models
  tools/prepare_graph.py    graph preparation command (from pinned JSON or OSM .pbf)
  data/graph/               graph.json, basemap.json, context.json, manifest.json
  data/sites/               optional curated location files (example included)
  tests/                    pytest suite + small road fixture
frontend/
  vite + React 19 + TS + Leaflet 1.9
  src/map/                  vector-tile canvas basemap, markers, catchment layer
  src/components/           scenario panel, hub inspector, legend, history
docs/phases/handoff/01-map.md   gate evidence and handoff
```

## Backend

1. **Graph preparation** (`tools/prepare_graph.py`)
   - `--from-json ../parcel-atlas/dist/graph.json` reuses the pinned OSM snapshot. `--from-pbf file.osm.pbf` reruns `parcel-atlas/tools/build_graph.py` (needs osmium).
   - Writes `graph.json` (routing), `basemap.json` (undirected road chains grouped by display class, parks/water, locality labels, study boundary), `context.json` (outer collar for display) and `manifest.json` (SHA-256 of each file, node/edge counts, OSM snapshot, source hash, licence, boundary and profile versions).
   - `--fixture` clips a ~1.2 km box around MG Road, keeps the largest strongly connected component and writes `tests/fixtures/small-graph.json` (real data, a few hundred nodes).
2. **Startup check.** Recompute `graph.json` SHA-256 and compare with the manifest; refuse to start on mismatch. `GET /api/health` reports versions and checksum.
3. **Boundary.** The study polygon is the pinned teaching rectangle 12.925–13.014 N, 77.555–77.652 E (`boundary_version = central-teaching-extent-v1`), served as GeoJSON.
4. **Seeded candidate generator** (`generator_version = sites-v1`)
   - Eligible nodes: inside the boundary with a 300 m inset, sorted by stable node index (OSM-id order).
   - Independent stream `Random("sites-v1:location:{seed}")` picks localities round-robin and a node within each, enforcing 900 m minimum spacing. A separate stream `…:profile:{seed}` draws capacity 20–45 units and booked share 0–40 %.
   - Each hub records id, node_id, lat/lon, locality, role `candidate`, source `synthetic`, capacity, booked, base dispatch 60 s, β 150 s, and the derived dispatch delay `ceil(base + β·booked/capacity)`.
5. **Curated import.** Required fields are name, lat, lon, role, publisher, source_url (https), source_date (ISO date); accuracy_m is optional. Each row gets a reason code: outside boundary, missing/invalid field, >300 m from a routable road, duplicate snapped node, or over the 10-site limit. Only `role=warehouse` with `verified=true` is labelled "published service location"; others are "candidate proxy". Files are listed from `data/sites/`; a missing directory yields an empty list, and synthetic generation stays usable.
6. **SQLite store** (stdlib `sqlite3`, `BEGIN IMMEDIATE`)
   - `scenarios(id, created_at, title, latest_revision)`.
   - `revisions(scenario_id, revision, parent, created_at, op, snapshot_json)`: the snapshot holds seed, stream state, graph/boundary/profile versions, hubs and orders (empty).
   - `idempotency(key, scenario_id, response_json)`.
   - A mismatched `expected_revision` returns 409.
7. **API (Phase 1 subset of the contract)**

| Method and path | Purpose |
|---|---|
| GET /api/health | versions, checksum, compatibility |
| GET /api/map/{basemap,context,boundary} | display layers (gzip, ETag = checksum) |
| GET /api/sources | curated files available |
| POST /api/scenarios | seed, hub_count, source → 201, revision 1 |
| GET /api/scenarios, GET /api/scenarios/{id}?revision=N | list / replay |
| POST /api/scenarios/{id}/hubs | expected_revision + random or import, `Idempotency-Key` header |
| PATCH /api/scenarios/{id}/hubs/{hub_id} | edit capacity/booked → new revision |
| GET /api/scenarios/{id}/hubs/{hub_id}/catchment | 5 km directed road catchment as distance-banded segments |

## Frontend

- **Basemap.** A custom `L.GridLayer` renders each 256 px tile on canvas from vector data, using a spatial bucket index so panning stays smooth and crisp at every zoom.
  - Paint order: land, context collar (muted), parks, water, then road casings and fills by class, with zoom-dependent widths.
  - The area outside the study boundary is dimmed with a dashed boundary line on top.
  - Locality labels are a collision-checked overlay.
  - It needs no network.
- **Optional OSM tiles.** A layer switch adds OSM tiles with attribution. If a tile errors, a notice appears and the vector streets remain.
- **Markers.** Candidates are hollow rounded squares, imported sites a distinct diamond, the selected hub filled with a halo.
  - Markers drop in with a stagger animation, disabled under `prefers-reduced-motion`.
  - Keyboard focus opens the same tooltip as hover. Shape plus label makes the legend work in grayscale.
- **Catchment.** For the selected hub, reachable roads are coloured by road distance in bands (0–1, 1–2 … 4–5 km).
- **Panels.**
  - Left: seed (with dice), candidate count stepper, source selector (synthetic / curated file / upload), generate button, and revision history with replay.
  - Right: hub inspector (locality, source and provenance, pin and snap distance, capacity, booked, free, activity bar, dispatch delay, catchment size, editable workload) or a hub table.
  - Header: scenario id, revision chip and graph checksum chip.
- **Stale responses.** The client applies a response only if it matches the latest request token.

## Verification (the Phase 1 gate)

1. `pytest` covers:
   - same seed twice → identical IDs, nodes, coordinates and profile;
   - outside-city import row excluded with its reason;
   - missing optional sources directory → synthetic still works;
   - 409 on a stale revision;
   - idempotency replay;
   - checksum mismatch refuses startup;
   - graph fixture checks (nearest node, catchment cutoff, locality).
2. `npm run build` with `tsc --noEmit` clean.
3. Run both servers and drive the UI in a browser:
   - generate twice with the same seed;
   - import the example file;
   - block `tile.openstreetmap.org` and confirm streets are still visible;
   - screenshot.
4. Write `docs/phases/handoff/01-map.md` with the graph checksum, boundary source, scenario contract, commands, seed and observed results.
