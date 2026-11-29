#!/usr/bin/env python3
"""Filter a station JSON by the official Maharashtra district boundary.

Input JSON format:
  {"stations": [{"id": ..., "lat": ..., "lng": ...}], "edges": [...]}

Usage:
  python tools/filter_maharashtra_stations.py input.json output.json

Stations are retained when their coordinate is covered by the Maharashtra
district polygons. Edges are retained only when both endpoints survive.
"""
import json, sys
from pathlib import Path
from shapely.geometry import Point, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
BOUNDARY = ROOT / "backend" / "app" / "data" / "maharashtra.geojson"

def load_boundary():
    data = json.loads(BOUNDARY.read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]) for f in data["features"]])

def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: python tools/filter_maharashtra_stations.py input.json output.json")
    src, dst = map(Path, sys.argv[1:])
    data = json.loads(src.read_text(encoding="utf-8"))
    geom = load_boundary()

    stations = [
        s for s in data.get("stations", [])
        if s.get("lat") is not None and s.get("lng") is not None
        and geom.covers(Point(float(s["lng"]), float(s["lat"])))
    ]
    kept = {s["id"] for s in stations}
    edges = [
        e for e in data.get("edges", [])
        if e.get("from_id") in kept and e.get("to_id") in kept
    ]

    out = dict(data)
    out["stations"] = stations
    if "edges" in data:
        out["edges"] = edges
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"input stations: {len(data.get('stations', []))}")
    print(f"Maharashtra stations: {len(stations)}")
    print(f"input edges: {len(data.get('edges', []))}")
    print(f"Maharashtra edges: {len(edges)}")

if __name__ == "__main__":
    main()
