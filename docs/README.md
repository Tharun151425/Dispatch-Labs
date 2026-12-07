# Bengaluru courier and parcel hub operations

A planning lab for CV375TGH, Freight Transportation Systems and Logistics. A teacher places candidate warehouses on a Bengaluru road map, generates a parcel wave, and changes the delivery promise. The result answers three questions: which hubs should open, which orders should each serve, and how many drivers can complete those deliveries on time?

## Running the planner

See the [local launch and evaluation guide](../parcel-atlas/README.md).
The design briefs below describe the original classroom requirements.
The current workflow freezes the warehouse assignment before routing.
Driver optimality applies to that assignment. Both solves run in native
Python with OR-Tools, and the browser draws the local metropolitan map.

## Reading order

| Document | Decision it supports |
|---|---|
| [Classroom experience and course mapping](experience.md) | What should the teacher see, change, and explain? |
| [Data and addresses](data.md) | Which locations are real, which records are simulated, and how can a run be replayed? |
| [Optimization specification](optimization.md) | What does “minimum” mean and how is it proved? |
| [Architecture and contracts](architecture.md) | Where do the map, simulation, solver, and persisted results meet? |
| [Implementation phases](phases/README.md) | What can an agent build and verify in one handoff? |
| [Literature survey](literature.md) | Which published methods inform these choices? |
| [Implementation-agent prompt](agent-prompt.md) | What should I paste into a future coding session? |

**First demonstration.** Start with a saved, synthetic wave and a 20-minute promise. Pick a hub, inspect its drivers, then click the last stop of one route. Its completion time should be explainable from dispatch delay, road travel and handover time. Tighten the promise on the same wave and see whether an extra driver, another hub, or an infeasibility explanation appears.

**Scope.** This package specifies a future website. The proposed MVP models one simultaneous wave, a fixed set of candidate sites, one vehicle class and one trip per driver. “Open” means activate a candidate for that wave. Long-term site selection can be studied by repeating waves on the same candidate set. Synthetic demand, modeled traffic and illustrative costs must be labeled wherever results are shared.
