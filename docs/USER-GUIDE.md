# Dispatch Lab: Team Guide (Phases 1–2)

This guide explains what the app does today, how to run it, and how to use it. It is written for teammates who are new to the project.

## 1. What is this?

Dispatch Lab is a planning tool for parcel delivery in central Bengaluru. You choose **hubs** (places where parcels are stored and drivers start) on a real road map, then create customer **orders** that those hubs can reach.

**Built so far:** the map, hubs (Phase 1) and order generation (Phase 2). **Not built yet:** typing free-text addresses, the solver that plans driver routes, and the result screens.

## 2. Words you will see

| Word | Meaning |
|---|---|
| **Hub** | A place where parcels are kept and drivers start from. A scenario can have at most 10. |
| **Scenario** | One saved "what-if" setup: a set of hubs plus a wave of orders. Example: "Seed 375" with 6 hubs and 30 orders. |
| **Order** | One customer delivery: a spot on a road, how many parcel units (1–3), and how long the handover at the door takes (2–4 minutes). |
| **Wave** | One batch of orders planned together. Replacing the hubs starts a new wave, which clears the orders. |
| **Reachable / in reach** | An order is in reach of a hub if a driver can get there within **5 km of road driving** from that hub, following one-way streets. Every order must be in reach of at least one hub. |
| **Generated from** | The hub the generator used to create an order. It is **not** the hub that will deliver it; the solver picks that later. |
| **Revision** | A numbered version of a scenario. Every change (add, remove, edit hub) creates a new revision. Old revisions are never changed, so you can go back to them. |
| **Seed** | A number that controls random hub generation. The same seed always gives the same hubs, so everyone sees the same demo. |
| **Capacity** | How many parcels a hub can handle per wave (a "wave" is one batch of deliveries). |
| **Booked** | Capacity already used by other work. **Free capacity = capacity − booked.** |
| **Dispatch delay** | How long a hub takes to get a driver out. Formula: `60 s + 150 s × (booked ÷ capacity)`, rounded up. A busier hub is slower. The `s` means seconds. |
| **5 km road reach** | Every street a driver can get to within 5 km of driving from the hub, following one-way rules. Shown as blue lines on the map: dark near the hub, light far away. |
| **Snapping** | Hubs must sit on a road. When you click the map, the app moves your point to the nearest road. |

## 3. Why scenarios are saved

- **Same input, same answer.** In later phases the solver will run on one exact saved revision, such as "Seed 375, revision 2". If you change a hub afterwards, that creates revision 3 and leaves revision 2 untouched. This lets you compare two solver runs fairly, because they used identical hubs and orders.
- **History and undo.** The History list, Restore and the Undo button all work by reading older saved revisions.
- **Reload and share.** The link in the browser address bar (`?s=...`) points to a saved scenario. A refresh, or sending the link to someone using the same server, shows the same state.
- **Safe edits.** If two browser tabs edit the same scenario, the second one gets a conflict message instead of silently overwriting the first.

Scenarios live in one file: `backend/var/dispatch.sqlite3`. It stores each scenario's name and every revision (hubs, seed, source information). It does not store the road map itself, and it stores no personal data.

## 4. Before you start

You need:

- **Python 3.11 or newer**
- **Node.js 20 or newer** (with npm)
- **Git**

Check them:

```powershell
python --version
node --version
```

## 5. First-time setup (Windows PowerShell)

Open a terminal in the project folder (`Dispatch-Labs`).

**Backend (the service that holds the road map and saves scenarios):**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

**Frontend (the web page):**

```powershell
cd ..\frontend
npm install
npm run build
```

`npm run build` creates `frontend/dist`. The backend serves that folder, so you only need one server running.

## 6. Run the app

```powershell
cd backend
.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000
```

Open **http://127.0.0.1:8000/** in your browser.

- Leave that terminal open while you use the app. Press `Ctrl+C` to stop it.
- If you change backend code, stop it with `Ctrl+C` and start it again.
- The first time, the app creates a demo scenario ("Demo · seed 375") for you.

**For developers changing the frontend:** run the backend as above, and in a second terminal:

```powershell
cd frontend
npm run dev
```

Then open http://localhost:5173. It reloads as you edit. Run `npm run build` again before you rely on port 8000 to show your changes.

**If port 8000 is already in use:** an older copy is still running. Close its terminal, or use another port, for example `--port 8010`, and open that port instead.

## 7. Using the app

The screen has three parts: a **left panel** (controls), the **map** with a summary bar and toolbar, and a **right panel** (hub details).

### The summary bar (top of the map)

| Card | Meaning |
|---|---|
| Hubs | How many hubs are in this scenario, out of 10 |
| Free capacity | Total free units across all hubs |
| Avg. dispatch | Average dispatch delay across hubs |
| Road network within 5 km | Share of the area's road intersections that are within 5 km driving of at least one hub |

### Add a hub by clicking the map

1. Click **Place hub on map** (left panel or bottom toolbar), or press **A**.
2. Click a street inside the dotted boundary.
3. The right panel shows the nearest road point it snapped to and how far it moved your click. Type a name (optional), set **capacity** and **booked**, and check the delay preview.
4. Click **Add hub**.

Press **Esc** to cancel at any time.

A click is refused, with a reason shown, if it is outside the study area, more than 300 m from a road, on the same road point as an existing hub, or the scenario already has 10 hubs.

### Look at a hub

Click a hub on the map or in the right panel list. You get:

- **Free / Booked / Dispatch** numbers and a capacity bar with the delay formula worked out.
- **5 km road reach**: bars showing how many streets are 0–1 km, 1–2 km and so on from the hub, drawn on the map as blue lines. Use the switch to hide it.
- **Location** and, for imported hubs, the **Source** (publisher, date, link).
- An **Edit** box to rename the hub or change capacity and booked, then **Save changes**.
- **Remove**. A message with **Undo** appears for a few seconds.

Click the empty map or press **Esc** to go back to the hub list.

### Orders (left panel, Orders section)

Orders need at least one hub first.

| Control | What it does |
|---|---|
| **Seed** and **Orders** | The seed for random orders and how many to make (0–200). Same seed + same hubs = same orders. |
| **Generate wave** | Replaces all orders with a new wave. Changes to **Regenerate wave** once orders exist. |
| **Random order** | Adds one more random order, continuing the same seed. |
| **Place on map** (or press **O**) | Click a street to add an order yourself. The right panel shows which hubs can reach that spot and how far by road. Choose parcel units and handover time, then **Add order**. |
| **Clear all** | Removes all orders, with an Undo. |

Below the buttons: the **seed**, how many orders were **requested**, and how many were **accepted**.

A clicked order is refused, with the reason shown, if it is outside the study area, more than 300 m from a road, not within 5 km by road of any hub, or the scenario already has 200 orders.

**On the map:** orders are small orange dots, and hollow dots are ones you placed. Click one to see:
- its address (made up; Phase 2 does not read real addresses yet);
- parcel units and handover time;
- every hub that can reach it, with road distance. A solid orange line goes to the hub that generated it, and dashed lines go to the others.

**Selecting a hub** fades the orders it cannot reach, and its details show "X of Y orders within 5 km".

**Right panel → Orders tab:** a table of all orders (ID, area, units, handover minutes, generating hub and distance). Use **Reachable from** to show only the orders one hub can reach. **Shared reach** counts the orders that more than one hub can reach.

**When hubs change:**
- **Replace hubs** starts a new wave, so all orders are cleared.
- **Placing** a hub keeps the orders and adds the new hub to their reach.
- **Removing** a hub also removes any order that no other hub can reach. The message says how many, and **Undo** brings them back.

### Generate hubs (left panel)

The three tabs under **Generate hubs**:

| Tab | What it does |
|---|---|
| **Random** | Makes 1–10 random hubs from a seed. Same seed = same hubs. The dice button picks a new seed. |
| **Library** | Uses a location file stored on the server in `backend/data/sites/`. Right now there is one sample file with 7 rows; 2 are skipped on purpose to show how problems are reported. |
| **Upload** | Lets you choose a JSON file from your computer. |

Two buttons apply the choice:

- **Replace hubs**: swaps the hubs in the current scenario (creates a new revision, so you can undo it from History).
- **As new scenario**: keeps your current scenario and creates a separate one.

If some rows are rejected (outside the area, missing source link, and so on), a yellow box lists each skipped row and why.

**File format for Library and Upload:** a JSON array, where each item has `name`, `lat`, `lon`, `role`, `publisher`, `source_url` (must start with https), and `source_date` (YYYY-MM-DD).

### History, undo and restore

- **History** (left panel) lists every revision with a short description and time. Click one to view it.
- Viewing an old revision is **read-only**. A bar at the top of the map offers **Restore** (copies that old version forward as the newest) or **Back to latest**.
- Nothing is ever lost: restoring adds a new revision instead of deleting the later ones.

### Manage scenarios

Click the scenario name at the top of the left panel.

- Click a scenario to open it.
- Hover over one to **rename** (pencil) or **delete** (bin). Delete asks you to confirm and removes the scenario and its whole history for good.
- **New blank scenario** starts an empty map. Then click streets to place hubs.
- If you delete the scenario you're viewing, the app opens the next one, or a blank one if none are left.

### Map options (bottom toolbar)

| Button | What it does |
|---|---|
| Select / Place hub / Place order | Switch between looking at the map, adding hubs, and adding orders |
| Streets / OSM | **Streets** is the built-in offline map. **OSM** loads OpenStreetMap tiles from the internet. If you're offline it falls back to Streets. |
| − / + / fit | Zoom out, zoom in, or zoom to show all hubs |
| ⓘ | **Map data**: where the map comes from, snapshot date, and graph version |

**Keyboard shortcuts:** **A** toggles placing hubs, **O** toggles placing orders. **Esc** cancels placement, then leaves place mode, then clears the selection.

**Hub shapes on the map:** dark squares are generated hubs, blue circles are hubs you placed, and other shapes are imported ones. The legend shows only the kinds currently on the map.

## 8. A quick walkthrough

1. Start the server and open http://127.0.0.1:8000/.
2. Look at the demo hubs. Click hub 1 and see its blue 5 km reach.
3. Click **Place hub on map**, then click a street. Name it and click **Add hub**.
4. Click **Remove** on it, then **Undo** in the message at the bottom.
5. In **Orders**, click **Generate wave**. Click an order dot to see which hubs can reach it.
6. Press **O**, click a street, and add your own order.
7. Open **History** and click an older revision. Click **Back to latest**.
8. Open the scenario menu and create a **New blank scenario**.

## 9. Run the tests

```powershell
cd backend
.venv\Scripts\python -m pytest -q
```

All 50 tests should pass. They check the road graph, hub generation, imports, snapping, revisions, conflicts, scenario rename and delete, and orders (including the exact 5,000 m rule).

## 10. Common problems

| Problem | Fix |
|---|---|
| Page says "Can't reach the planning service" | The backend isn't running. Start it (section 6). |
| New buttons or features are missing (for example, clicks on the map fail) | An old backend is still running. Stop it with `Ctrl+C` and start it again. |
| `Address already in use` / port 8000 busy | Another copy is running. Close it, or use `--port 8010`. |
| Page is blank or old after a frontend change | Run `npm run build` in `frontend` and refresh the browser. |
| "Graph mismatch" error at startup | The road-graph file in `backend/data/graph/` doesn't match its recorded checksum. Get the original files again from the repository. |
| The map is plain, with no street names or tiles | That's the offline map and is expected. Switch to **OSM** only if you have internet. |
| You want a clean start | Stop the server, delete `backend/var/dispatch.sqlite3`, start again. All saved scenarios are removed. |

## 11. What is not built yet

| Phase | Adds |
|---|---|
| 2. Demand | Orders are **done**. Typing free-text addresses is still to do |
| 3. Optimization | The solver that picks hubs and assigns drivers |
| 4. Results | Deadline control and route replay on real roads |
| 5. Evaluation | Comparing methods and a rehearsed demo |

## 12. Where things are

| Folder or file | What it holds |
|---|---|
| `backend/` | The service (FastAPI) that holds the road map and saves scenarios |
| `backend/data/graph/` | The saved Bengaluru road network and map layers |
| `backend/data/sites/` | Location files for the **Library** tab |
| `backend/var/dispatch.sqlite3` | The database of saved scenarios (created automatically) |
| `frontend/` | The web page (React, Leaflet) |
| `docs/` | Project design documents. `docs/phases/handoff/01-map.md` lists the exact API for Phase 1. |
