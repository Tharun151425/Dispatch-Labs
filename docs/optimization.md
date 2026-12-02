# One-wave location and routing model

All orders release at time zero. Each driver leaves one active hub with a single load, serves a sequence and returns to that hub. The delivery promise D applies to completed handover at each order. Return travel counts toward distance, driver-hours and cost. Each activated hub has enough dispatch bays for simultaneous departures in this teaching model.

## Convert activity into capacity and delay

For hub h let C_h be handling capacity in parcel units/wave, b_h existing booked units, and a_h = b_h / C_h its activity ratio. Require positive C_h and 0 ≤ b_h ≤ C_h. Spare capacity is C_h − b_h. Use dispatch delay p_h = ceil(p0_h + beta_h × a_h) seconds, where beta_h is an editable congestion sensitivity in seconds. For example, 30 units of capacity, 12 booked, a 60-second base and 150-second sensitivity leave 18 units and give 120 seconds of dispatch delay. Expose all four inputs in the inspector. This is an illustrative operational assumption.

For each directed edge, base travel seconds = length_m / speed_m_per_s. Apply the frozen traffic multiplier and round up leg travel seconds for integer solving. Dijkstra yields fastest paths with nonnegative edge times. Store the distance along that same selected path and reconstruct its geometry for display. Unreachable arcs are unavailable. Record speed assumptions, road class and traffic profile. A future licensed live feed would require timestamp, coverage and missing-edge fallback on the run manifest.

## Exact classroom mode

Start with small waves. For each hub enumerate feasible **ordered routes** by extending a prefix with an unvisited order. An order can be assigned only to a hub within the 5 km road-distance eligibility rule. Let q_i be parcel units and s_i handover seconds. For sequence (i₁,…,iₖ), completion at the first stop is p_h + t(h,i₁) + s₁. At each subsequent stop add directed travel from the previous stop and the next handover. Reject a prefix if load exceeds driver capacity, any completed handover exceeds D, or any required arc is unreachable. Require a reachable return for each selectable route. Save hub, ordered IDs, completions, return leg and meters. A feasible prefix is itself a possible driver trip. Keep singleton trips.

| CP-SAT variable | Meaning |
|---|---|
| y_h ∈ {0,1} | Hub h operates this wave |
| z_r ∈ {0,1} | One driver performs feasible route r |
| x_hi = sum of z_r for routes from h containing i | Order assignment derived from selected routes |

Enforce exactly one selected route containing each order. Enforce z_r ≤ y_h and y_h ≤ sum of z_r from h. At each hub, sum q_i × x_hi ≤ C_h − b_h. For fixed scenario assumptions this set-partitioning formulation jointly chooses active hubs, assignments and trips. A hub-only solution can tie on hub count while giving a worse driver allocation.

Solve lexicographically by sequential integer objectives. Minimize active hubs; after proof, fix that count. Minimize total selected trips; after proof, fix that count. Finally minimize latest handover using M ≥ last_completion_r × z_r for every route, then total driven meters at fixed M. Distinct drivers equal selected trips under the one-trip wave assumption. Display each hub’s driver count for the chosen assignment. Comparing hub counts first intentionally allows a solution with more drivers if it opens fewer hubs.

**Proof scope.** A global minimum for a tier requires exhaustive candidate routes (or a proven equivalent formulation) and an optimal solve at that tier with preceding optima fixed. Report status per tier, incumbent and valid bound. If a later tier times out, preserve the earlier proof. If no incumbent exists at timeout, report unknown. Certify infeasibility only for a complete model with a proof or a direct impossibility certificate. Zero orders yields zero hubs, drivers, km and cost.

## Larger waves and baselines

Route enumeration grows factorially. Apply explicit route-count and wall-time budgets, record whether enumeration completed and benchmark cutovers on the target laptop. For hundreds of orders use feasible singleton routes plus directed savings/insertion candidates that respect load, coverage, time and return. Solve the same selection model on that pool. Display “best found” with the budget and coverage. A restricted-pool optimal bound is not a global lower bound. Independent lower bounds include ceil(total units / driver capacity) for drivers and the smallest number of largest spare hub capacities able to cover total load for hubs. When a full-coverage incumbent matches a valid bound, document exactly which tier is certified.

Nearest-hub baseline processes stable order IDs, picks the fastest eligible hub with spare capacity and feasible singleton delivery, breaks ties by hub ID, and flags unserved orders. Its consolidated variant freezes assignments and merges routes only when every stop stays feasible. K-nearest candidates may accelerate heuristic seeding. Truncating eligible alternatives invalidates an exhaustive search claim. Compare on the same directed matrix, demand and deadline.

## A four-stop acceptance oracle

Use one hub, four one-unit orders, driver capacity four, one minute dispatch and one minute per handover. Use a bidirectional line with positions in travel minutes H=0, A=2, B=3, C=4, E=−5. Distances for the eligibility fixture are 0.4 km per minute of travel. Hub spare capacity is four. At D=10, H→A→B→C completes at minutes 4, 6 and 8. E alone finishes at minute 7. Visiting both extremes already requires at least 13 travel minutes from H, so one driver cannot suffice. At D=18, H→A→B→C→E finishes at 18 and needs only one driver. At D=6, E cannot be delivered. Test the equality case, return cost and every displayed ETA against these values.

## Cost and performance

Compute fuel liters = driven km / assumed km per liter. Variable transport cost in INR = liters × assumed INR/liter + driver-hours × INR/hour. Add per-wave hub opening cost for each active site. Driver-hours include dispatch, travel, service and return for each driver. Derive estimated CO₂ as liters × stated kg CO₂/liter when a sourced factor is configured. Report load utilization as total units / (drivers × driver capacity); show an em dash when denominator is zero. Expose fuel price, efficiency, wage, fixed charges and emission factor with source or “illustrative” label. Costs describe the selected plan; cost is not the primary objective.
