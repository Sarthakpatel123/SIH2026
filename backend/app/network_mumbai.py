"""
Real Mumbai Suburban Railway network for Rail-Twin.

Data provenance (see rail-twin project notes for full pipeline):
  - Station positions: real lat/lng, filtered from the DataMeet
    `railways` open dataset (github.com/datameet/railways) to the
    Mumbai metro bounding box. 68 real stations.
  - Topology (which stations connect to which): reconstructed from
    real long-distance train route polylines in the same dataset --
    not hand-drawn. 96 real adjacent-pair connections.
  - Track curve geometry: each edge's `geometry` is a 3-point gentle
    bow through the two REAL station endpoints (tag: "smoothed").
    The dataset's route waypoints are national-scale and too coarse
    to give literal sub-km track alignment between adjacent suburban
    stations, so this is an honest visual smoothing, not exact OSM
    curvature. Any edge can be upgraded later to `geometry_source =
    "osm"` with a real polyline without touching anything else in
    this file or the simulation engine.

Usage: this module exposes MUMBAI_STATIONS and make_mumbai_edges(),
in the same shape network_catalog.ServerSpec expects for `stations`
and `edges_factory`.
"""
import json
import os
from typing import List

from .models import Station, Edge

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "mumbai_network.json")


def _load() -> dict:
    with open(_DATA_PATH, "r") as f:
        return json.load(f)


_RAW = _load()

MUMBAI_STATIONS: List[Station] = [
    Station(
        id=s["id"],
        name=s["name"],
        x=0.0, y=0.0,             # unused for real-geometry servers -- lat/lng drive rendering
        lat=s["lat"], lng=s["lng"],
        kind=s["kind"],
        platforms=s["platforms"],
    )
    for s in _RAW["stations"]
]


def make_mumbai_edges() -> List[Edge]:
    """Fresh Edge list each call (matches the edges_factory contract --
    the sim mutates edges in place, so every fork/reset needs new objects)."""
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


# ---------------------------------------------------------------------------
# Proxy train seed (per the plan: real geometry now, trains stay simulated).
# A handful of services strung along real station IDs so the network doesn't
# look empty. Extend/replace freely -- these are illustrative, not timetabled.
# ---------------------------------------------------------------------------
def _station_ids_by_degree(edges: List[dict], min_hits: int = 1) -> List[str]:
    seen = []
    for e in edges:
        for sid in (e["from_id"], e["to_id"]):
            if sid not in seen:
                seen.append(sid)
    return seen


_ALL_IDS = _station_ids_by_degree(_RAW["edges"])

MUMBAI_TRAIN_SEED = [
    dict(id="MP-101", type="passenger", route=["CSTM", "MSD", "SNRD", "BY", "CHG"], speed=0.16, dep_tick=0),
    dict(id="MP-102", type="passenger", route=["CHG", "BY", "SNRD", "MSD", "CSTM"], speed=0.16, dep_tick=3),
    dict(id="MF-201", type="freight", route=["CLA", "LTT", "VVH", "GC", "VK"], speed=0.10, dep_tick=6),
    dict(id="MP-103", type="passenger", route=["DR", "MRU", "SIN", "CLA"], speed=0.16, dep_tick=9),
    dict(id="MP-104", type="passenger", route=["GC", "VVH", "LTT", "CLA", "SIN"], speed=0.16, dep_tick=12),
    dict(id="MF-202", type="freight", route=["GC", "VK", "KJMG"], speed=0.10, dep_tick=15),
]
# NOTE: verify every station id above still exists in MUMBAI_STATIONS after
# any re-run of the extraction pipeline (real-data reruns can change which
# codes made the bounding box). A quick assert at import time is cheap
# insurance against a route referencing a station that silently vanished:
_valid_ids = {s.id for s in MUMBAI_STATIONS}
for _spec in MUMBAI_TRAIN_SEED:
    assert all(sid in _valid_ids for sid in _spec["route"]), (
        f"MUMBAI_TRAIN_SEED route for {_spec['id']} references an unknown station id"
    )
