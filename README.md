# Rail-Twin

Virtual railway digital-twin: live simulation, disaster injection, automatic
rerouting, and CP-SAT-backed what-if comparisons — the SIH prototype, as a
real client/server app instead of a single-file demo.

## Architecture

```
backend/   FastAPI + OR-Tools
  app/
    models.py       Station / Edge / Train dataclasses
    network.py       Static 6-station / 7-track topology + BFS alt-pathing
    simulation.py     SimulationEngine — the tick loop, movement, conflicts
    optimizer.py       CP-SAT: weighted departure ordering + what-if forking
    schemas.py          Pydantic request bodies
    main.py               FastAPI app: WebSocket feed + REST control endpoints

frontend/  React (Vite)
  src/
    hooks/useSimSocket.js   WebSocket client, auto-reconnect
    api.js                    REST client for control actions
    components/                NetworkView, EventLog, MetricsBar, TrainTable,
                                 WhatIfPanel, FreightOrderForm
    App.jsx                      Layout
```

The backend runs the simulation continuously in an asyncio background task
and broadcasts full state over WebSocket to every connected browser — the
frontend is a thin renderer, so multiple judges/screens can watch the same
live simulation.

## Run it

### Option A — Docker Compose (recommended)
```bash
docker compose up --build
```
- Backend: http://localhost:517300 (WebSocket at `/ws/state`)
- Frontend: http://localhost:5173

### Option B — run locally without Docker

Backend:
```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Frontend (separate terminal):
```bash
cd frontend
npm install
npm run dev
```
Then open http://localhost:5173.

## What to demo

1. Hit **RUN**. Eight trains start moving across the network; single-track
   segments genuinely queue trains and resolve the queue via the OR-Tools
   scheduler in `optimizer.resolve_departure_order` (not a fixed rule).
2. Hit **TRIGGER FLOOD**. The Central Junction↔Riverside track blocks, an
   emergency relief train is dispatched from the depot, and any train that
   needed that segment either reroutes (optimizer ON) or queues and
   accumulates delay (optimizer OFF) — toggle it live to show the contrast.
3. Use the **freight order** form to spawn a new shipment train on demand —
   this is the "business requests transport" flow from the original pitch.
2. Use **What-If** to fork the live state and run two 120-minute forward
   simulations (no reroute vs reroute) through OR-Tools/BFS without touching
   the running simulation, and see the predicted delay saved.

## Extending this

- Swap the in-memory `SimulationEngine` state for PostgreSQL if you want
  persistence across restarts / historical replay.
- `find_alt_path` is a plain BFS (shortest hop-count); swap in a weighted
  Dijkstra over `network.py` if you add distance- or capacity-based routing.
- `resolve_departure_order` currently optimizes one contended edge at a
  time; a full network-wide CP-SAT model (all trains, all edges, one solve)
  is the natural next step if you want provably network-optimal schedules
  rather than local per-edge optimization.
- Add authentication + separate dashboards per actor (railway controller,
  business, disaster authority) as described in the original architecture.

## Train post-mission lifecycle

Completed trains should no longer remain permanently parked at delivery hubs.
The intended lifecycle is:

`RUNNING → COMPLETED → SERVICING (if needed) → RETURNING → AVAILABLE`

If a safe route home is unavailable, the train should remain in `RETURN_WAIT`
until routing can be restored. Available trains can then be reused for the next
freight assignment instead of spawning unnecessary new consists.


## v3 control-room improvements
- Flood and track-failure incidents render as red blocked track sections with explicit labels.
- Automatic diversion routing excludes blocked infrastructure.
- Routing metrics are separated from public punctuality; no-arrival punctuality is reported as N/A.
- Freight orders can reuse an AVAILABLE freight consist at its origin.
- Completed trains return to their home terminal when a safe route exists and then become AVAILABLE.
- Dispatcher manual routing and holds remain available.


## v3.1 control-room improvements

- Routing efficiency is derived from actual route decisions rather than a static score.
- Public on-time performance remains `N/A` until completed timetable arrivals exist.
- Clicking a train selects it and highlights its planned route.
- Clicking a track selects it for infrastructure control.
- Dispatcher can change a train route, hold/release a train, flood a track, simulate track failure, block a track, or clear a track.
- Blocked edges are excluded from safe-path routing; affected services are identified in the incident and routing panels.
- Manual routes, automatic reroutes, failed routes, and infrastructure incidents are reflected in the operational log and routing metrics.


## v4.0 service lifecycle

Passenger and freight consists now remain in service instead of disappearing after
a completed trip. Each physical unit has a stable `unit_id` while its working/service
number changes on each turnaround (`P-101`, `P-101-R1`, `P-101-R2`, ...). The simulator
forms a safe next working at the destination/home terminal and routes it through the
current infrastructure state. Emergency consists retain the separate lifecycle:
complete relief work, return to the emergency depot, then become AVAILABLE.

The control room therefore tracks both the physical consist and the operating working.
Manual route control and automatic incident rerouting operate on the physical unit,
while the current service number is what operators see on the map and in the fleet table.


## v4.1
Completed passenger/freight workings are retained in the same physical consist. On-time performance is calculated across completed arrivals, and each turnaround gets a new working number while preserving the stable unit identifier.

## v4.2 — multi-failure fixes

- Fixed: two simultaneous incidents on the *same* track (e.g. a short flood
  and a longer track failure both targeting one edge) could cause the edge
  to unblock prematurely when the shorter incident's timer elapsed, even
  though the longer one was still active. `trigger_disaster`/`control_track`
  now refuse to stack a second incident on an edge that already has one
  active (matching behavior across both entry points), and
  `_maybe_clear_disaster` independently double-checks before physically
  unblocking an edge, as defense in depth.
- Fixed: delivered freight consists were left permanently in a `completed`
  state and never returned to `available`, silently breaking the documented
  "reuse an AVAILABLE freight consist at its origin" behavior and leaving
  delivered consists accumulating in memory indefinitely. Freight consists
  now return to `available` at the delivery station on completion — still a
  one-shot delivery (no automatic new working is formed), but ready to be
  claimed by the next freight order that originates there.
- The header's quick FLOOD/FAILURE buttons now disable only when *their own*
  target edge already has an active incident, rather than whenever any
  incident exists anywhere on the network — consistent with the dispatcher
  panel's multi-select track control, and with the backend's support for
  concurrent incidents on different edges.
- `counts` in the WebSocket state payload now always declares a `completed`
  key (defaulting to 0) instead of only appearing dynamically, so frontend
  consumers don't need special-case handling for an undeclared bucket.

## Docker local access

Run:

```bash
docker compose down
docker compose up --build
```

Open the frontend at **http://localhost:5173**. The backend is exposed on **http://localhost:8000**. The frontend uses the Nginx proxy for `/api/*` and `/ws/*`, so the browser does not need to call port 8000 directly.



## Maharashtra boundary filter

`backend/app/data/maharashtra.geojson` contains the district-level Maharashtra
boundary used for point-in-polygon station filtering. `tools/filter_maharashtra_stations.py`
keeps stations whose coordinates fall inside the boundary and removes edges
whose endpoints are filtered out.

The current archive does **not** contain the previously reconstructed 1,322-station
Maharashtra source dataset, so this patch does not fabricate or regenerate that
dataset. Once that source JSON is supplied, run:

```bash
python tools/filter_maharashtra_stations.py input.json output.json
```

## Maharashtra state network expansion

The project now includes `maharashtra_master`, a unified Maharashtra simulation
zone built from the real datasets already present in this project:

- Mumbai suburban network
- Mumbai-Pune-Solapur corridor
- Maharashtra section of the Konkan Railway
- Bhusaval-Bhusaval? correction: Maharashtra section of the Delhi-Mumbai trunk (Bhusaval, Manmad, Nashik Road, Igatpuri, Kalyan, Mumbai CST)

Shared stations are deduplicated by station ID, so the branches meet in one graph
rather than appearing as disconnected copies. The expansion intentionally does
not invent the missing 1,322-station statewide source that was discussed earlier;
that source is not contained in this archive. When that source is supplied, the
same boundary filter can be applied to replace/extend this integration.

## Full Maharashtra geographic network

The project now includes `tools/build_full_maharashtra.py`. It builds the statewide
Maharashtra graph from georeferenced Indian railway station and track GeoJSON sources,
using the supplied Maharashtra district polygons for exact point-in-polygon filtering.
It preserves source rail geometry on graph edges and does not create synthetic straight
tracks. Run `python tools/build_full_maharashtra.py` from the repository root before
starting the backend. The generated `backend/app/data/maharashtra_full.json` is then
available for integration as the `MH-FULL` network.


## Local startup (recommended for the demo)

### 1. Start the backend with Docker
From the project root:

```bash
docker compose down --remove-orphans
docker compose up --build
```

The backend will be available at http://localhost:8000. Leave this terminal running.

### 2. Install and run the frontend manually
Open a **second terminal** and run:

```bash
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173.

The Vite development server is already configured to proxy `/api` and `/ws` to the Docker backend on port 8000, so you do **not** need to change API URLs.

### If `npm` is not recognized
Install the current Node.js LTS release, then close and reopen Command Prompt/PowerShell and verify:

```bash
node -v
npm -v
```

Then repeat `npm install` and `npm run dev`.

### Important
Do not run the frontend Docker service for this setup. The frontend is intentionally run with Vite on port 5173 so you can edit the React UI directly.


## V25 stability notes
- National topology QA is warning-only for disconnected components; invalid edges and zero-junction graphs still fail.
- National demo train seeds are restricted to the largest connected component so seeded services have valid routes.
- Overview maps suppress ordinary station markers at low zoom and never fan trains away from their projected rail position.
- The zone control grid is forced to a single map-first column, with analytics below the map.
