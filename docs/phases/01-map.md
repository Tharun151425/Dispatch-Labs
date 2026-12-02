# Phase 1 · Map and scenario

**Build.** Establish React/Leaflet and FastAPI entry points, SQLite revisions and a graph preparation command. Select and document the study boundary, road extract and attribution. Package a small road fixture for tests and the full attributed city graph for class. Add source/seed/count controls, distinct candidate markers and locality details. Support an optional curated site import with role and provenance validation.

**Gate.** Load the city and create six distinct candidate sites twice from the same seed. IDs, snapped coordinates and profile must match. Confirm an outside-city source row is excluded and a missing optional location file leaves synthetic generation usable. Disconnect the tile provider and verify streets remain visible. Hand over the graph checksum, boundary source and scenario contract.
