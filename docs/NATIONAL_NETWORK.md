# The national rail network

`backend/app/data/india_full.json` is the station graph the simulator runs on.
It is built by `backend/tools/build_full_india.py` from the OpenStreetMap
railway extract stored next to it (`india_railways.geojson.gz`,
`india_stations.geojson.gz`), in under a minute:

```bash
python backend/tools/build_full_india.py
python backend/tools/validate_network.py backend/app/data/india_full.json 5 0.95
```

(Inside Docker: `REBUILD_NETWORK=1 docker compose up --build`.)

## Result

| | Previous build | Current build |
|---|---|---|
| Stations in the graph | 9,133 | 9,115 |
| Sections (station-to-station edges) | 9,830 | 10,831 |
| Separate pieces | 1,101 | **1** |
| Largest connected piece | 346 stations (3.8%) | **9,115 (100%)** |

Distances over the graph against published rail distances:

| Route | Graph | Published |
|---|---|---|
| New Delhi – Chennai Central | 2,179 km | 2,175 km |
| Mumbai CSMT – Howrah | 1,959 km | 1,968 km |
| Chennai Central – Howrah | 1,644 km | 1,661 km |
| Bhopal – New Delhi | 702 km | 702 km |
| Nagpur – Itarsi | 297 km | 297 km |
| Vijayawada – Chennai Central | 431 km | 431 km |
| Jammu Tawi – New Delhi | 576 km | 577 km |
| Mumbai Central – Ahmedabad | 491 km | 492 km |

## Why the previous build fell apart

1. **Crossings became junctions.** `unary_union` splits every pair of lines
   that cross, so flyovers and rail-over-rail bridges turned into false
   junctions. The new build connects tracks only where OSM ways share a
   vertex, which is how OSM records a real junction.
2. **Metro stations on mainline track.** 920 metro / monorail / light-rail
   stations (their track is not in the extract) were snapped onto Indian
   Railways lines up to 2 km away, or onto the nearest track anywhere. Only
   IR stations and halts are used now.
3. **Short edges cut lines.** Duplicate OSM nodes of one station sit a few
   metres apart, and any station-to-station edge under 50 m (or track piece
   under 20 m) was dropped. With stations acting as walls in the walk, every
   such pair split a line in two. Duplicates are merged (53) and short edges
   are kept.
4. **Gaps were barely repaired.** Only endpoint-to-endpoint gaps under 150 m
   were bridged.

## How gaps are repaired now

Every repair is direction-checked so parallel tracks are never stitched
together sideways, and every repair link is written to
`backend/app/data/india_topology_qa.geojson` (open it in geojson.io or QGIS
to review). In the app, the map key has a switch that highlights the 162
sections that cross a repaired gap.

| Pass | What it fixes | Count |
|---|---|---|
| Near-miss snapping | A track end that stops up to 40 m short of another track (15 m inside an already-connected piece) and points at it | 3,010 |
| Facing breaks | Two track ends pointing at each other across a missing mapped section (up to 1.5 km; 600 m within one piece) | 694 |
| Bridging pieces | A track end facing a separate piece of network (up to 3 km; tighter angle above 1 km) | 164 |
| Joining cut-off lines | A line of at least 3 km still cut off, joined by its best-aligned gap up to 5 km | 3 |

The three joined lines are listed in `india_build_report.json`
(`piece_joins`), e.g. the 127 km Gwalior – Sheopur line, whose connecting
section is missing from OSM during gauge conversion.

## Other rules

- **Stations attach to their whole corridor:** every track within 40 m of the
  nearest one, plus parallel tracks up to 100 m that no other station is
  closer to. Up and down lines and loops meet at the station, as they do in
  reality through crossovers.
- **Borders:** the extract reaches a few km into Bangladesh and Pakistan. The
  28 foreign stations found act as walls during the walk and are then
  removed, so no route crosses a border.
- **Dedicated Freight Corridors:** sections running mainly on DFC track are
  `freight_only` (58). Passenger routing never uses them; where the DFC runs
  beside the main line the walk prefers the main line.
- **Not attached:** 70 stations are more than 600 m from any mapped track and
  are left out rather than linked to the wrong line.

## Data provenance

Track and station geometry come from OpenStreetMap (© OpenStreetMap
contributors, ODbL). It is not an official Indian Railways dataset; see
[OFFICIAL_DATA_SOURCES.md](OFFICIAL_DATA_SOURCES.md) for the official maps
used to check it.
