#!/usr/bin/env python3
"""For each disconnected component, find its closest station-pair distance
to every other component -- tells you whether a gap is a genuine small
data hole (tens-hundreds of meters) worth bridging, or a real separation.

Usage:
    docker compose exec backend python /app/find_component_gaps.py /app/app/data/maharashtra_full.json
"""
import sys, json, math
from collections import defaultdict

def haversine(a, b):
    lon1, lat1 = a; lon2, lat2 = b
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * r * math.asin(math.sqrt(h))

def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/app/app/data/maharashtra_full.json"
    raw = json.load(open(path, encoding="utf-8"))
    stations = {s["id"]: s for s in raw["stations"]}
    adj = defaultdict(set)
    for e in raw["edges"]:
        adj[e["from_id"]].add(e["to_id"])
        adj[e["to_id"]].add(e["from_id"])

    seen = set()
    components = []
    for sid in stations:
        if sid in seen:
            continue
        stack, comp = [sid], set()
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            stack.extend(n for n in adj[cur] if n not in comp)
        seen |= comp
        components.append(comp)
    components.sort(key=len, reverse=True)

    print(f"{len(components)} components: sizes = {[len(c) for c in components]}\n")

    # Full pairwise nearest-neighbor: for every component, find its single
    # closest OTHER component (not just vs the largest one) -- a small
    # island can be geometrically much closer to another small island than
    # to the main network, and only checking against the main component
    # hides that.
    def closest_pair(comp_a, comp_b):
        best = None
        for a in comp_a:
            pa = (stations[a]["lng"], stations[a]["lat"])
            for b in comp_b:
                pb = (stations[b]["lng"], stations[b]["lat"])
                d = haversine(pa, pb)
                if best is None or d < best[0]:
                    best = (d, a, b)
        return best

    print("Nearest OTHER component for each component (pairwise, not just vs main):\n")
    for i, comp in enumerate(components):
        best_overall = None
        for j, other in enumerate(components):
            if i == j:
                continue
            d, a, b = closest_pair(comp, other)
            if best_overall is None or d < best_overall[0]:
                best_overall = (d, j, a, b)
        d, j, a, b = best_overall
        print(f"Component #{i+1} (size {len(comp)}) -- nearest is component #{j+1} (size {len(components[j])}):")
        print(f"  closest pair: {stations[a]['name']} ({a})  <-->  {stations[b]['name']} ({b})")
        print(f"  straight-line distance: {d*1000:.0f} m\n")

if __name__ == "__main__":
    main()
