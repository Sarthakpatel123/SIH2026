# Rail-Twin

A live digital twin of the Indian Railways network for section control: the
whole national network as one connected graph, trains running on real track
geometry, incident injection (flood, track failure), automatic rerouting,
freight booking and OR-Tools what-if forecasts. Built for Smart India
Hackathon 2026.

- **9,138 stations and 10,858 track sections in one connected network**,
  built from OpenStreetMap. Distances match published rail distances to
  within a few percent (New Delhi – Chennai 2,179 km against 2,175 km).
  See [docs/NATIONAL_NETWORK.md](docs/NATIONAL_NETWORK.md).
- Real long-distance services seeded on it (Rajdhanis, Shatabdis, freight
  out of Dhanbad, Korba, Visakhapatnam...), routed station by station.
- Two small synthetic demo networks for presentations.

## Run it

### Docker (one command)

```bash
docker compose up --build
```

Open <http://localhost:3000>. The backend API is also exposed on
<http://localhost:8000>.

### Local development

Backend (Python 3.12):

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows; on macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

Frontend (Node 22), in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. Vite proxies `/api` and `/ws` to port 8000.

> On Windows, keep the project in a short path (e.g. `C:\dev\SIH2026`).
> Very long paths break OR-Tools' DLL loading inside the virtualenv.

## Using it

- **Run / Pause**, speed (1×, 2×, 5× simulated minutes per tick), **Auto-routing**
  and **Reset** are in the top bar, next to the network clock.
- **Search** by station name, station code (`NGP`), train number (`12951`),
  zone (`NCR`, `North Central`, `Prayagraj`) or region (`Mumbai`, `Kashmir`).
- **Simulation regions** sit at the top of the Zones tab: the networks around
  **Jammu** (Pathankot - Jammu - Katra - the Chenab bridge - the Kashmir valley
  to Baramulla), **Mumbai** (the Western, Central, Harbour and Trans-Harbour
  suburban lines, the Thal and Bhor ghats, the port line to Nhava Sheva) and
  **Lucknow** (the lines to Kanpur, Ayodhya, Gonda, Rae Bareli, Sultanpur,
  Sitapur and Hardoi). Each has its own timetable: 25 workings in Jammu, 54 in
  Mumbai (mostly suburban locals) and 30 in Lucknow, real trains on their real
  routes plus representative locals and freight. A region's page works like a
  zone's, lists its lines and its disruption areas (see below). Link one with
  `#region=mumbai`.
- **Zones** lists every railway zone with the trains in it now. A zone's page
  shows its headquarters, divisions and network, live figures for the zone,
  every train in it or heading into it, and all its stations; it can also
  flood the zone's busiest section to show rerouting. While a zone is open the
  map fades everything outside it. Zone pages can be linked directly, e.g.
  `http://localhost:5173/#zone=NCR`.
- **North Central Railway** has its own timetable of 41 workings: Rajdhanis,
  Shatabdis, Gatimaan and Vande Bharat on the Delhi - Kanpur - Prayagraj and
  Delhi - Agra - Jhansi main lines, local MEMUs, and coal, cement, stone and
  container freight that uses the Eastern freight corridor. Departures are
  compressed into the first ninety minutes so the zone fills up quickly.
- Click a **station** for its nameboard, connections and the trains heading
  there; a **train** for its route, position, delay, hold/release and reroute;
  a **track section** to flood it or fail it (which closes it in both
  directions), limit its speed or reopen it, and to forecast the effect of
  closing it.
- **Plan** books freight trains between any two stations and runs closure
  what-ifs. **Trains** lists every working on the network.
- The map key can highlight the sections that cross a repaired gap in the
  OpenStreetMap data.

### How the simulation runs

- **Speed buttons only change playback.** The simulation always advances in
  half-minute steps; 1×, 2× and 5× run one, two or five simulated minutes per
  tick, so journey times, delays and punctuality are the same at any speed.
- **Real speeds.** Each kind of train has its top speed (Gatimaan and Vande
  Bharat 160, Rajdhani and Shatabdi 130, Mail/Express 110, MEMU, DEMU and
  Mumbai locals 100, freight 75 on ordinary lines and 100 on the freight
  corridors). Lines have limits: 130 km/h on double lines, 100 on single lines
  and across suburban Mumbai, 160 between Delhi and Agra, 40 on the Thal and
  Bhor ghats (`regions.py`, `SPEED_SECTIONS`). Journey times come within a few
  percent of the real ones: the Kanpur Shatabdi takes about 5 h, a CSMT -
  Kalyan slow local 1 h 25 min.
- **Real stops.** Locals, MEMUs, DEMUs and passenger trains stop everywhere;
  Rajdhanis, Shatabdis and Vande Bharats only at the stations their timetable
  lists; Mail/Express trains also at major stations; fast locals only at the
  fast-line stations; freight only at its ends. Trains run straight through the
  stations where they don't stop.
- **Signalling.** On a single line only one train at a time is allowed between
  two stations, in either direction. On double lines each direction has its own
  track. Mumbai and NCR's double lines have automatic signalling, so trains
  follow each other a block (1.2 km) apart and never overtake on one track.
  Elsewhere one train per track is allowed between two stations.
- **Priority and precedence.** Trains rank, highest first: relief trains;
  Rajdhani, Shatabdi, Vande Bharat, Gatimaan, Duronto and Tejas; mail and
  express; fast locals; other locals, MEMUs, DEMUs and passenger trains;
  freight. When trains want the same track or platform, the higher one goes
  first. As section controllers give precedence, a lower-priority train about
  to leave a station waits there when a higher-priority train would otherwise
  be held up behind it, or at the far end of a single line, and the higher one
  goes first. It waits only when the minutes the other train saves, weighted by
  priority (each rank counts double the one below), outweigh its own, for at
  most 20 minutes at one station, and only where the station has a line for it
  to wait on. Over a simulated day on the national network this cuts premium
  trains' average delay from 15 to 4 minutes and mail and express trains' from
  24 to 12, for a few minutes more on locals and freight. A train's page shows
  its priority, and a train giving way says which train it waits for.
- **Timetables.** Every working has a timetable. A train's page shows each
  next stop's due time and, when it is late, its expected time; a station's
  page shows an arrivals board.
- **Speed restrictions.** Besides flooding or failing a section, it can be
  limited to 30 or 60 km/h for fog, rain or track work: trains keep running,
  more slowly, until the limit is lifted.
- **Demos.** The Mumbai, Jammu and Lucknow region pages and the NCR zone page
  have a **Start demo** button (`demos.py`). It resets the simulation, runs it
  to a busy moment and, a few minutes later, plays an incident: monsoon rain
  flooding three sections in a row between Sion and Ghatkopar, landslides that
  close the Kashmir valley line beyond Banihal and beyond Anantnag (two
  sections apart), a track failure closing two sections out of Lucknow towards
  Barabanki, fog between Aligarh and Tundla. Nobody knows how long the
  closures will last, so trains go round them (see below); each stays until
  the presenter reopens it from the page. Zone and region pages show the last
  hour's arrivals, the share on time and the delay rerouting saved.

### How incidents, holds and reroutes behave

- **Closures stay until reopened.** A flood or a failure closes every line
  of the section, in both directions. Only the controller ends it, with
  **Reopen** on the section's page or in the incident lists (**Lift speed
  limit** for a speed limit). The controller may say how long it is expected
  to last; by default the time is **not known**. The incident shows it:
  "since 14:02, reopening time not known", "expected to reopen around 14:20",
  or "overdue" once that time has passed.
- A train already on a section that floods or fails **stops where it is** and
  waits there until the section reopens. It never jumps back to the station
  behind it.
- **Shared track.** In the map data some sections run over the same rails as
  others: lines sharing the approach to a big station, or through sections
  that skip a station. Closing a section also closes every section drawn on
  the same rails for 250 m or more, so no train runs over the closed track;
  they reopen with it. Only the section you closed is drawn and listed as
  closed; the others say which closed section they share track with. A train
  already past the shared stretch runs on.
- **Disruption areas.** Storms, floods and landslides often put several
  sections out of use at once. Each region has stretches where this can
  happen, listed on its page: Mumbai's Central line (Dadar - Thane), Western
  line (Bandra - Borivali), Harbour line (Wadala Road - Vashi) and Bhor ghat;
  Jammu's Kashmir valley (Banihal - Srinagar), Chenab bridge line (Katra -
  Banihal) and Pathankot - Jammu Tawi; Lucknow - Barabanki, Lucknow - Kanpur
  over the Ganga bridge and Lucknow - Rae Bareli. Opening one shows it on the
  map; it can then be flooded or failed for two to six sections, in a row or
  here and there, and reopened all at once. The two demo networks have three areas each, on the Overview tab
  (`regions.py`, `DISRUPTION_AREAS`; `network_catalog.py` for the demo
  networks).
- **Reopening time not known** (none given, or the expected time has
  passed): trains heading for the closed section take another route at once,
  instead of running up to the station before it and waiting. A train already
  standing at the station before it waits up to 10 minutes in case the
  section reopens, then takes another route, turning back if that is the way
  round. The new route runs on ahead where it can, and turns back where that
  is the only way or quicker by 15 minutes or more. If the section reopens
  before a diverted train reaches the point where its detour leaves its booked
  route, the train goes back to its booked route. Trains with no other route
  at all wait at the station before the section until it reopens.
- **Reopening time known:** trains take a detour only when it beats waiting
  for their turn on the section: the time until it reopens plus the trains
  that will use it first (any stopped on it, and those already waiting at its
  ends, from both ends of a single line). A train that will only get there
  after it has reopened and the queue has gone keeps its route; one waiting at
  the section weighs the detour again every five minutes. Once the expected
  time passes without the section reopening, the time is no longer known and
  trains go round as above.
- Without auto-routing, trains wait at the station before a closed section.
- **Hold train** stops a train at the station it is at, or at the next one if
  it is between stations. **Reroute train** works the same way: a train
  between stations runs on to the next one and takes the new route from there.
- A train's **delay** is the time it has lost: waiting for platforms, sections
  and junctions, stopped by an incident, held by the controller, and the extra
  running time of a detour. A train is on time if it arrives no more than
  15 minutes late.
- The **closure forecast** compares the delay a closure causes, once with
  trains holding and once with auto-routing, each against the same period
  without the closure. It runs on a copy of the live network, so the live
  simulation keeps going meanwhile.
- **Relief trains.** Flooding or failing a section (from its page, a zone
  or region page, a disruption area or a demo) sends a relief train from the
  nearest terminal to the section; for a disruption area, one train to the
  first section. It has right of way over other trains and may use the
  freight corridors, works at the section until it reopens, then runs back
  and stands by for the next incident. The section's page, the incident
  lists and the relief train's own page show where it is.

## Architecture

```
backend/                 FastAPI + OR-Tools (Python)
  app/
    main.py              REST + WebSocket API, tick loop
    simulation.py        SimulationEngine: movement, signalling, stops, timetables, incidents, rerouting
    optimizer.py         CP-SAT departure ordering and what-if forecasting
    demos.py             the four ready-made demos and the incident each one plays
    zones.py             railway zones: names, clean station assignment, summaries
    regions.py           Jammu, Mumbai and Lucknow regions: lines, platforms, track counts, line speeds, disruption areas
    region_timetables.py the three regions' timetables
    network.py           shortest safe paths (Dijkstra on section length)
    network_catalog.py   registered networks (India + two demo networks)
    network_india_full.py  loads india_full.json, seeds national services and the NCR timetable
    data/
      india_full.json            the national station graph (generated)
      india_build_report.json    build statistics and repairs
      india_topology_qa.geojson  every gap-repair link, for review
      india_*.geojson.gz         OpenStreetMap source extract
  tools/
    build_full_india.py  builds india_full.json from the OSM extract
    station_fixes.json   stations and short stretches of line the OSM extract lacks or mislabels
    validate_network.py  topology checks (run at Docker build)
  postgis/               optional PostGIS loader (see docs/POSTGIS_TILE_PIPELINE.md)

frontend/                React + Vite + MapLibre GL
  src/
    App.jsx              layout and state
    components/          RailMap, TopBar, Inspector, SearchBox, Legend, Nameboard...
    panels/              Overview, Trains, Plan, station/train/section views, what-if
    hooks/               useLiveState (WebSocket), useTopology (HTTP)
    lib/                 topology indexing, train positioning, map style, search
```

The frontend downloads the topology once from `GET /api/topology` (gzipped,
with an ETag) and then receives ~0.55 s live ticks over `/ws/state`
(trains; occupied, closed and speed-restricted sections; incidents; events;
the running demo; and the last hour's figures per zone and region). A
train's route, stops and timetable are sent only when they change.

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/topology?server_id=` | Stations, full track geometry, zone and region summaries, disruption areas |
| GET | `/api/servers` | Available networks |
| POST | `/api/server/select` | Switch the active network |
| POST | `/api/run`, `/api/speed`, `/api/optimizer`, `/api/reset` | Simulation controls |
| POST | `/api/track/control` | Close a section in both directions (`flood`, `track_failure`, `block`), limit its speed (`restrict` with `limit_kmh`) or reopen it (`clear`); optional `duration_min` is the expected duration (left out: not known) |
| POST | `/api/area/disrupt` | Close several sections of a disruption area: `area_id`, `pattern` (`continuous` or `scattered`), `count`, `action` (`flood` or `track_failure`), optional `duration_min` |
| POST | `/api/area/clear` | Reopen every section of a disruption area (`area_id`) |
| POST | `/api/demo` | Start a zone's or region's ready-made demo (`area_type` `zone` or `region`, `area_id` such as `NCR` or `mumbai`) |
| POST | `/api/hold`, `/api/route` | Hold/release a train, reroute it |
| POST | `/api/freight-order` | Book a freight working |
| POST | `/api/whatif` | Forecast a closure with and without rerouting |
| WS | `/ws/state` | Server metadata, then live ticks |

## Rebuilding the national network

```bash
python backend/tools/build_full_india.py
```

Takes under a minute and rewrites `india_full.json`, the build report and the
QA file. `backend/tools/station_fixes.json` patches the OpenStreetMap extract
first. It adds 23 stations OSM maps only as station areas, among them
Coimbatore, Katpadi, Madurai and Mysuru Junctions, Chennai Beach, Tenali,
Madgaon, Firozpur Cantonment, Varanasi Junction, Bandra Terminus, Wadala Road,
the Harbour and Trans-Harbour stations from Vashi to Airoli, Reasi, Gomti
Nagar and Badshahnagar. It corrects mislabelled ones: Barabani near Asansol
was tagged as Barabanki Junction, Ambiyapur as a second Phaphund, Manmad had
no code, and three stations carried another station's code. It also draws the
unmapped stretches of the Harbour line between Kharghar and Panvel. Docker can
do it at image build time:
`REBUILD_NETWORK=1 docker compose up --build`. The backend image refuses to
build if the network is fragmented (more than 5 pieces, or a largest piece
under 95% of stations).

## Optional extras

- Self-hosted basemap (roads, rivers, place names under the network):
  [docs/BASEMAP_SELFHOST.md](docs/BASEMAP_SELFHOST.md).
- PostGIS / Martin vector-tile pipeline:
  [docs/POSTGIS_TILE_PIPELINE.md](docs/POSTGIS_TILE_PIPELINE.md)
  (`docker compose --profile gis up`).
- Earlier change notes: [docs/history/](docs/history/).

## Data

Rail geometry and stations: © OpenStreetMap contributors (ODbL). Not an
official Indian Railways dataset; see
[docs/OFFICIAL_DATA_SOURCES.md](docs/OFFICIAL_DATA_SOURCES.md).

This is a simulator. It is not for real-world train movement.
