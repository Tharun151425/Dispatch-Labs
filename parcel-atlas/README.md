# Dispatch Lab

From this directory, use Python 3.12 and run

```powershell
python -m pip install -r requirements.txt
python -B start.py 8750
```

Open http://127.0.0.1:8750/ if the browser does not open automatically. Use
`python -B start.py 8750 --no-browser` for a headless server. The interactive
planner needs the local Python API for OR-Tools. A static upload of dist alone
cannot solve a wave. The default overview uses local data. Optional street
tiles need a network connection.

## Demonstration

1. Generate a planned network. Compare it with spaced random sites, the
   Instamart sample, or **Pick on map** to place 1–24 candidates yourself.
   Map pins snap to nearby roads and must resolve to distinct road nodes.
   Treat reported and approximate locations as examples.
2. Generate a seeded order wave. Keep that wave fixed to compare deadlines.
3. Assign orders. The primary objective is the number of warehouses needed
   for full coverage. A service zone illustrates a group of assigned stops.
   Check eligibility using the directed road network. The deadline is
   adjustable from 5 to 120 minutes. Road reach defaults to 5 km and can be
   adjusted independently when solving warehouse assignment. On the default
   seeded wave, 25 and 120 minutes at 5 km both need 13 of 16 candidates.
   At 120 minutes and 15 km, the same stops need four active warehouses.
   A longer deadline helps only when it makes additional assignments feasible.
4. Plan one return trip per driver. The minimum is conditional on the
   assignment from step 3. A different assignment using the same number of
   warehouses could require fewer drivers. A feasible incumbent with a gap
   to its lower bound is a best-known solution. Compare it with sending a
   separate driver to each order from the same assigned warehouse.
5. Generate the evaluation PDF for the completed plan. It includes the
   coverage, comparison, road paths and stop handovers. Download the separate
   scenario JSON to replay the result from Model notes. Costs are illustrative
   wave costs. The routing objective stays fixed when fuel prices change.

## Rebuild and evaluate

The bundled graph is ready to use. For a new extract, install osmium and
networkx and run the following commands. A new graph changes the node IDs,
so regenerate any saved scenarios and evaluation results.

```powershell
python tools/build_graph.py karnataka.osm.pbf --download
python tools/build_overview.py
python -B tools/evaluate.py
```

The evaluation fixes demand under normal traffic at 20 minutes, then varies
the promise, traffic and warehouse activity. Each combination keeps the
same order locations and loads. The run table includes failed assignments.
Solver times exclude map loading and demand generation. Caches may be warm.
See dist/MAP-DATA.txt for extent, attribution and road-model limitations.
## Verification

Run `python -B -m unittest discover -s tests -v` for the small exact fixtures,
citywide placements, saved feasible and infeasible waves, costs and evaluation
matrix. With the server running, install the optional Playwright package
and run `python -B tools/check_browser.py` with Chrome installed. This checks
desktop and mobile widths, one request per solver step, PDF download, manual
warehouse placement and JSON replay.

The bundled run table has 144 combinations across seeds 375, 804 and 1291,
wave sizes 6, 30, 100 and 200, deadlines 10, 20 and 30 minutes, both traffic
levels and both activity levels. Each comparison holds installed capacity
fixed, replacing only the booked load for higher activity. Phase 3 has an
eight-second solver budget. For evaluation, phase 4 shares a nominal one
second across active warehouses with a 50 ms minimum per warehouse. This
excludes shortest-path calculations and independent route verification.
The interactive phase 4 uses an eight-second nominal budget. Multithreaded
time-limited results can vary between runs.

Of 144 runs, 74 were infeasible. All 70 feasible waves proved a warehouse
minimum. For those assignments, 44 proved the driver minimum and 26 returned
feasible routes with a remaining gap. No failed case is counted as savings.

## Data notes

The Instamart sample contains five OpenStreetMap locations, three
directory-reported pins and three approximate locality centres. Source
links are in dist/instamart.json. The sample is incomplete and routes use
nearby accessible street nodes. Warehouse capacities, activity, orders,
service times and expenses are simulated. The default cost calculation adds
₹100 per active warehouse, ₹90 per driver-hour including return travel, and
fuel at ₹100 per litre with 40 km per litre assumed.
