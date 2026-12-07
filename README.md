# Dispatch Lab

A teaching workspace for CV375TGH, Freight Transportation Systems and Logistics. A teacher plans courier hubs and delivery waves on an offline Bengaluru road map.

| Folder | What it is |
|---|---|
| `docs/` | Design package. Start with [docs/README.md](docs/README.md). New here? Read the [team guide](docs/USER-GUIDE.md) |
| `backend/` | FastAPI + SQLite service: pinned OSM road graph, candidate sites, scenario revisions |
| `frontend/` | React + TypeScript + Vite + Leaflet workspace with an offline vector basemap |
| `parcel-atlas/` | Earlier static prototype (reference only) |

Current status: **Phase 1 · Map and scenario** is complete and **Phase 2 · Demand** order generation is done (address preview pending). See [docs/phases/handoff/](docs/phases/handoff/).

## Quick start (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev        # open http://localhost:5173
```

Or run `npm run build` once; the backend then serves the app at http://127.0.0.1:8000/.

Tests: `cd backend; .venv\Scripts\python -m pytest -q`.
