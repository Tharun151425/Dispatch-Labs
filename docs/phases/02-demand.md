# Phase 2 · Demand and addresses

**Build.** Implement the generator, catchment index, address preview and manual-pin confirmation in the Python service. Add count, generate, append-one and address review controls. Present raw and cleaned fields with a marker/table link. Store the synthetic profile and stream state atomically with the revision.

**Gate.** Generate 30 orders and independently check each has a reachable outbound road distance ≤5,000 m. Test exactly 5,000 m and 5,001 m, no hubs, zero orders, overlapping catchments and a pin across a disconnected road. Retry append with the same idempotency key and verify exactly one addition. Try “2nd ne cross”, duplicate landmark names and an incomplete PIN. Capture one accepted and one unresolved example for the demo.
