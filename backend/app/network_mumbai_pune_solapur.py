"""
Mumbai-Pune-Solapur Line for Rail-Twin: the real Mumbai CST -> Kalyan Jn ->
Karjat -> Lonavala -> Pune Jn -> Daund Jn -> Kurduvadi Jn -> Solapur route --
the other half of the original 1853 Great Indian Peninsula Railway network,
climbing the Bhor Ghat out of Karjat to Lonavala and running on to the
Deccan plateau. This is the real line the Deccan Queen / Deccan Express /
Udyan Express family of trains run on, and it's entirely within
Maharashtra -- the first piece of the state-wise build-out, following the
Delhi-Mumbai trunk.

Like the Delhi-Mumbai trunk, this corridor shares its first two stations
(Kalyan Jn and Mumbai CST) with the existing Mumbai Suburban zone's data,
using the exact same coordinates, so all three zones visually meet at the
same real points on the India map. It is still its own independent
simulation engine -- server ids scope station ids per-zone, so reusing
KYN/CSTM here is safe (confirmed against the engine registry before
building this).

Data provenance:
  - 8 stations in real order, all 8 (100%) at exact real coordinates
    individually sourced from each station's own Wikipedia infobox (or
    Wikidata where the infobox omitted one): Mumbai CST, Kalyan Jn,
    Karjat, Lonavala, Pune Jn, Daund Jn, Kurduvadi Jn, Solapur.
  - No interpolated stations -- same full-fidelity tier as the
    Delhi-Mumbai trunk.
  - A single linear corridor (not a loop). Track curve geometry is a
    straight 2-point line per edge -- geometry_source="wikipedia_verified"
    throughout.
  - Real total route length reconstructs to ~403 km via haversine
    point-to-point distance. This runs noticeably shorter than the
    commonly quoted ~448 km rail distance for this route (Mumbai-Pune
    ~192 km + Pune-Solapur ~256 km) -- more so than the other trunks --
    because the Karjat-Lonavala leg climbs the Bhor Ghat, one of the
    most sharply curved sections of track in India (numerous horseshoe
    curves and tunnels gaining ~600m of elevation in ~20km straight-line),
    so haversine understates it more than usual. Noted here rather than
    corrected away, same honest approach as the other real corridors.
  - Two smaller Central Railway branches this line touches -- Pune-Miraj
    (towards Kolhapur/Goa) and Daund-Manmad, Daund-Baramati -- are not
    modeled here; this is the direct Mumbai-Solapur main line only.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "mumbai_pune_solapur_trunk.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

MUMBAI_PUNE_SOLAPUR_STATIONS: List[Station] = [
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


def make_mumbai_pune_solapur_edges() -> List[Edge]:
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
    dict(id="DQ-101", type="passenger", waypoints=["CSTM", "PUNE"], speed=0.24, dep_tick=0),
    dict(id="DQ-102", type="passenger", waypoints=["PUNE", "CSTM"], speed=0.24, dep_tick=3),
    dict(id="UE-201", type="passenger", waypoints=["CSTM", "SUR"],  speed=0.20, dep_tick=6),
    dict(id="UE-202", type="passenger", waypoints=["SUR", "CSTM"],  speed=0.20, dep_tick=9),
    dict(id="MF-301", type="freight",   waypoints=["KYN", "SUR"],   speed=0.13, dep_tick=12),
    dict(id="MP-401", type="passenger", waypoints=["PUNE", "SUR"],  speed=0.21, dep_tick=15),
    dict(id="MP-402", type="passenger", waypoints=["SUR", "PUNE"],  speed=0.21, dep_tick=18),
    dict(id="MF-302", type="freight",   waypoints=["DD", "CSTM"],   speed=0.13, dep_tick=21),
]

MUMBAI_PUNE_SOLAPUR_TRAIN_SEED = [
    dict(id=s["id"], type=s["type"], route=_expand_waypoints(s["waypoints"]), speed=s["speed"], dep_tick=s["dep_tick"])
    for s in _SEED_WAYPOINTS
]
