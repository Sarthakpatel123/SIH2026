# Self-hosting the basemap (Phase 1 GIS migration, step 2)

## What changed

The app no longer depends on `tiles.openfreemap.org` at runtime. The dark
basemap style is now built entirely from same-origin assets:

| Piece | Where it comes from now |
|---|---|
| Style layers (roads, water, labels, colours) | Generated at runtime by [`@protomaps/basemaps`](https://www.npmjs.com/package/@protomaps/basemaps) against its "dark" flavor -- an npm dependency, bundled into the app at build time, no runtime fetch. |
| Fonts + sprite icons | Vendored from [`protomaps/basemaps-assets`](https://github.com/protomaps/basemaps-assets) into `frontend/public/basemap-assets/` -- checked into this repo, ships in the built image, served same-origin by nginx. |
| Vector tile data | A regional **PMTiles** archive, read directly out of nginx via HTTP range requests (no separate tile-server container needed). **This is the one piece you have to provide** -- see below. |

If `data/basemap/` is empty, the app still runs fine -- the basemap layer
just renders blank underneath the existing `GeoOverlay`/PostGIS layers,
same graceful-degradation behaviour as the rest of the tile pipeline.
Nothing crashes; it just looks like the map did before any of this existed.

## Why this last piece can't be done for you here

A PMTiles basemap archive is a processed extract of world OpenStreetMap
data -- even clipped to a single country it's typically 200MB-1GB+
depending on zoom range. Producing or downloading it needs a real
internet connection to Protomaps' public build server, which this
development environment doesn't have. It's a one-time step, and it's a
single command.

## One-time setup

1. **Get the `pmtiles` CLI.** Either:
   - `npm install -g pmtiles` (installs the same CLI the JS library ships), or
   - download the standalone `go-pmtiles` binary for your OS from
     [GitHub Releases](https://github.com/protomaps/go-pmtiles/releases).

2. **Find a recent daily planet build.** Go to
   <https://maps.protomaps.com/builds/> and copy the URL for a recent
   date (these are multi-hundred-GB files, but `extract` below only
   downloads the tiles inside your bounding box via HTTP range requests
   -- it does not download the whole planet file).

3. **Extract India** (adjust the bbox for your actual region -- this one
   is `west,south,east,north` covering mainland India with margin):

   ```bash
   pmtiles extract https://build.protomaps.com/<DATE>.pmtiles \
     data/basemap/india.pmtiles \
     --bbox=68.0,6.5,97.5,37.5 \
     --maxzoom=12
   ```

   (`--maxzoom=12` keeps the file well under 1GB and is already sharper
   than this app's operational SVG overlay needs as a background layer --
   raise it later if you want closer basemap zoom detail. Drop it and
   `extract` defaults to the source's full zoom range, which is much
   bigger.)

4. **Start the stack as usual:**

   ```bash
   docker compose up --build
   ```

   nginx picks up `data/basemap/india.pmtiles` via the bind mount already
   wired into `docker-compose.yml` -- no rebuild needed to swap the file
   later, just replace it and refresh the page.

## Verifying it worked

- `curl -sI http://localhost:3000/basemap-data/india.pmtiles` should
  return `200 OK` with a `Content-Length` roughly matching the file size,
  and `Accept-Ranges: bytes`.
- Open the app -- the dark basemap (coastlines, roads, place names)
  should render underneath the existing station/track/train overlay. Pan
  and zoom; MapLibre requests byte ranges from that one file as needed,
  there's no per-tile network round trip to any third party.
- If it's still blank: check the browser console for `/basemap-data/`
  or `/basemap-assets/` 404s (wrong filename, or `data/basemap/` wasn't
  mounted -- check `docker compose config` shows the volume), and check
  `docker compose logs frontend` for nginx errors.

## Using a different region or a bigger extract later

Re-run `pmtiles extract` with a different `--bbox` (or drop it entirely
for a full-country/full-world file, though that gets large fast) and
overwrite `data/basemap/india.pmtiles` -- no code or config changes
needed, the filename and route stay the same. If you rename the file or
serve it from elsewhere entirely (e.g. a CDN-fronted bucket), set
`VITE_BASEMAP_PMTILES_URL` in `frontend/.env` instead (see
`frontend/.env.example`).
