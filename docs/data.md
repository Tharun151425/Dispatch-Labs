# Bengaluru geography and synthetic demand

## Source register

Maintain a manifest per imported file with publisher, URL, snapshot date, geographical extent, resolution, license/redistribution terms, checksum, transformation and application field. Keep source IDs on derived rows. Display “synthetic order”, “synthetic candidate”, “published service location” and “modeled traffic” separately.

| Input | Proposed use and limitation |
|---|---|
| Bengaluru study polygon and OpenStreetMap drivable roads | Pin a named boundary and snapshot with map attribution. Clip eligible points to the polygon, buffer the routing extract to allow roads that cross the boundary, and keep one-way direction and edge geometry. [OpenStreetMap](https://www.openstreetmap.org/copyright) |
| Census of India, WorldPop, municipal planning reports | Optional population weights or documented ward/activity classes. Record year and ward boundary version, reconcile polygons before joining, and use uniform eligible-node weights if absent. Population is a proxy for demand. [Census of India](https://censusindia.gov.in/) · [WorldPop](https://www.worldpop.org/) |
| Courier or quick-commerce locations | Accept curated coordinates with publisher, source date, role and accuracy. An India-wide file must be filtered to the study polygon. A storefront or pickup counter is a candidate proxy unless its warehouse role is verified. Expose a Blinkit/Instamart preset only if attributable reusable coordinates exist. |
| Amazon routing data and LaDe | Use route–stop–package relationships, service durations and task-event fields as design references. Record any statistic actually used, its units and transfer assumptions. Imported identifiers and foreign coordinates have no role in the Bengaluru wave. [Amazon study](https://doi.org/10.1287/trsc.2022.1173) · [LaDe](https://arxiv.org/abs/2306.10675) |

## Generation contract

1. Freeze the graph, boundary, synthetic parameter profile, random generator version and seed. Sort eligible graph nodes by stable ID before sampling. Use independent seeded streams for sites, load and addresses so editing spelling cannot move a pin.
2. Sample distinct road-accessible candidate nodes across selected localities. Use a separate uniform or population-weighted demand profile. For overlapping catchments, pick a source hub with probability proportional to its configured wave demand, then sample an eligible destination near it. Store the generator hub separately from the optimizer assignment.
3. Define “within 5 km” as a **maximum directed outbound road distance of 5,000 m** from at least one candidate. Precompute reachable nodes with a distance-weighted cutoff search. Check the final snapped location and boundary. Use travel-time weights separately for delivery planning. A point across a lake can be geographically close and still fail this test.
4. Generate stable order IDs, units, handover seconds, node IDs, locality and a synthetic address from a curated locality/street vocabulary. Multiple apartments may share one road node. Append-one advances the persisted generator state. Batch generation replaces a wave only through an explicit new revision. Empty catchments give an actionable message. Zero requested orders yields an empty wave.
5. Proposed teaching profile: 6 candidates, 30 orders, 1–3 parcel units/order, 2–4 min handover, hub capacity 20–45 units/wave, occupied share 0–40%, driver capacity 8 units. Treat these as adjustable assumptions. A saved demo seed must be tested for interesting overlap and both feasible and tight settings before release.
6. Compare generated distributions of load, service seconds, orders per zone, distance from generating hub and stops per trip across fixed seeds. Report samples and quantiles. Call a profile “calibrated” only when its fitted statistics, reference population and holdout evaluation are available.

## Address workflow

Preserve raw text. Normalize case, spacing, ordinal and abbreviation tokens with word boundaries. Expand “nr.” to “near” and “opp.” to “opposite”. Keep flat number, street, cross, block, landmark relation, locality, city and PIN in separate fields. A curated alias table can map Koramangla to Koramangala and Bangalore to Bengaluru. Keep Kannada/Hindi transliterations and landmark relations available to the reviewer.

For “Flat 302, nr. Hanuman Temple, opp. SBI ATM, 2nd Cr., Koramangla, Bangalore - 95”, propose “Flat 302, near Hanuman Temple, opposite SBI ATM, 2nd Cross, Koramangala, Bengaluru”. Flag “95” as an incomplete PIN. Suggest a six-digit PIN only from a verified locality/postal match. For “2nd ne cross”, suggest “2nd Cross” with the removed token highlighted for confirmation. Ask the teacher to select a locality and pin when multiple landmarks match, a PIN conflicts, or only a locality is supplied. Text cleanup alone cannot resolve a building entrance.

Show original pin, proposed snapped pin and distance moved. Require confirmation for a manual pin, reject uncovered locations and keep the reason. Generated records already have known coordinates. For evaluation, create paired noisy/clean synthetic addresses with known pins and report field accuracy, ambiguous-case referral rate and distance error for accepted geocodes.
