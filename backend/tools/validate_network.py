#!/usr/bin/env python3
"""Strict QA for the generated Maharashtra station graph."""
from __future__ import annotations
import json, sys
from collections import defaultdict, deque
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "backend/app/data/maharashtra_full.json")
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
if len(comps) > 20 and len(comps[0]) < max(100, int(len(stations)*0.5)):
    raise SystemExit("FAIL: graph is still heavily fragmented")
print("PASS: topology sanity checks passed")
