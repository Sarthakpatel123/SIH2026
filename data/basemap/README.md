# Basemap data

Drop the regional PMTiles extract here as `india.pmtiles` (or whatever
`VITE_BASEMAP_PMTILES_URL` points at). See `../../docs/BASEMAP_SELFHOST.md`
in the project root for the one-time command to produce it.

This directory is bind-mounted read-only into the `frontend` container
at `/usr/share/nginx/basemap-data` (see `docker-compose.yml`) and served
at `/basemap-data/` by nginx. It's intentionally kept out of git (see
`.gitignore` in this folder) -- the file is a few hundred MB and doesn't
belong in version control.

If this directory is empty, the app still runs fine: the self-hosted
basemap layer just renders blank underneath the existing GeoOverlay/
PostGIS layers until the file is added, same graceful-degradation
behaviour as the rest of the tile pipeline.
