#!/usr/bin/env python3
"""Show exactly which edges (if any) a set of named stations have in the
built graph -- settles whether a station that looks disconnected on the
map genuinely has no/few edges, or has edges the frontend isn't drawing.

Usage:
    docker compose exec backend python /app/check_stations.py /app/app/data/maharashtra_full.json \
        Pusla "Warud Orange City" Narkher Mowad Tinkheda Kalambha Katol Hiwarkheda
"""
import sys, json
from collections import defaultdict

def main():
    path = sys.argv[1]
    names = [n.lower() for n in sys.argv[2:]]
    raw = json.load(open(path, encoding="utf-8"))
    stations = {s["id"]: s for s in raw["stations"]}

    adj = defaultdict(list)
    for e in raw["edges"]:
        adj[e["from_id"]].append((e["to_id"], e["length"], len(e.get("geometry", []))))
        adj[e["to_id"]].append((e["from_id"], e["length"], len(e.get("geometry", []))))

    for want in names:
        matches = [s for s in stations.values() if want in s["name"].lower()]
        if not matches:
            print(f"'{want}': NO STATION MATCH")
            continue
        for s in matches:
            edges = adj.get(s["id"], [])
            print(f"{s['name']} ({s['id']}) @ {s['lat']:.5f},{s['lng']:.5f}: {len(edges)} edge(s)")
            for other_id, length, npts in edges:
                other = stations.get(other_id)
                oname = other["name"] if other else "?"
                print(f"    -> {oname} ({other_id}), {length:.2f} km, geometry pts={npts}")
        print()

if __name__ == "__main__":
    main()
