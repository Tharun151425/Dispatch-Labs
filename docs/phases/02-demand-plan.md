# Phase 2 plan · Demand (order generation)

Scope agreed for this pass: **order generation, manual order pins and the order views**. The free-text address preview (`POST /addresses/preview`, normalisation, alias table, PIN checks) is deferred to a later pass.

## What an order is

| Field | Meaning |
|---|---|
| `id` | `O001`, `O002`, … Never reused within a scenario |
| `node_id`, `lat`, `lon`, `locality` | Road node the parcel is delivered to |
| `units` | Parcel units, 1–3 |
| `handover_s` | Time at the door, 120–240 s |
| `generated_from` | Hub that generated the order (not the solver's assignment) |
| `reach` | `{hub_id: metres}` for every hub within 5,000 m directed road distance |
| `address` | Synthetic address from a fixed vocabulary (display only) |
| `source` | `synthetic` (generated) or `manual` (pin placed on the map) |

## Rules

1. **Within 5 km** = maximum directed outbound road distance of 5,000 m from at least one hub (inclusive). Uses the same Dijkstra catchment as Phase 1.
2. **Generator `orders-v1`**, profile `demand-profile-v1`: 1–3 units, 120–240 s handover, default 30 orders, at most 200.
3. **Deterministic and append-friendly.** Order *k* draws from string-seeded streams `orders-v1:{stream}:{seed}:{k}` for the streams `source`, `destination`, `load` and `address`. A wave of *n* equals *n* append-ones. Editing an address can never move a pin.
4. **Source hub** is picked with probability proportional to its free capacity (its configured wave demand), uniform if all are full. The destination is a uniform eligible node in that hub's catchment (inside the study area, sorted by node ID, at least 2 outgoing roads).
5. **Saved state.** `demand = {generator, profile, seed, next_index, next_id, requested, accepted}` is saved with the revision.
6. **Hub changes.**
   - Replacing hubs starts a new wave, so orders are cleared.
   - Adding a hub updates each order's `reach`.
   - Removing a hub drops orders no remaining hub can reach, and the response says how many.
7. **Edge cases.**
   - No hubs → 422 `no_hubs` with an actionable message.
   - Count 0 → an empty wave.
   - A manual pin outside the area, far from a road, or not reachable → 422 with a reason.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/scenarios/{id}/orders` | `{expected_revision, operation: generate | append | manual, seed?, count?, lat?, lon?, units?, handover_s?}` → new revision |
| `DELETE /api/scenarios/{id}/orders/{order_id}?expected_revision=N` | Remove one order |
| `DELETE /api/scenarios/{id}/orders?expected_revision=N` | Clear all orders |
| `POST /api/snap` with `kind: "order"` | Preview a manual order pin: snapped point, reachable hubs, or the reason it is refused |

Every mutation uses `expected_revision` (409 on conflict) and the `Idempotency-Key` header, as in Phase 1.

## Frontend

- **Left panel, Orders section:** seed and count, *Generate wave*, *Add one random order*, *Place order on map* (key **O**), *Clear*. It shows the requested and accepted counts and the seed.
- **Map:** orders are small orange circles. They appear in small batches unless reduced motion is on. A selected order shows dashed lines to the hubs that can reach it.
- **Right panel:** *Hubs | Orders* tabs. The Orders tab is a table (ID, area, units, handover, from hub, distance). Rows and markers select each other. The order inspector shows its fields, the address, the reachable hubs with distances, and *Remove*.
- **Summary bar:** an *Orders* card with the order count and total units.

## Gate (tests)

- 30 generated orders, each independently re-checked to be ≤ 5,000 m from a hub.
- A tiny test graph checks that exactly 5,000 m is accepted, 5,001 m is rejected, and a node close in a straight line but unreachable over the roads is rejected.
- No hubs, zero orders, overlapping catchments (orders with more than one reachable hub).
- The same idempotency key on append adds exactly one order.
- A wave of *n* equals *n* append-ones; the same seed gives the same wave.
- Removing a hub drops only the orders that became unreachable.
