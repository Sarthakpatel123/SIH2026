"""Unified Maharashtra state rail network built from the project's verified real corridors.

This is an integration layer, not fabricated track data. It merges the existing
Mumbai suburban, Mumbai-Pune-Solapur, Konkan Maharashtra and Maharashtra segment
of the Delhi-Mumbai trunk datasets. Shared station IDs are deduplicated so the
branches physically meet in the graph at Kalyan, Mumbai CST and Panvel.
"""
import json
import os
from typing import List

from .models import Station, Edge
from .network_mumbai import MUMBAI_STATIONS, make_mumbai_edges
from .network_mumbai_pune_solapur import MUMBAI_PUNE_SOLAPUR_STATIONS, make_mumbai_pune_solapur_edges
from .network_konkan_maharashtra import KONKAN_MAHARASHTRA_STATIONS, make_konkan_maharashtra_edges
from .network_delhi_mumbai import DELHI_MUMBAI_STATIONS, make_delhi_mumbai_edges


def _clone_station(s: Station) -> Station:
    return Station(id=s.id, name=s.name, x=s.x, y=s.y, lat=s.lat, lng=s.lng,
                   kind=s.kind, platforms=s.platforms)


# The Delhi-Mumbai trunk is much larger than Maharashtra. Only its stations
# from Bhusaval eastward through Mumbai are included here.
_DMI_MH_IDS = {"BSL", "MMR", "NK", "IGP", "KYN", "CSTM"}

_sources = [
    MUMBAI_STATIONS,
    MUMBAI_PUNE_SOLAPUR_STATIONS,
    KONKAN_MAHARASHTRA_STATIONS,
    [s for s in DELHI_MUMBAI_STATIONS if s.id in _DMI_MH_IDS],
]

_seen = set()
MAHARASHTRA_MASTER_STATIONS: List[Station] = []
for group in _sources:
    for s in group:
        if s.id not in _seen:
            _seen.add(s.id)
            MAHARASHTRA_MASTER_STATIONS.append(_clone_station(s))


def _edge_copy(e: Edge, prefix: str) -> Edge:
    return Edge(
        id=f"{prefix}-{e.id}", from_id=e.from_id, to_id=e.to_id,
        length=e.length, capacity=e.capacity, geometry=e.geometry,
        geometry_source=e.geometry_source, max_load=e.max_load,
        freight_only=e.freight_only,
    )


def make_maharashtra_master_edges() -> List[Edge]:
    edges: List[Edge] = []
    edges.extend(_edge_copy(e, "MS") for e in make_mumbai_edges())
    edges.extend(_edge_copy(e, "MP") for e in make_mumbai_pune_solapur_edges())
    edges.extend(_edge_copy(e, "KR") for e in make_konkan_maharashtra_edges())
    for e in make_delhi_mumbai_edges():
        if e.from_id in _DMI_MH_IDS and e.to_id in _DMI_MH_IDS:
            edges.append(_edge_copy(e, "DM"))
    return edges


# Seed services are deliberately modest for the first state-wide integration.
# The simulation can scale these later after real-machine CPU profiling.
MAHARASHTRA_MASTER_TRAIN_SEED = [
    {"id": "MH-MUM-01", "type": "passenger", "route": ["CSTM", "KYN"], "speed": 0.20, "dep_tick": 0},
    {"id": "MH-MUM-02", "type": "passenger", "route": ["KYN", "CSTM"], "speed": 0.20, "dep_tick": 3},
    {"id": "MH-MPS-01", "type": "passenger", "route": ["CSTM", "KYN", "KJT", "LNL", "PUNE"], "speed": 0.19, "dep_tick": 6},
    {"id": "MH-MPS-02", "type": "passenger", "route": ["PUNE", "LNL", "KJT", "KYN", "CSTM"], "speed": 0.19, "dep_tick": 9},
    {"id": "MH-KR-01", "type": "passenger", "route": ["PNVL", "ROHA", "MNGN", "KHED", "CHI", "RN", "SWV"], "speed": 0.18, "dep_tick": 12},
    {"id": "MH-KR-02", "type": "passenger", "route": ["SWV", "RN", "CHI", "KHED", "MNGN", "ROHA", "PNVL"], "speed": 0.18, "dep_tick": 15},
    {"id": "MH-DM-01", "type": "passenger", "route": ["BSL", "MMR", "NK", "IGP", "KYN", "CSTM"], "speed": 0.17, "dep_tick": 18},
    {"id": "MH-DM-02", "type": "freight", "route": ["BSL", "MMR", "NK", "IGP", "KYN"], "speed": 0.11, "dep_tick": 21},
]
