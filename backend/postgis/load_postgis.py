"""Load a compiled network artifact (e.g. app/data/india_full.json) into
PostGIS so Martin can serve it as vector tiles.

This is a separate, one-off tool -- deliberately NOT part of the FastAPI
backend image or its dependency set. The running simulator never talks to
Postgres; it keeps owning live state exactly as it does today. This script
only pushes the static topology (station locations/kind, track
centrelines/lengths), which is all a vector-tile base layer needs.

Usage (see docker-compose.yml's `tile-loader` service for the containerised
form):

    python load_postgis.py \
        --network-id india_full \
        --network-name "India Rail Network -- Full Geographic" \
        --json /data/india_full.json \
        --dsn postgresql://railtwin:railtwin@postgis:5432/railtwin

Only stations with real (non-zero) lat/lng are loaded -- the synthetic demo
networks (fictional x/y sector maps) have no meaningful geographic
projection and are intentionally left out of the tile pipeline. They keep
rendering exactly as they do today, via the existing SVG sector view.
"""
import argparse
import json
import sys

import psycopg2
from psycopg2.extras import execute_values


def build_station_rows(network_id, stations):
    rows = []
    skipped = 0
    for s in stations:
        lat, lng = s.get("lat", 0.0), s.get("lng", 0.0)
        if not lat and not lng:
            skipped += 1
            continue
        rows.append((
            network_id,
            s["id"],
            s.get("name") or s["id"],
            s.get("kind", "yard"),
            int(s.get("platforms", 2)),
            lng, lat,
        ))
    return rows, skipped


def build_track_rows(network_id, edges, station_by_id):
    rows = []
    skipped = 0
    for e in edges:
        a = station_by_id.get(e["from_id"])
        b = station_by_id.get(e["to_id"])
        if not a or not b:
            skipped += 1
            continue
        geometry = e.get("geometry") or []
        if len(geometry) > 1:
            # Already [[lng, lat], ...] -- see models.py's Edge.geometry.
            coords = geometry
        else:
            coords = [[a["lng"], a["lat"]], [b["lng"], b["lat"]]]
        if (not a["lat"] and not a["lng"]) or (not b["lat"] and not b["lng"]):
            skipped += 1
            continue
        wkt = "LINESTRING(" + ",".join(f"{lng} {lat}" for lng, lat in coords) + ")"
        rows.append((
            network_id,
            e["id"],
            e["from_id"],
            e["to_id"],
            float(e.get("length", 0.0)),
            bool(e.get("freight_only", False)),
            e.get("geometry_source", "synthetic"),
            wkt,
        ))
    return rows, skipped


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--network-id", required=True)
    p.add_argument("--network-name", required=True)
    p.add_argument("--json", required=True, help="Path to the compiled network JSON")
    p.add_argument("--dsn", required=True, help="PostGIS connection string")
    args = p.parse_args()

    with open(args.json, encoding="utf-8") as f:
        data = json.load(f)
    stations = data["stations"]
    edges = data["edges"]

    station_rows, stations_skipped = build_station_rows(args.network_id, stations)
    station_by_id = {s["id"]: {"lat": s.get("lat", 0.0), "lng": s.get("lng", 0.0)} for s in stations}
    track_rows, tracks_skipped = build_track_rows(args.network_id, edges, station_by_id)

    if not station_rows:
        print(
            f"No stations with real lat/lng found in {args.json} -- this looks like a "
            "synthetic-only network, which the tile pipeline intentionally skips. "
            "Nothing to load.",
            file=sys.stderr,
        )
        sys.exit(1)

    conn = psycopg2.connect(args.dsn)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO railway_networks (id, name) VALUES (%s, %s)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name
                """,
                (args.network_id, args.network_name),
            )

            # Full replace-on-reload for this network only -- simplest correct
            # behaviour when re-running the loader after a data rebuild
            # (station/edge ids can be renumbered between OSM extracts).
            # ON DELETE CASCADE on railway_networks is not used here on
            # purpose: we want re-running the loader to be a clean swap for
            # THIS network_id without ever touching other networks' rows.
            cur.execute("DELETE FROM railway_tracks WHERE network_id = %s", (args.network_id,))
            cur.execute("DELETE FROM railway_stations WHERE network_id = %s", (args.network_id,))

            execute_values(
                cur,
                """
                INSERT INTO railway_stations
                    (network_id, id, name, kind, platforms, geom)
                VALUES %s
                """,
                station_rows,
                template="(%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
            )

            execute_values(
                cur,
                """
                INSERT INTO railway_tracks
                    (network_id, id, from_id, to_id, length_km, freight_only, geometry_source, geom)
                VALUES %s
                """,
                track_rows,
                template="(%s, %s, %s, %s, %s, %s, %s, ST_SetSRID(ST_GeomFromText(%s), 4326))",
            )
    finally:
        conn.close()

    print(
        f"Loaded network '{args.network_id}': "
        f"{len(station_rows)} stations ({stations_skipped} skipped, no lat/lng), "
        f"{len(track_rows)} tracks ({tracks_skipped} skipped, missing endpoint)."
    )


if __name__ == "__main__":
    main()
