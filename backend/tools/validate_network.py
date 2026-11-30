#!/usr/bin/env python3
"""Topology QA for a generated station graph (india_full.json / maharashtra_full.json).

Usage: python backend/tools/validate_network.py backend/app/data/india_full.json [max_components] [min_largest_fraction] [national]
"""
from __future__ import annotations
import json, math, sys
from collections import defaultdict, deque
from pathlib import Path


def haversine_km(lon1, lat1, lon2, lat2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


path = Path(sys.argv[1] if len(sys.argv) > 1 else "backend/app/data/maharashtra_full.json")
# These two are tunable via argv because the sane definition of "too
# fragmented" depends on scale. Originally hardcoded for Maharashtra alone
# (a single, densely-interconnected state, where >20 disconnected islands
# or a largest component under half of all stations really does mean the
# graph is broken). At all-India scale, legitimate disconnected islands are
# expected -- isolated narrow-gauge lines, gauge breaks, metro systems, and
# plain gaps in OSM tagging between states -- so reusing the Maharashtra
# thresholds unmodified will fail national builds that are actually fine.
# Defaults below match the original hardcoded behavior exactly (nothing
# changes for existing Maharashtra-only invocations); callers building
# larger/multi-region graphs should pass looser values explicitly.
max_components = int(sys.argv[2]) if len(sys.argv) > 2 else 20
min_largest_fraction = float(sys.argv[3]) if len(sys.argv) > 3 else 0.5
national_mode = len(sys.argv) > 4 and sys.argv[4].lower() in {"national", "warn-only"}
data = json.loads(path.read_text(encoding="utf-8"))
stations = {s["id"]: s for s in data.get("stations", [])}
adj = defaultdict(set)
invalid = 0
for e in data.get("edges", []):
    a, b = e.get("from_id"), e.get("to_id")
    if a not in stations or b not in stations or a == b:
        invalid += 1
        continue
    adj[a].add(b); adj[b].add(a)

deg = {sid: len(adj[sid]) for sid in stations}
seen=set(); comps=[]
for sid in stations:
    if sid in seen: continue
    q=deque([sid]); seen.add(sid); c=[]
    while q:
        u=q.popleft(); c.append(u)
        for v in adj[u]:
            if v not in seen:
                seen.add(v); q.append(v)
    comps.append(c)
comps.sort(key=len, reverse=True)

print(f"Stations: {len(stations)}")
print(f"Edges: {len(data.get('edges', []))}")
print(f"Connected components: {len(comps)}")
print(f"Degree 0: {sum(d == 0 for d in deg.values())}")
print(f"Degree 1: {sum(d == 1 for d in deg.values())}")
print(f"Degree 2: {sum(d == 2 for d in deg.values())}")
print(f"Degree >=3: {sum(d >= 3 for d in deg.values())}")
print(f"Invalid edges: {invalid}")
print("Largest components:")
for i,c in enumerate(comps[:15],1):
    print(f"  {i:02d}. {len(c):3d} | " + ", ".join(stations[x].get("name",x) for x in c[:12]))

if not stations:
    raise SystemExit("FAIL: no stations")
if invalid:
    raise SystemExit("FAIL: invalid/self-loop edges")
if sum(d >= 3 for d in deg.values()) == 0:
    raise SystemExit("FAIL: zero junction candidates")
if (not national_mode) and len(comps) > max_components and len(comps[0]) < max(100, int(len(stations) * min_largest_fraction)):
    # Before failing, measure WHY it's fragmented rather than let the next
    # fix be another blind constant guess. For every station outside the
    # largest component, find its distance to the nearest station that IS
    # in the largest component. This distinguishes two very different
    # problems that look identical from the component count alone:
    #   - gaps mostly under a couple km -> the endpoint-bridging distance
    #     threshold (ENDPOINT_BRIDGE_KM in build_full_india.py) is too
    #     tight for national-extract data quality; raise it.
    #   - gaps mostly tens of km or more -> these are genuinely separate
    #     pieces of track (real islands, or stations that never matched to
    #     any line at all); a bigger bridge distance won't help, and the
    #     fix is elsewhere (station-to-track matching, or the threshold in
    #     THIS script really is the thing to loosen further).
    main_coords = [(stations[sid]['lng'], stations[sid]['lat']) for sid in comps[0]
                   if 'lng' in stations[sid] and 'lat' in stations[sid]]
    if main_coords:
        bucket_edges = [0.5, 1, 2, 5, 20]
        bucket_labels = ['<0.5km', '0.5-1km', '1-2km', '2-5km', '5-20km', '>=20km']
        buckets = [0] * len(bucket_labels)
        checked = 0
        for c in comps[1:]:
            for sid in c:
                s = stations[sid]
                if 'lng' not in s or 'lat' not in s:
                    continue
                checked += 1
                best = min(haversine_km(s['lng'], s['lat'], mlon, mlat) for mlon, mlat in main_coords)
                for bi, edge in enumerate(bucket_edges):
                    if best < edge:
                        buckets[bi] += 1
                        break
                else:
                    buckets[-1] += 1
        print(f"Gap-to-main-component diagnostic ({checked} stations outside the "
              f"largest component, distance to nearest station IN it):")
        for lbl, cnt in zip(bucket_labels, buckets):
            pct = 100 * cnt / checked if checked else 0
            print(f"  {lbl:>8}: {cnt:5d} ({pct:4.1f}%)")
    raise SystemExit(f"FAIL: graph is still heavily fragmented "
                      f"({len(comps)} components > {max_components} allowed, "
                      f"largest={len(comps[0])} < {min_largest_fraction:.0%} of {len(stations)} stations)")
if national_mode and (len(comps) > max_components or len(comps[0]) < max(100, int(len(stations) * min_largest_fraction))):
    print("WARN: national graph is fragmented; preserving real disconnected components rather than inventing links")
print("PASS: topology sanity checks passed")
