"""
Konkan Railway (Maharashtra segment) for Rail-Twin: the real Panvel -> Roha
-> Mangaon -> Khed -> Chiplun -> Sangameshwar Road -> Ratnagiri -> Rajapur
Road -> Kankavli -> Sindhudurg -> Kudal -> Sawantwadi Road route -- the
Maharashtra portion of the Konkan Railway, the coastal line built by Konkan
Railway Corporation Limited (KRCL) in the 1990s to finally link Mumbai to
Mangaluru along the west coast. This is the line the Konkan Kanya Express,
Mandovi Express and Tutari Express run on. Second piece of the state-wise
Maharashtra build-out, after the Mumbai-Pune-Solapur line.

Panvel is shared with the existing Mumbai Suburban zone's data (same real
coordinates), so this zone visually joins the Mumbai Suburban zone on the
India map at that point, the same pattern used for Kalyan Jn / Mumbai CST
on the other two Maharashtra corridors. Still its own independent
simulation engine.

Data provenance:
  - 12 stations in real order, all 12 (100%) at exact real coordinates
    individually sourced from each station's own Wikipedia infobox (or
    Wikidata where the infobox omitted one): Panvel, Roha, Mangaon, Khed,
    Chiplun, Sangameshwar Road, Ratnagiri, Rajapur Road, Kankavli,
    Sindhudurg, Kudal, Sawantwadi Road.
  - No interpolated stations -- same full-fidelity tier as the other two
    Maharashtra corridors.
  - A single linear corridor (not a loop), stopping at Sawantwadi Road --
    the last major real station before the line crosses into Goa (Madure,
    Pernem, and on to Madgaon are real but outside Maharashtra, so not
    modeled here).
  - Real total route length reconstructs to ~380 km via haversine, in
    line with the real ~381 km Panvel-Sawantwadi Road distance on this
    route -- the closest haversine-to-real match of any corridor built so
    far, because the Konkan coast alignment is comparatively straight
    point-to-point compared to a ghat climb like Bhor Ghat.
  - Every edge is modeled single-track (capacity=1): the Konkan Railway
    was built predominantly single-line, and while stretches have since
    been doubled or are under doubling, no per-section doubling status is
    modeled here -- an honest simplification, not a claim that every
    section is still single-track today.
  - Many real intermediate halts on this line (Indapur, Veer, Anjani,
    Aravali Road, Vaibhavwadi Road, Zarap, and others) are not included --
    this models the major stations only, not every halt.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "konkan_maharashtra.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

KONKAN_MAHARASHTRA_STATIONS: List[Station] = [
    Station(
        id=s["id"],
        name=s["name"],
        x=0.0, y=0.0,
        lat=s["lat"], lng=s["lng"],
        kind=s["kind"],
        platforms=s["platforms"],
    )
    for s in _RAW["stations"]
]


def make_konkan_maharashtra_edges() -> List[Edge]:
    return [
        Edge(
            id=e["id"],
            from_id=e["from_id"],
            to_id=e["to_id"],
            length=e["length"],
            capacity=e["capacity"],
            geometry=e["geometry"],
            geometry_source=e["geometry_source"],
        )
        for e in _RAW["edges"]
    ]


# Linear corridor, same waypoint-expansion approach used by the other real
# corridors: seed trains as a handful of end-to-end and regional workings,
# then expand each waypoint pair into the full station-by-station path via
# BFS over the real adjacency.
def _expand_waypoints(waypoints: List[str]) -> List[str]:
    adj: dict = {}
    for e in _RAW["edges"]:
        adj.setdefault(e["from_id"], []).append(e["to_id"])
        adj.setdefault(e["to_id"], []).append(e["from_id"])

    def bfs(a: str, b: str) -> List[str]:
        from collections import deque
        q = deque([[a]])
        seen = {a}
        while q:
            path = q.popleft()
            if path[-1] == b:
                return path
            for nxt in adj.get(path[-1], []):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(path + [nxt])
        raise ValueError(f"no path between {a} and {b}")

    full: List[str] = [waypoints[0]]
    for a, b in zip(waypoints, waypoints[1:]):
        full.extend(bfs(a, b)[1:])
    return full


_SEED_WAYPOINTS = [
    dict(id="KK-101", type="passenger", waypoints=["PNVL", "SWV"],  speed=0.19, dep_tick=0),
    dict(id="KK-102", type="passenger", waypoints=["SWV", "PNVL"],  speed=0.19, dep_tick=3),
    dict(id="KK-201", type="passenger", waypoints=["PNVL", "RN"],   speed=0.20, dep_tick=6),
    dict(id="KK-202", type="passenger", waypoints=["RN", "PNVL"],   speed=0.20, dep_tick=9),
    dict(id="KF-301", type="freight",   waypoints=["ROHA", "KKW"],  speed=0.12, dep_tick=12),
    dict(id="KK-401", type="passenger", waypoints=["RN", "SWV"],    speed=0.19, dep_tick=15),
    dict(id="KK-402", type="passenger", waypoints=["SWV", "RN"],    speed=0.19, dep_tick=18),
    dict(id="KF-302", type="freight",   waypoints=["KUDL", "PNVL"], speed=0.12, dep_tick=21),
]

KONKAN_MAHARASHTRA_TRAIN_SEED = [
    dict(id=s["id"], type=s["type"], route=_expand_waypoints(s["waypoints"]), speed=s["speed"], dep_tick=s["dep_tick"])
    for s in _SEED_WAYPOINTS
]
