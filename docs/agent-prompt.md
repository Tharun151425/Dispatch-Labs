# Prompt for a future implementation agent

Copy the block below into the project workspace. Supply a phase number for a single handoff, or use “all” for the full build.

```text
Build the Bengaluru courier and parcel hub operations teaching website for CV375TGH. Requested phase: all.

Read docs/README.md, experience.md, data.md, optimization.md, architecture.md, literature.md and the briefs under docs/phases/ before editing. Inspect existing implementation and prior phase evidence. Honor the requested phase and its acceptance gates. For “all”, implement the phases in order and run the gates as you go.

Use a React/TypeScript map UI and Python/FastAPI backend with a pinned Bengaluru road graph. Deliver a seeded candidate-site generator and an optional verified location import, including city filtering and provenance. Let the teacher generate N orders, append one, or enter a noisy Indian address, review its normalization and confirm a pin. Check each order’s 5 km outbound road eligibility. Label synthetic data and modeled traffic. Show the map legend, animated placement, accessible tooltips and order inspector.

Freeze each wave. On deadline slider or traffic change, recompute hub availability and directed travel times as applicable, then choose hubs, assignments and drivers following docs/optimization.md. Incorporate background activity, dispatch delay, vehicle load and cumulative handover deadlines. Use exact small-instance and bounded large-instance modes with correct proof/status reporting. Render the selected directed road paths, numbered stops, ETAs, return, per-hub driver manifests and costs. Compare both baselines on identical inputs. Keep prior revisions replayable and protect against stale solve responses.

Follow the source register and attach units and provenance to every assumed input. Use simulated/local fallback data when optional sources are unavailable. Keep geocoding uncertainty visible. Measure results before writing performance or optimality claims. Use the literature survey to explain design choices in the class handoff.

At the end of each requested phase, exercise its normal UI or API entry point, run its acceptance checks, and record the exact reproduction command, seed, inputs, observed result, proof scope and remaining issues. For the final handoff include local startup, offline demo, benchmark table and a rehearsed five-minute walkthrough. Deliver working code when this prompt is used for implementation.
```
