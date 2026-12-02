# The teacher’s session

Use one map-led workspace. On desktop, place scenario controls on the left, Bengaluru streets in the center, and the selected hub or route in a detail panel. On a projector keep the legend and solve status visible when panels collapse. On a phone use a bottom sheet with the same controls.

1. **Place hubs.** Show Bengaluru and its study boundary at launch. Offer a saved demo, a seed and count for random candidate sites, and a source selector for a verified location file when available. Draw hollow squares for candidates and filled squares for active hubs. Clicking a hub reveals its source, capacity, background workload, free capacity and assigned orders.
2. **Generate demand.** Enter a count, click “Generate wave”, or click “Add one random order”. Animate markers appearing in small batches, respect reduced-motion preferences, and keep the final state immediately accessible in a table. Show the seed and requested/accepted counts. Use circles for pending orders and a distinct cross for rejected pins. Legends and route labels must also work in grayscale.
3. **Try a local address.** Type a free-form address, compare raw and standardized forms, review locality matches, then confirm the map pin. Hover, keyboard focus or tap reveals order ID, parcel load, locality, raw and cleaned address, assigned hub, driver, stop number and estimated completion when available. Out-of-area requests show the coverage reason before admission.
4. **Change the promise.** A “Deliver within” slider defaults to 20 minutes. Start with 5–60 minutes in one-minute steps. Show the value while dragging and solve after release or keyboard debounce. Keep the same orders, hub attributes and traffic sample. Mark the prior result as previous until the matching run completes. Provide editable normal/peak traffic presets and display their assumed speeds or multipliers.
5. **Read the solution.** Show active/candidate hubs, drivers by hub, orders served/total, latest completion, total road km, cost and solve status. Color orders by assigned hub. Toggle assignment lines separately from road routes. A hub’s service zone is the set of assigned orders in this wave. An optional shaded envelope must be labeled illustrative where zones overlap.
6. **Follow one driver.** Select a hub, then a driver. Highlight the ordered road path, direction, numbered stops and return leg. Pair the map with a manifest showing parcel count, cumulative load delivered, drive time, handover and completion at each stop. Show the return time separately. A teacher should be able to explain why two adjacent stops fit one trip while an opposite-direction stop needs another.
7. **Compare.** Run nearest feasible hub plus one driver per order, then nearest feasible hub plus route consolidation, then joint planning on identical inputs. Show coverage and violations beside hub count, driver count, km, latest completion, cost, utilization and runtime. A cheaper incomplete plan cannot win a full-coverage comparison.

## Course connections

| CV375TGH topic | Evidence a student can show |
|---|---|
| Characteristics of freight travel | Parcel load, shipper/hub/courier/recipient roles, urban road access and service delay |
| Demand and trip generation | Orders per locality and wave, parcels per driver trip, sensitivity to population weighting. Orders are demand and dispatched vehicles are trips. |
| Planning and operations | Hub-to-stop origin/destination flows, road choice, dispatch sequence, spare capacity and productivity in stops per driver-hour |
| Logistics strategy and resources | Candidate location choice, activation cost, capacity versus deadline trade-off and tactical staffing |
| Digital and green logistics | Replayable spatial simulation, solver evidence, vehicle-km, fuel and estimated emissions under stated assumptions |
| Case study | Compare the Bengaluru simulation with published industrial datasets. Explain differences in city, parcel density and service assumptions. |

The project focuses on urban road delivery. Regional input-output forecasting, passenger demand, intermodal choice and blockchain can be discussed as course context without adding them to the classroom workflow.
