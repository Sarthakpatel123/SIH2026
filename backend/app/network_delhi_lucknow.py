"""
Delhi-Lucknow Trunk for Rail-Twin: the real Delhi Jn -> Ghaziabad ->
Hapur -> Moradabad -> Bareilly -> Shahjahanpur -> Hardoi -> Lucknow
Charbagh route -- the historic Delhi-Moradabad line joined to the
Lucknow-Moradabad line, Northern Railway's second major trunk after
the Delhi-Amritsar corridor, and the one that finally reaches into
NR's Lucknow division and NER territory.

Data provenance -- the highest fidelity tier of the four real Northern
Railway corridors built so far (Delhi Ring / Chennai South / Northern
Trunk / this one):

  - 18 stations in real order, 16 of 18 (89%) at exact real coordinates
    individually sourced from each station's own Wikipedia infobox (or
    Wikidata where the infobox omitted coordinates): Delhi Jn, Sahibabad
    Jn, Ghaziabad Jn, Hapur Jn, Gajraula Jn, Amroha, Moradabad Jn,
    Rampur Jn, Bareilly Jn, Pitambarpur, Bilpur, Tilhar, Shahjahanpur
    Jn, Hardoi, Alamnagar, Lucknow Charbagh.
  - The other 2 (Roza Jn, Sandila) are real stations confirmed to sit
    on this line/division (Roza Jn in Shahjahanpur district, Sandila
    in Hardoi district, both per Northern Railway's Moradabad-division
    station list) but without an individually sourced coordinate, so
    their position is LINEARLY INTERPOLATED between the nearest two
    verified anchors -- same honest approach as the interpolated
    stations on the Northern Trunk (Delhi-Amritsar) corridor.
  - This is a single linear corridor (like Northern Trunk and Chennai),
    not a loop (like Delhi Ring). Track curve geometry is a straight
    2-point line per edge -- geometry_source is "wikipedia_verified"
    for edges between two verified anchors, "anchor_interpolated" for
    any edge touching Roza Jn or Sandila.
  - Real total route length reconstructs to ~531 km, in the right
    range for the real Delhi-Lucknow-via-Moradabad distance
    (commonly quoted around 555 km depending on exact routing).

This is a second slice of Northern Railway, not the whole zone -- it
runs alongside the existing Northern Trunk (Delhi-Amritsar) corridor
as its own independent server rather than merging into it, since the
two only share Delhi Jn as a real-world point and are otherwise
disjoint tracks.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "delhi_lucknow_trunk.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

DELHI_LUCKNOW_STATIONS: List[Station] = [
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


def make_delhi_lucknow_edges() -> List[Edge]:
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
# Northern Trunk / Chennai: seed trains as a handful of end-to-end and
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
    dict(id="DP-101", type="passenger", waypoints=["DLI", "LKO"],  speed=0.20, dep_tick=0),
    dict(id="DP-102", type="passenger", waypoints=["LKO", "DLI"],  speed=0.20, dep_tick=3),
    dict(id="DF-201", type="freight",   waypoints=["GZB", "MB"],   speed=0.12, dep_tick=6),
    dict(id="DP-103", type="passenger", waypoints=["DLI", "MB"],   speed=0.18, dep_tick=9),
    dict(id="DP-104", type="passenger", waypoints=["MB", "LKO"],   speed=0.18, dep_tick=12),
    dict(id="DF-202", type="freight",   waypoints=["MB", "LKO"],   speed=0.12, dep_tick=15),
    dict(id="DP-105", type="passenger", waypoints=["LKO", "SPN"],  speed=0.18, dep_tick=18),
    dict(id="DP-106", type="passenger", waypoints=["DLI", "BE"],   speed=0.18, dep_tick=21),
]

DELHI_LUCKNOW_TRAIN_SEED = [
    dict(id=s["id"], type=s["type"], route=_expand_waypoints(s["waypoints"]), speed=s["speed"], dep_tick=s["dep_tick"])
    for s in _SEED_WAYPOINTS
]
