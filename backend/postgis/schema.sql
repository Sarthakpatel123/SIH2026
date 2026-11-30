-- Railway topology schema for the vector-tile pipeline.
--
-- Deliberate scope: this database holds the STATIC reference topology only
-- (station locations/names/kind, track centrelines/lengths) -- the same
-- fields that basically never change tick-to-tick. It does NOT hold live
-- operational state (block occupancy, active incidents, freight load,
-- train positions). That stays exactly where it is today: in the FastAPI
-- simulator's in-memory Station/Edge objects, pushed to the browser over
-- the existing /ws/state and /ws/world sockets.
--
-- This split is the actual point of the migration: a government-grade GIS
-- stack renders "what the network looks like" from pre-built vector tiles
-- (cheap, cached, scales to any zoom, doesn't touch the simulator), and
-- overlays "what is happening on it right now" as a thin live layer on top.
-- Baking live/mutable columns into this table would mean regenerating
-- tiles every simulation tick, which defeats the purpose of tiling at all.
--
-- Run automatically on first boot via docker-entrypoint-initdb.d (see
-- docker-compose.yml's postgis service). Safe to re-run manually --
-- everything is CREATE ... IF NOT EXISTS / OR REPLACE.

CREATE EXTENSION IF NOT EXISTS postgis;

-- One row per network (india_full, maharashtra_full, ...). Lets one
-- database serve tiles for every geo-rendered network without the tables
-- colliding, and lets the loader upsert one network at a time without
-- touching the others.
CREATE TABLE IF NOT EXISTS railway_networks (
  id   TEXT PRIMARY KEY,
  name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS railway_stations (
  network_id TEXT NOT NULL REFERENCES railway_networks(id) ON DELETE CASCADE,
  id         TEXT NOT NULL,
  name       TEXT NOT NULL,
  kind       TEXT NOT NULL DEFAULT 'yard',   -- yard | hub | city | depot
  platforms  INTEGER NOT NULL DEFAULT 2,
  geom       geometry(Point, 4326) NOT NULL,
  PRIMARY KEY (network_id, id)
);
CREATE INDEX IF NOT EXISTS railway_stations_geom_idx ON railway_stations USING GIST (geom);
CREATE INDEX IF NOT EXISTS railway_stations_network_idx ON railway_stations (network_id);

CREATE TABLE IF NOT EXISTS railway_tracks (
  network_id      TEXT NOT NULL REFERENCES railway_networks(id) ON DELETE CASCADE,
  id              TEXT NOT NULL,
  from_id         TEXT NOT NULL,
  to_id           TEXT NOT NULL,
  length_km       DOUBLE PRECISION NOT NULL DEFAULT 0,
  freight_only    BOOLEAN NOT NULL DEFAULT FALSE,
  geometry_source TEXT NOT NULL DEFAULT 'synthetic',  -- synthetic | smoothed | osm
  geom            geometry(LineString, 4326) NOT NULL,
  PRIMARY KEY (network_id, id)
);
CREATE INDEX IF NOT EXISTS railway_tracks_geom_idx ON railway_tracks USING GIST (geom);
CREATE INDEX IF NOT EXISTS railway_tracks_network_idx ON railway_tracks (network_id);

-- Mirrors the frontend's own zoom-tier declutter logic (NetworkView.jsx,
-- labelVisible): at country-scale zoom, only hub stations are worth a tile
-- feature at all. Martin auto-publishes this exactly like a table, but the
-- tile it produces at z0-6 is a fraction of the size of the full station
-- set -- the filtering happens once here, server-side, instead of shipping
-- every station to the browser and filtering client-side on every frame.
CREATE OR REPLACE VIEW railway_stations_hubs AS
  SELECT network_id, id, name, kind, platforms, geom
  FROM railway_stations
  WHERE kind = 'hub';
