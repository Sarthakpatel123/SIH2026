"""
Northern Trunk Corridor for Rail-Twin: the historic Delhi Junction ->
Ambala Cantt -> Ludhiana -> Jalandhar -> Amritsar main line, the backbone
of the real Northern Railway zone (headquartered at New Delhi).

Data provenance -- same fidelity tier as Delhi Ring / Chennai South Line:

  - All 26 station names and their real order (Delhi -> Amritsar, following
    the real Delhi-Kalka line as far as Ambala Cantt, then the real
    Ambala-Attari line the rest of the way) are cross-checked against each
    station's individual Wikipedia article and, where present, its Wikidata
    "adjacent station / connecting line" statements.
  - 13 of 26 stations have exact real coordinates from their individual
    Wikipedia infoboxes: Delhi Jn, Sonipat Jn, Panipat Jn, Karnal,
    Kurukshetra Jn, Ambala Cantt Jn, Rajpura Jn, Khanna, Ludhiana Jn,
    Jalandhar Cantt, Ramidi Halt, Dhilwan, Amritsar Jn.
  - The other 13 (Subzi Mandi, Adarsh Nagar Delhi, Narela, Rathdhana,
    Ganaur, Samalkha, Gharaunda, Taraori, Nilokheri, Shahabad Markanda,
    Sirhind Jn, Phillaur Jn, Phagwara Jn) are real stations in the correct
    real sequence, with coordinates LINEARLY INTERPOLATED between the
    nearest two verified anchors -- not individually surveyed.
  - This is a single linear corridor (like Chennai), not a loop (like Delhi
    Ring). Track curve geometry is a straight 2-point line per edge --
    geometry_source="anchor_interpolated".
  - Real total route length reconstructs to ~438 km, consistent with the
    real Delhi-Amritsar distance (~450 km) given the interpolation.

This is a first slice of "Northern Railway", not the whole zone: NR
genuinely has ~763 stations across 5 divisions (Delhi, Ambala, Firozpur,
Lucknow, Moradabad). This corridor covers the single most important trunk
route through 3 of those divisions.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "northern_trunk.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

NORTHERN_STATIONS: List[Station] = [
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


def make_northern_edges() -> List[Edge]:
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


# Linear corridor (not a loop), same waypoint-expansion approach as Chennai
# and Delhi Ring: seed trains as a handful of end-to-end and regional
# workings, then expand each waypoint pair into the full station-by-station
# path via BFS over the real adjacency.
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
    dict(id="NP-101", type="passenger", waypoints=["DLI", "ASR"],       speed=0.20, dep_tick=0),
    dict(id="NP-102", type="passenger", waypoints=["ASR", "DLI"],       speed=0.20, dep_tick=3),
    dict(id="NF-201", type="freight",   waypoints=["DLI", "LDH"],       speed=0.12, dep_tick=6),
    dict(id="NP-103", type="passenger", waypoints=["DLI", "UMB"],       speed=0.18, dep_tick=9),
    dict(id="NP-104", type="passenger", waypoints=["UMB", "ASR"],       speed=0.18, dep_tick=12),
    dict(id="NF-202", type="freight",   waypoints=["LDH", "ASR"],       speed=0.12, dep_tick=15),
    dict(id="NP-105", type="passenger", waypoints=["ASR", "UMB"],       speed=0.18, dep_tick=18),
    dict(id="NP-106", type="passenger", waypoints=["DLI", "KKDE"],      speed=0.18, dep_tick=21),
]

NORTHERN_TRAIN_SEED = [
    dict(id=s["id"], type=s["type"], route=_expand_waypoints(s["waypoints"]), speed=s["speed"], dep_tick=s["dep_tick"])
    for s in _SEED_WAYPOINTS
]
