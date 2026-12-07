# Phase 2 handoff · Demand (order generation)

Plan: [../02-demand-plan.md](../02-demand-plan.md). **Not in this pass:** free-text address preview (`POST /addresses/preview`); the address workflow in `docs/data.md` is still to do.

## Run

```powershell
cd backend
.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000
```

Rebuild the frontend after pulling: `cd frontend; npm run build`.

## What was built

- `backend/app/orders.py`: generator `orders-v1`, profile `demand-profile-v1` (1–3 units, 120–240 s handover in 10 s steps, default 30, max 200 orders).
- Order *k* uses string-seeded streams `orders-v1:{source|destination|load|address}:{seed}:{k}`, so a wave of *n* equals *n* append-ones.
- The source hub is chosen in proportion to its free capacity; the destination is uniform within that hub's 5,000 m directed catchment (inside the study area).
- Every order stores `reach` (`hub_id → metres`) for all hubs within 5,000 m, and `generated_from` (not an assignment).
- `demand` state (`seed`, `next_index`, `next_id`, `requested`, `accepted`) is saved with each revision.
- Hub changes:
  - Replacing hubs clears orders (a new wave).
  - Adding a hub refreshes `reach`.
  - Removing a hub drops orders no remaining hub can reach, and lists them in `dropped_orders`.
- Older Phase 1 revisions are served with an empty `demand` state.

## API

| Method and path | Body / query | Result |
|---|---|---|
| POST /api/scenarios/{id}/orders | `{expected_revision, operation: "generate", seed, count}` | New revision with the wave (count 0 → empty wave) |
| | `{expected_revision, operation: "append", seed?}` | One more order from the saved stream state |
| | `{expected_revision, operation: "manual", lat, lon, units, handover_s}` | Order at a clicked point; 422 with reason if refused |
| DELETE /api/scenarios/{id}/orders/{order_id}?expected_revision=N | | Remove one order (IDs never reused) |
| DELETE /api/scenarios/{id}/orders?expected_revision=N | | Clear all orders |
| POST /api/snap | `{lat, lon, scenario_id, kind: "order"}` | Preview: snapped node, `reach`, or `reason` |

Reasons: `no_hubs`, `outside_study_area`, `far_from_road` (> 300 m), `not_covered` (no hub within 5,000 m by road), `order_limit_reached`. All mutations take `Idempotency-Key` and return 409 on a stale `expected_revision`.

## Frontend

- **Left panel, Orders section:** seed, count, *Generate wave*, *Random order*, *Place on map* (key **O**), *Clear all*, plus the seed/requested/accepted counts.
- **Map:**
  - orange dots for orders (hollow for map pins), appearing in batches of six unless reduced motion is on;
  - a selected order draws a solid line to its generating hub and dashed lines to other hubs in reach;
  - a selected hub dims the orders it cannot reach.
- **Right panel:**
  - a *Hubs | Orders* tab switcher;
  - the orders table with a "reachable from" filter;
  - the order inspector: address, hubs within 5 km with distances, details, remove with Undo;
  - the hub inspector shows how many orders it can reach.
- **Summary bar:** an *Orders* card.

## Gate evidence

`cd backend; .venv\Scripts\python -m pytest -q` → **50 passed**. `tests/test_orders.py` covers:

- Exactly 5,000 m is accepted and 5,001 m is rejected (hand-made graph).
- A point 15 m from the hub on a one-way road that only leads *into* the hub is rejected.
- 30 generated orders on the pinned graph are re-checked with an independent Dijkstra: each `distance_m` and every `reach` entry matches and is ≤ 5,000 m.
- Overlapping catchments occur (orders with more than one reachable hub).
- The same seed gives the same wave, and a wave of 5 equals 5 appends.
- A retried append with the same idempotency key adds exactly one order; a different key on a stale revision gives 409.
- No hubs → 422 `no_hubs`; zero orders → an empty wave.
- Manual pin preview, add and refusal reasons.
- Removing a hub drops exactly the orders only it could reach.
- Replacing hubs clears orders; order IDs are not reused; per-revision order counts.

The browser flow was checked in headless Chrome:
- generate 30, then inspect an order;
- add a random order and place one on the map;
- select a hub (9 of 32 orders dimmed), then remove it ("removed with 2 orders no other hub can reach");
- no console errors.

## Open items for later

- The address preview and normalisation (`docs/data.md` § Address workflow).
- Distribution reports across seeds (`docs/data.md` generation contract item 6).
- Pick and document a demo seed with interesting overlap before release.
