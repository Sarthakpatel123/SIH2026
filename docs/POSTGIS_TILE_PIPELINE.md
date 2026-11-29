# Phase 1: PostGIS → Martin → MapLibre tile pipeline

> **Status (redesigned frontend):** this pipeline is optional. The app now
> draws the whole national network itself from `GET /api/topology` (one
> gzipped download, WebGL layers), so the frontend no longer has the
> `PostgisRailLayer` / "TILES" toggle described below, and `docker compose up`
> no longer starts PostGIS or Martin. To run the pipeline, use the opt-in
> profiles: `docker compose --profile gis up --build`, then the loader with
> `docker compose --profile gis --profile gis-tools run --rm tile-loader ...`.
> It remains useful for serving the network as vector tiles to other clients.

## What this is

The target architecture:

```
Railway operational data → PostGIS → vector-tile pipeline → internal tile server → MapLibre
```

This phase builds that pipeline for the STATIC railway topology (station
locations/names/kind, track centrelines/lengths) and wires it into the
existing map as a new base layer. It's additive: nothing about the current
app changes behaviourally. If you never run the loader, the app looks and
works exactly as it did before this change.

(The underlying basemap itself -- coastlines, roads, place names -- is a
separate concern from the railway topology this file covers. See
[`BASEMAP_SELFHOST.md`](BASEMAP_SELFHOST.md) for that.)

**Deliberate scope decision:** PostGIS holds topology, not live state.
Block occupancy, active incidents, freight load, and train positions stay
exactly where they are today -- in the FastAPI simulator's memory, pushed
over `/ws/state`. Baking mutable fields into PostGIS would mean
regenerating vector tiles every simulation tick, which defeats the point
of tiling. A real GIS stack splits it the same way: pre-built tiles for
"what the network looks like", a live feed for "what's happening on it
right now". `GeoOverlay` (the existing SVG layer) keeps owning that live
half completely unchanged.

## What was added

| Path | Purpose |
|---|---|
| `backend/postgis/schema.sql` | `railway_networks`, `railway_stations`, `railway_tracks` tables + a `railway_stations_hubs` view (mirrors the frontend's own low-zoom hub-only declutter tier, filtered server-side). |
| `backend/postgis/load_postgis.py` | ETL: reads a compiled network JSON (`app/data/india_full.json` etc.) and upserts it into PostGIS. Skips synthetic (non-geographic) networks automatically. |
| `backend/postgis/Dockerfile`, `requirements.txt` | Standalone container for the loader -- kept out of the main backend image on purpose, so the running simulator never gains a Postgres dependency. |
| `docker-compose.yml` | New `postgis` (PostGIS 16/3.4), `martin` (vector tile server, auto-discovers Postgres tables/views), and `tile-loader` (one-off, `profiles: ["tools"]` so it never runs on a plain `docker compose up`) services. |
| `frontend/nginx.conf` | New `/tiles/` location, same-origin proxy to `martin`, same pattern as the existing `/api/` and `/ws/` proxies. |
| `frontend/src/components/NetworkView.jsx` | New `PostgisRailLayer` component: adds Martin's `railway_tracks`/`railway_stations` as native MapLibre vector sources + a thin line/circle layer, filtered to the current network, sitting underneath the existing `GeoOverlay`. A `TILES: ON/OFF` button toggles it so you can visually compare against the current SVG-only rendering. |

## Running it

```bash
docker compose up --build
```

starts everything as before, plus `postgis` and `martin`. Then, once,
load a network's topology:

```bash
docker compose --profile tools run --rm tile-loader \
  --network-id india_full \
  --network-name "India Rail Network -- Full Geographic" \
  --json /data/india_full.json \
  --dsn postgresql://railtwin:railtwin@postgis:5432/railtwin
```

(swap `india_full` / the JSON path for `maharashtra_full` etc. to load
other geo networks -- run it once per network.)

## Verifying it worked

- `curl http://localhost:3001/catalog` -- Martin should list `railway_stations`, `railway_tracks`, and `railway_stations_hubs` as available sources once the loader has run.
- Open the app, drill into the India network, and toggle the new **TILES** button top-right of the map. With it on you should see a faint slate-grey line/dot layer underneath the existing coloured stations/trains -- that's PostGIS data rendering as native MapLibre vector tiles. With it off, the map looks exactly as it did before this change.
- If tiles don't appear: check `docker compose logs martin` first (most likely cause is the loader hasn't been run yet, or `--dsn`/`--network-id` was mistyped), then the browser console for `/tiles/railway_tracks` request failures.

## Martin config note

This wires Martin up in its zero-config, auto-discovery mode (point it at
`DATABASE_URL`, it publishes every geometry-bearing table/view it finds).
That's the most version-robust option to ship without being able to test
against your exact Martin release here. If you want to pin exactly which
columns/sources are published (recommended before production), add an
explicit `martin/config.yaml`, mount it into the `martin` service, and
pass `--config /config.yaml` -- check `docker compose exec martin martin
--help` for the config schema of the version you pulled, since it has
changed across Martin releases.

## Phase 2 status

Both follow-ups originally listed here are now done:

1. **Self-host the basemap, drop OpenFreeMap.** Done -- see
   [`BASEMAP_SELFHOST.md`](BASEMAP_SELFHOST.md) for the full writeup.
   `frontend/src/lib/mapStyle.js` now builds the dark basemap style entirely
   from same-origin assets (fonts/sprites vendored into
   `frontend/public/basemap-assets/`, style layers generated by
   `@protomaps/basemaps`, vector tiles read from a regional PMTiles
   extract served by nginx) instead of fetching
   `https://tiles.openfreemap.org/styles/dark` at runtime. The one manual
   step -- producing the PMTiles extract itself, which needs a real
   internet connection this environment doesn't have -- is documented
   there as a single `pmtiles extract` command.

2. **Thin `GeoOverlay` down to only the live layer.** Done. It now only
   draws its own station circle when there's live state to show
   (occupied, signal-locked, or the selected train's current node);
   everything else relies on the PostGIS/Martin tile layer underneath for
   its dot, and falls back to drawing every dot itself if that tile layer
   is off (no loader run yet, or `TILES: OFF` toggled) so there's no
   regression when PostGIS hasn't been set up.
