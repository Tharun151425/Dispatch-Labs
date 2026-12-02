# Architecture and interfaces

Use React with TypeScript, Vite and Leaflet for the map and controls. A Python FastAPI service owns spatial validation, generation and optimization. Use OSMnx/NetworkX for a pinned directed Bengaluru road graph, OR-Tools CP-SAT for route selection and SQLite for a single-machine classroom deployment. Start a separate local worker process for CPU-bound solves so the UI can submit a newer deadline while a run is in progress.

```mermaid
flowchart LR
  UI[React map and controls] --> API[FastAPI]
  API --> DB[(SQLite snapshots and jobs)]
  Worker[Python worker] --> DB
  Worker --> Graph[Local road graph and matrix cache]
  Worker --> Solver[Route enumeration and CP-SAT]
  API --> Graph
```

## Persistence and ownership

| Record | Essential fields |
|---|---|
| Scenario revision | scenario_id, revision, seed and stream state, boundary/graph/profile versions, hub and order snapshots |
| Hub | id, coordinates, node_id, locality, role/source, capacity_units, booked_units, dispatch inputs |
| Order | id, node_id, source hub if generated, raw/clean address, confirmed pin, units, handover_s, source |
| Solve run | run_id, immutable scenario revision, deadline_s, traffic snapshot, algorithm, budgets, status per tier, bounds, solver version, elapsed_ms |
| Route and visits | run_id, hub_id, driver_id, ordered order IDs, travel/service/completion seconds, return time, meters and directed edge IDs |
| Comparison | run IDs sharing identical inputs, coverage, objectives, KPIs and assumption snapshot |

Serve API coordinates as named lat/lon fields or GeoJSON [longitude, latitude]. Convert to Leaflet order only at the display boundary. Cache directed leg times, meters and paths by graph hash, profile, traffic and ordered node pair. Use stable tie-breaking between equal-time edges. Invalidate derived outputs by input hash. Keep the prior result visible with its revision while computing.

## HTTP contract for implementation

| Method and path | Request | Response / state transition |
|---|---|---|
| POST /scenarios | seed, demo or generation profile | 201 with scenario ID, revision, manifest |
| POST /scenarios/{id}/hubs | expected revision, random count or curated source | New revision and candidate features; changing hubs starts a new wave |
| POST /scenarios/{id}/orders | expected revision, operation generate/append/manual, count or confirmed pin | New revision, IDs and counts; invalid manual pin returns 422 and reason |
| POST /addresses/preview | text, scenario ID | Parsed fields, suggestions, uncertainty and candidate pins |
| GET /scenarios/{id}?revision=N | Saved revision | Hub/order features, parameters and manifest |
| POST /runs | scenario ID, revision, deadline_s, traffic and mode | 202 with run ID; identical immutable inputs can reuse a completed result |
| GET /runs/{id} | Run ID | queued/running/completed/failed/cancelled, proof fields, explanation, metrics, assignments and route summaries |
| GET /runs/{id}/routes/{route_id} | Run and route IDs | GeoJSON path, visits, timings and return leg |
| DELETE /runs/{id} | Obsolete job ID | Request cooperative cancellation; historical inputs remain replayable |

Use an idempotency key for mutations so a retry cannot double-add an order. Atomically check expected revision and save the whole wave, returning 409 on conflict. Claim jobs transactionally, heartbeat and reclaim abandoned jobs with bounded retries. Commit metrics, assignments and routes together after independent feasibility validation. The client applies a response only if its run ID and revision match the latest selection. Distinguish transport/job failures from mathematical infeasibility.

## Classroom deployment

Prepare the attributed road graph and a saved scenario ahead of class. Use a permitted tile provider with visible attribution online. Offline, draw the local attributed road geometries and study boundary as the basemap; keep route selection, tooltips and table usable. Avoid bulk downloading the public tile service. Run the API, worker and frontend locally with pinned dependencies and a startup check for graph/manifest compatibility. Select one fixed random seed and one solver worker for reproducible teaching fixtures. Capture hardware, graph size and timings in the benchmark report. [OSM tile policy](https://operations.osmfoundation.org/policies/tiles/) · [CP-SAT statuses](https://developers.google.com/optimization/cp/cp_solver)
