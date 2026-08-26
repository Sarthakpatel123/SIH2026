"""
Delhi Ring Railway for Rail-Twin.

Data provenance -- same fidelity tier as Chennai South Line, read before
treating this as equivalent to Mumbai's route-polyline-reconstructed data:

  - All 21 station names and their real clockwise order (starting at Hazrat
    Nizamuddin) are real, cross-checked between Wikipedia's "List of railway
    stations in Delhi" (clockwise Ring Railway template order) and real
    inter-station distances published on individual India Rail Info station
    pages -- both sources independently place Lajpat Nagar directly between
    Nizamuddin and Sewa Nagar, and the resulting sequence of verified
    coordinates traces a single consistent, non-self-intersecting loop,
    which is itself a sanity check that the order is correct.
  - 12 of 21 stations have exact real coordinates from their individual
    Wikipedia infoboxes (Hazrat Nizamuddin, Lajpat Nagar, Lodhi Colony,
    Delhi Safdarjung, Kirti Nagar, Patel Nagar, Delhi Sarai Rohilla, Sadar
    Bazar, New Delhi, Shivaji Bridge, Tilak Bridge, Pragati Maidan).
  - The other 9 are real stations in the correct real sequence, with
    coordinates LINEARLY INTERPOLATED between the nearest two verified
    anchors around the loop -- not individually surveyed or reconstructed
    from a route-polyline dataset like Mumbai's edges were.
  - This is the only one of the three real zones that is topologically a
    genuine loop (every station has exactly two neighbours, including the
    Pragati Maidan <-> Hazrat Nizamuddin closing edge) rather than a linear
    corridor like Chennai's South Line.
  - Track curve geometry is a straight 2-point line per edge --
    geometry_source="anchor_interpolated", same as Chennai, distinct from
    Mumbai's "smoothed"/"osm" tiers.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "delhi_ring.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

DELHI_STATIONS: List[Station] = [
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


def make_delhi_edges() -> List[Edge]:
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


# It's a closed ring, so proxy services just run clockwise and anti-clockwise
# from Nizamuddin, matching how the real Ring Railway actually operates.
# Waypoints expanded into the full station-by-station path via BFS, same
# approach as the Chennai zone.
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
    dict(id="DP-101", type="passenger", waypoints=["NZM","PTNR","NZM"],       speed=0.16, dep_tick=0),
    dict(id="DP-102", type="passenger", waypoints=["NZM","PGMD","NZM"],       speed=0.16, dep_tick=4),
    dict(id="DF-201", type="freight",   waypoints=["NDLS","NZM"],              speed=0.10, dep_tick=8),
    dict(id="DP-103", type="passenger", waypoints=["DSJ","NDLS"],              speed=0.16, dep_tick=12),
    dict(id="DP-104", type="passenger", waypoints=["NDLS","DSJ"],              speed=0.16, dep_tick=16),
]

DELHI_TRAIN_SEED = [
    dict(id=s["id"], type=s["type"], route=_expand_waypoints(s["waypoints"]), speed=s["speed"], dep_tick=s["dep_tick"])
    for s in _SEED_WAYPOINTS
]
