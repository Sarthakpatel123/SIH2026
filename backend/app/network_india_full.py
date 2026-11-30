"""Unified all-India network, loaded from the geographic build artifact.

The artifact (data/india_full.json) is produced by tools/build_full_india.py
from the OpenStreetMap extract. This module must import cleanly even when
the artifact is missing or unreadable -- network_catalog.py imports it
unconditionally, so raising here would take down every server. Missing data
degrades to an empty network with a logged warning instead.

Seeded services are real long-distance workings between major stations,
looked up by their Indian Railways station codes and routed over the actual
track graph (shortest distance), so every service has a complete, valid
station-by-station route from the first tick.
"""
import gzip
import heapq
import json
import logging
from dataclasses import fields
from pathlib import Path

from .models import Station, Edge

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent / "data"
_STATION_FIELDS = {f.name for f in fields(Station)}
_EDGE_FIELDS = {f.name for f in fields(Edge)}


def _read_artifact():
    for path in (DATA_DIR / "india_full.json", DATA_DIR / "india_full.json.gz"):
        if path.exists():
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rt", encoding="utf-8") as fh:
                return json.load(fh)
    return None


def _load():
    try:
        raw = _read_artifact()
    except Exception:
        logger.exception("Failed to read india_full.json -- the India network will start empty. "
                         "Re-run tools/build_full_india.py to regenerate it.")
        return [], []
    if raw is None:
        logger.warning("india_full.json is missing -- the India network will start empty. "
                       "Run tools/build_full_india.py to generate it, then restart the backend.")
        return [], []
    # Ignore unknown keys so newer artifacts never break older code.
    stations = [Station(**{k: v for k, v in s.items() if k in _STATION_FIELDS}) for s in raw.get("stations", [])]
    edges = [Edge(**{k: v for k, v in e.items() if k in _EDGE_FIELDS}) for e in raw.get("edges", [])]
    return stations, edges


INDIA_FULL_STATIONS, INDIA_FULL_EDGES = _load()

_by_ref = {}
for _s in INDIA_FULL_STATIONS:
    if _s.ref:
        _by_ref.setdefault(_s.ref.upper(), _s.id)
_adj = {}
for _e in INDIA_FULL_EDGES:
    _adj.setdefault(_e.from_id, []).append((_e.to_id, _e.length, _e.freight_only))
    _adj.setdefault(_e.to_id, []).append((_e.from_id, _e.length, _e.freight_only))


def shortest_route(a: str, b: str, allow_freight_only: bool = False):
    """Station-by-station shortest-distance route over the national graph.
    Dedicated freight corridors are used only when allow_freight_only is set."""
    if a not in _adj or b not in _adj:
        return None
    dist, prev, heap = {a: 0.0}, {}, [(0.0, a)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == b:
            path = [b]
            while path[-1] != a:
                path.append(prev[path[-1]])
            return path[::-1]
        if d > dist[u]:
            continue
        for v, w, freight_only in _adj[u]:
            if freight_only and not allow_freight_only:
                continue
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v], prev[v] = nd, u
                heapq.heappush(heap, (nd, v))
    return None


# (service, type, from code, to code, km per simulated minute, departure tick)
# Speeds are average running speeds: ~90 km/h for express passenger services,
# ~45 km/h for freight.
_SERVICES = [
    ("12951 RAJDHANI", "passenger", "MMCT", "NDLS", 1.5, 0),
    ("12301 RAJDHANI", "passenger", "HWH", "NDLS", 1.5, 2),
    ("12621 TAMIL NADU", "passenger", "MAS", "NDLS", 1.4, 4),
    ("12841 COROMANDEL", "passenger", "HWH", "MAS", 1.4, 6),
    ("12859 GITANJALI", "passenger", "CSMT", "HWH", 1.4, 8),
    ("12627 KARNATAKA", "passenger", "SBC", "NDLS", 1.3, 10),
    ("12625 KERALA", "passenger", "TVC", "NDLS", 1.3, 12),
    ("12423 RAJDHANI", "passenger", "DBRG", "NDLS", 1.3, 14),
    ("12425 RAJDHANI", "passenger", "JAT", "NDLS", 1.4, 16),
    ("12007 SHATABDI", "passenger", "MAS", "SBC", 1.4, 18),
    ("12123 DECCAN QUEEN", "passenger", "CSMT", "PUNE", 1.2, 20),
    ("12009 SHATABDI", "passenger", "MMCT", "ADI", 1.4, 22),
    ("12003 SHATABDI", "passenger", "NDLS", "LKO", 1.5, 24),
    ("12723 TELANGANA", "passenger", "SC", "NDLS", 1.3, 26),
    ("12659 GURUDEV", "passenger", "HWH", "CAPE", 1.2, 28),
    ("12313 RAJDHANI", "passenger", "SDAH", "NDLS", 1.5, 30),
    ("FR-COAL-1", "freight", "DHN", "NDLS", 0.75, 34),
    ("FR-COAL-2", "freight", "KRBA", "NGP", 0.7, 38),
    ("FR-ORE-1", "freight", "VSKP", "SC", 0.7, 42),
    ("FR-CONT-1", "freight", "PNVL", "ADI", 0.75, 46),
    ("FR-STEEL-1", "freight", "BSP", "HWH", 0.7, 50),
    ("FR-GRAIN-1", "freight", "LDH", "PUNE", 0.7, 54),
    ("FR-CEMENT-1", "freight", "SNA", "BZA", 0.7, 58),
]

# What each seeded freight working carries. Tonnage is on the simulator's
# own scale (sections are rated ~210 t per track), not real rake weights.
_CARGO = {
    "FR-COAL-1": ("Coal", 170.0), "FR-COAL-2": ("Coal", 165.0), "FR-ORE-1": ("Iron ore", 160.0),
    "FR-CONT-1": ("Containers", 120.0), "FR-STEEL-1": ("Steel", 150.0), "FR-GRAIN-1": ("Grain", 140.0),
    "FR-CEMENT-1": ("Cement", 155.0),
}


def _build_seed():
    seed, missing = [], []
    for i, (service, kind, a, b, speed, dep) in enumerate(_SERVICES, 1):
        sa, sb = _by_ref.get(a), _by_ref.get(b)
        route = shortest_route(sa, sb, allow_freight_only=(kind == "freight")) if sa and sb else None
        if not route or len(route) < 2:
            missing.append(f"{a}-{b}")
            continue
        prefix = "IN-P" if kind == "passenger" else "IN-F"
        spec = {"id": f"{prefix}{i:02d}", "service_id": service, "type": kind, "route": route,
                "speed": speed, "dep_tick": dep}
        if service in _CARGO:
            spec["cargo"], spec["quantity"] = _CARGO[service]
        seed.append(spec)
    if missing:
        logger.info("India seed services skipped (station code not in graph or no route): %s", ", ".join(missing))
    return seed


INDIA_FULL_TRAIN_SEED = _build_seed() if INDIA_FULL_EDGES else []


def _pick(codes, fallback):
    for c in codes:
        if c in _by_ref:
            return _by_ref[c]
    return fallback


# Relief depot near the geographic centre of the network; default incident on
# the Mumbai - Delhi trunk (a section the seeded Rajdhani runs over).
INDIA_FULL_DEPOT = _pick(["NGP", "ET", "BPL"], INDIA_FULL_STATIONS[0].id if INDIA_FULL_STATIONS else "")
INDIA_FULL_DEFAULT_DISASTER_EDGE = INDIA_FULL_EDGES[0].id if INDIA_FULL_EDGES else ""
if INDIA_FULL_TRAIN_SEED:
    _r = INDIA_FULL_TRAIN_SEED[0]["route"]
    _mid = len(_r) // 2
    _pair = {_r[_mid], _r[_mid + 1]}
    for _e in INDIA_FULL_EDGES:
        if {_e.from_id, _e.to_id} == _pair:
            INDIA_FULL_DEFAULT_DISASTER_EDGE = _e.id
            break
