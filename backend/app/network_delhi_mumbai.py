"""
Delhi-Mumbai Trunk for Rail-Twin: the real Delhi Jn -> Mathura -> Agra ->
Gwalior -> Jhansi -> Bhopal -> Itarsi -> Bhusaval -> Manmad -> Kalyan ->
Mumbai CST route -- the historic Great Indian Peninsula Railway main line,
India's original 1853 trunk corridor and still the classic Delhi-Mumbai
route used by the Punjab Mail / Frontier Mail / GT Express family of
trains, joining Northern Railway, North Central Railway, West Central
Railway and Central Railway territory in one line.

This is the corridor that finally connects the Delhi-side zones to the
Mumbai-side zone: it terminates at Kalyan Jn and Mumbai CST using the
exact same real coordinates already used for those two stations in the
existing Mumbai Suburban zone's data, so the two zones visually meet at
the same real point on the India map even though each zone still runs
its own independent simulation engine.

Data provenance -- the highest fidelity tier of any Northern/Central
corridor built so far:

  - 18 stations in real order, ALL 18 (100%) at exact real coordinates
    individually sourced from each station's own Wikipedia infobox (or
    Wikidata where the infobox omitted a coordinate): Delhi Jn, Mathura
    Jn, Agra Cantt, Dholpur Jn, Morena, Gwalior Jn, Jhansi Jn, Lalitpur
    Jn, Bina Jn, Bhopal Jn, Itarsi Jn, Khandwa Jn, Bhusaval Jn, Manmad
    Jn, Nasik Road, Igatpuri, Kalyan Jn, Mumbai CST.
  - No interpolated stations this time -- every anchor on this corridor
    has an individually sourced coordinate, unlike the Northern Trunk
    (13/26) or Delhi-Lucknow Trunk (16/18).
  - This is a single linear corridor (like the other two trunks), not a
    loop. Track curve geometry is a straight 2-point line per edge --
    geometry_source="wikipedia_verified" throughout.
  - Real total route length reconstructs to ~1412 km via haversine
    point-to-point distance, consistent with the real Delhi-Mumbai
    distance via this route (commonly quoted ~1384 km by rail; the
    haversine total runs slightly long because it's straight-line
    great-circle distance between anchors rather than actual track
    curvature, which is expected and noted here rather than corrected
    away).
  - This is one real trunk route among several ways to reach Mumbai
    from Delhi (the other major one runs via Kota-Ratlam-Vadodara on
    Western Railway and is not modeled here) -- it's the historic GIPR
    route, not the only route.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "delhi_mumbai_trunk.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

DELHI_MUMBAI_STATIONS: List[Station] = [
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


def make_delhi_mumbai_edges() -> List[Edge]:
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


# Linear corridor (not a loop), same waypoint-expansion approach used by
# the other real corridors: seed trains as a handful of end-to-end and
# regional workings, then expand each waypoint pair into the full
# station-by-station path via BFS over the real adjacency.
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
    dict(id="MP-101", type="passenger", waypoints=["DLI", "CSTM"], speed=0.22, dep_tick=0),
    dict(id="MP-102", type="passenger", waypoints=["CSTM", "DLI"], speed=0.22, dep_tick=3),
    dict(id="MF-201", type="freight",   waypoints=["BSL", "KYN"],  speed=0.13, dep_tick=6),
    dict(id="MP-103", type="passenger", waypoints=["DLI", "BPL"],  speed=0.20, dep_tick=9),
    dict(id="MP-104", type="passenger", waypoints=["BPL", "CSTM"], speed=0.20, dep_tick=12),
    dict(id="MF-202", type="freight",   waypoints=["JHS", "BSL"],  speed=0.13, dep_tick=15),
    dict(id="MP-105", type="passenger", waypoints=["CSTM", "MMR"], speed=0.20, dep_tick=18),
    dict(id="MP-106", type="passenger", waypoints=["DLI", "GWL"],  speed=0.20, dep_tick=21),
]

DELHI_MUMBAI_TRAIN_SEED = [
    dict(id=s["id"], type=s["type"], route=_expand_waypoints(s["waypoints"]), speed=s["speed"], dep_tick=s["dep_tick"])
    for s in _SEED_WAYPOINTS
]
