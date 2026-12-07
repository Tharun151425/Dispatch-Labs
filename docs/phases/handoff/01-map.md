# Phase 1 handoff · Map and scenario

Phase 1 runs on the specified stack: React 19 / TypeScript / Vite / Leaflet 1.9 in `frontend/`, FastAPI + SQLite in `backend/`. The `parcel-atlas/` prototype is unchanged and serves as a reference only.

## Run it

```powershell
# Backend (Python 3.11+)
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m tools.prepare_graph --fixture     # only when the graph changes
.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000

# Frontend (Node 22)
cd frontend
npm install
npm run dev          # http://localhost:5173, proxies /api to :8000
npm run build        # after this, http://127.0.0.1:8000/ serves the built app directly
```

The app runs fully offline: no tile server, CDN or font download is required.

## Graph and boundary

| Item | Value |
|---|---|
| Source | © OpenStreetMap contributors, ODbL 1.0, Karnataka extract from OpenStreetMap France, replication timestamp 2026-12-01T00:40:01Z |
| Source extract SHA-256 | `2c2c987d7d1e61b76b689bc2d63b7943d486a8646d4a4a3c4379f3025b64d587` |
| `graph.json` SHA-256 | `ad77e8f4a103cf04caaec4e14c4c862dc5b04a92a3503b00faf11e57eef1df04`. This is byte-identical to the checksum recorded in `parcel-atlas/dist/MAP-DATA.txt` |
| `basemap.json` SHA-256 | `fab1da96289965a721c990a894c208eaf55138243ba575ad6f134b3384c1c32c` |
| `context.json` SHA-256 | `4a1f6adf872cf0149dceeba5814b3cecd58af30333e65c25f05c8cc06ff27b47` |
| Graph | 29,445 nodes in one strongly connected component, 72,747 directed edges, 7,163 without a reverse edge |
| Boundary | `central-teaching-extent-v1`, the rectangle 12.925–13.014 N, 77.555–77.652 E. It is the clip box used by `parcel-atlas/tools/build_graph.py` |
| Test fixture | `backend/tests/fixtures/small-graph.json`: 325 nodes and 629 edges clipped around MG Road, largest SCC |

`prepare_graph` writes `manifest.json` containing every file hash. On startup the API recomputes the `graph.json` hash and refuses to start if it doesn't match (`GraphMismatch`). `GET /api/health` reports the versions in use.

## Scenario contract

A revision snapshot is stored in SQLite as `revisions.snapshot` and returned by `GET /api/scenarios/{id}?revision=N`:

```json
{
  "scenario_id": "04f131a3f8", "revision": 3, "parent_revision": 2, "latest_revision": 3,
  "op": "edit:H01", "created_at": "2026-12-05T05:25:31+00:00", "seed": null,
  "versions": { "graph": "bengaluru-central-ad77e8f4a103", "graph_sha256": "ad77e8f4…",
                "boundary": "central-teaching-extent-v1", "generator": "sites-v1", "profile": "teaching-profile-v1" },
  "source": { "kind": "synthetic|curated|upload", "seed": 375, "count": 6,
              "streams": { "location": "sites-v1:location:375", "profile": "sites-v1:profile:375" },
              "name": "example-teaching-sites", "sha256": "…", "rows": 7, "rejected": [ { "row": 6, "name": "…", "reason": "outside_study_area", "message": "…" } ] },
  "hubs": [ { "id": "H01", "name": "…", "node_id": 14871, "lat": 12.984446, "lon": 77.587968, "locality": "Vasanth Nagar",
              "road_classes": ["secondary"], "snap_m": 0, "role": "candidate", "source": "synthetic|proxy|published",
              "source_label": "Synthetic candidate", "capacity_units": 44, "booked_units": 10, "free_units": 34,
              "activity_ratio": 0.2273, "base_dispatch_s": 60, "beta_s": 150, "dispatch_delay_s": 95, "provenance": null } ],
  "orders": [],
  "boundary": { "name": "Central Bengaluru teaching extent", "bbox": [12.925, 77.555, 13.014, 77.652] }
}
```

Mutations need `expected_revision` and return **409** with `latest_revision` if they are stale. An `Idempotency-Key` header makes retries safe. Replacing the hubs clears the orders, because it starts a new wave.

| Method and path | Purpose |
|---|---|
| GET /api/health | Versions, checksum, counts, attribution |
| GET /api/map/basemap, /api/map/context, /api/map/manifest, /api/map/profile | Display layers (gzip, ETag), manifest, generator profile and reject reasons |
| GET /api/sources | Optional curated files in `backend/data/sites/` |
| POST /api/scenarios | `{hubs: {mode: random, seed, count} \| {mode: curated, source_name} \| {mode: upload, rows}}` → 201, revision 1 |
| GET /api/scenarios, /api/scenarios/{id}?revision=N, /api/scenarios/{id}/revisions | List, replay, history |
| POST /api/scenarios/{id}/hubs | Replace the candidates (new revision) |
| PATCH /api/scenarios/{id}/hubs/{hub} | Edit capacity/booked (new revision) |
| GET /api/scenarios/{id}/hubs/{hub}/catchment | 5 km directed road catchment in 1 km bands |
| POST /api/snap | `{lat, lon, scenario_id?}`: preview where a map click snaps, or why it can't be used |
| POST /api/scenarios/{id}/hubs/manual | Place a hub at a clicked point (snapped to the nearest road node), with name, capacity and booked units |
| DELETE /api/scenarios/{id}/hubs/{hub}?expected_revision=N | Remove a hub (new revision). Hub IDs are never reused |
| PATCH /api/scenarios/{id} | `{title}`: rename a scenario |
| DELETE /api/scenarios/{id} | Delete a scenario with all its revisions |
| GET /api/scenarios/{id}/coverage?revision=N | Share of road intersections within 5 km of at least one hub, plus per-hub counts |
| POST /api/scenarios/{id}/restore | `{expected_revision, revision}`: copy an earlier revision forward as the newest one (used for Undo) |

`POST /api/scenarios` also accepts `{hubs: {mode: "empty"}}` for a blank map. A clicked point is refused if it is outside the study area, more than 300 m from a road, on the same road node as an existing hub, or the scenario already has 10 hubs.

## Generator (sites-v1, teaching-profile-v1)

- **Eligible nodes:** inside the boundary with a 300 m inset and at least two outgoing links, in OSM node-id order.
- **Locations:** the location stream shuffles the localities and picks round-robin, keeping candidates at least 900 m apart.
- **Workload:** an independent profile stream draws capacity 20–45 units and booked share 0–40 %.
- **Dispatch delay:** `ceil(60 + 150 × booked / capacity)` seconds.

Seed 375 with 6 candidates (stable across runs and processes):

| Hub | Locality | Node | Lat, lon | Capacity | Booked | Delay (s) |
|---|---|---|---|---|---|---|
| H01 | Vasanth Nagar | 14871 | 12.984446, 77.587968 | 44 | 10 | 95 |
| H02 | Frazer Town | 14732 | 13.008965, 77.616180 | 22 | 4 | 88 |
| H03 | Domlur | 12947 | 12.956726, 77.637088 | 40 | 9 | 94 |
| H04 | Chickpet | 21864 | 12.958244, 77.582413 | 35 | 8 | 95 |
| H05 | Wilson Garden | 25178 | 12.948310, 77.600984 | 25 | 4 | 84 |
| H06 | Cox Town | 18208 | 13.006437, 77.632083 | 20 | 5 | 98 |

**Curated import.** Required fields are name, lat, lon, role, publisher, an https source_url and an ISO source_date. accuracy_m and verified are optional.

- A row is rejected, with a reason, if it is outside the boundary, more than 300 m from a road, a duplicate snapped node, or past the 10-site limit.
- Only `role: warehouse` with `verified: true` becomes a *published service location*; everything else is a *candidate proxy*.
- The example file `example-teaching-sites.json` is an illustrative fixture, not real company data. It intentionally contains one row outside the city and one row without a source.

## Gate results (2026-12-05)

| Gate | Evidence | Result |
|---|---|---|
| Six candidates twice from one seed match (IDs, snapped coordinates, profile) | `test_same_seed_same_sites`, `test_same_seed_twice_gives_identical_scenarios`; browser: two "New scenario" runs at seed 375 returned identical hub arrays | Pass |
| Outside-city source row excluded | `test_example_import_excludes_outside_city_and_unsourced_rows`; UI report "5 admitted · 2 excluded", Row 6 "Outside the central Bengaluru study area" | Pass |
| Missing optional location file leaves synthetic generation usable | `test_missing_sources_directory_keeps_synthetic_generation` (sources list is empty, synthetic create returns 201, curated returns 404) | Pass |
| Streets visible with the tile provider disconnected | Browser: requests to `tile.openstreetmap.org` blocked and "OSM tiles" chosen. The "Tile server unreachable · showing offline streets" notice appeared and 20 offline canvas tiles held 6,526 sampled street/park pixels | Pass |
| Revisions, 409 conflict, idempotent retry, replay | `test_revisions_conflicts_and_replay`, `test_idempotency_key_applies_once`; browser: edited H01 → r3, replayed r1 under a "Viewing revision 1 of 3" banner | Pass |
| Startup checksum check | `test_startup_refuses_mismatched_graph` | Pass |
| Keyboard access | Browser: focusing a hub pin opens its tooltip and Enter opens the inspector | Pass |

Commands used: `backend> .venv\Scripts\python -m pytest -q` (29 passed) and `frontend> npm run build` (tsc clean). The browser checks drove a headless Chrome against `http://127.0.0.1:8000/`.

## Remaining issues and next-phase notes

- The boundary is the pinned rectangle, not an administrative polygon. Swapping in a ward or BBMP polygon would need a new `boundary_version` and a re-clip.
- Imported sites get default capacity 40 and booked 8 until a source provides them; they can be edited in the inspector.
- The catchment endpoint computes a full 5 km Dijkstra per hub node and caches the 64 most recent. Phase 2's catchment index should reuse `RoadGraph.catchment`.
- The legacy `parcel-atlas/dist/__pycache__` file is still tracked in git; the new `.gitignore` only prevents new ones.
