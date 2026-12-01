"""Unified all-India network, loaded from the geographic build artifact.

The artifact (data/india_full.json) is produced by tools/build_full_india.py
from the OpenStreetMap extract. This module must import cleanly even when
the artifact is missing or unreadable -- network_catalog.py imports it
unconditionally, so raising here would take down every server. Missing data
degrades to an empty network with a logged warning instead.

Seeded services are real workings between major stations, looked up by their
Indian Railways station codes and routed over the actual track graph through
the via stations each one lists, so every service has a complete, valid
station-by-station route from the first tick. North Central Railway also has
its own denser timetable (`_NCR_SERVICES`) so its zone page shows a busy,
realistic slice of the network.
"""
import gzip
import heapq
import json
import logging
from dataclasses import fields
from pathlib import Path

from .models import Station, Edge
from .region_timetables import CARGO as REGION_CARGO, TIMETABLES as REGION_TIMETABLES
from .regions import DISRUPTION_AREAS, MIN_TRACKS, assign_regions, region_summaries
from .zones import assign_zones, zone_summaries

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent / "data"
_STATION_FIELDS = {f.name for f in fields(Station)}
_EDGE_FIELDS = {f.name for f in fields(Edge)}

# Freight trains prefer the dedicated freight corridors when one runs their
# way: a corridor kilometre costs this fraction of a main-line kilometre.
FREIGHT_CORRIDOR_PREFERENCE = 0.7

# Zones that have their own detailed timetable.
TIMETABLE_ZONES = ("NCR",)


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
if INDIA_FULL_STATIONS:
    _z = assign_zones(INDIA_FULL_STATIONS, INDIA_FULL_EDGES)
    logger.info("Zones: %d stations filled from neighbours, %d corrected, folded %s, %d left without a zone.",
                _z["filled"], _z["overridden"], _z["folded_zones"] or "none", _z["unassigned"])

_by_ref = {}
for _s in INDIA_FULL_STATIONS:
    if _s.ref:
        _by_ref.setdefault(_s.ref.upper(), _s.id)
_adj = {}
for _e in INDIA_FULL_EDGES:
    _adj.setdefault(_e.from_id, []).append((_e.to_id, _e.length, _e.freight_only))
    _adj.setdefault(_e.to_id, []).append((_e.from_id, _e.length, _e.freight_only))
_edge_by_pair = {frozenset((_e.from_id, _e.to_id)): _e for _e in INDIA_FULL_EDGES}


def shortest_route(a: str, b: str, allow_freight_only: bool = False, corridor_factor: float = 1.0):
    """Station-by-station shortest route over the national graph.

    Dedicated freight corridors are used only when allow_freight_only is set;
    corridor_factor below 1 makes them cheaper than the parallel main line."""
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
            if freight_only:
                if not allow_freight_only:
                    continue
                w *= corridor_factor
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v], prev[v] = nd, u
                heapq.heappush(heap, (nd, v))
    return None


def route_via(codes, freight: bool = False):
    """Route through each listed station code in order. None if any code is
    unknown or two consecutive stops are not connected."""
    ids = [_by_ref.get(c.upper()) for c in codes]
    if len(ids) < 2 or not all(ids):
        return None
    path = [ids[0]]
    for a, b in zip(ids, ids[1:]):
        leg = shortest_route(a, b, allow_freight_only=freight,
                             corridor_factor=FREIGHT_CORRIDOR_PREFERENCE if freight else 1.0)
        if not leg:
            return None
        path += leg[1:]
    return path


# Main lines with more tracks on the ground than OpenStreetMap records on
# parts of them (many of their ways carry no `tracks` tag): (station codes,
# tracks). Every section along them gets at least that many tracks.
_MAIN_LINE_TRACKS = [
    (["NDLS", "GZB", "KRJ", "ALJN", "TDL", "ETW", "CNB", "FTP", "PRYJ", "MZP", "CAR", "DDU"], 2),  # Delhi - Howrah
    (["NDLS", "NZM", "PWL", "MTJ", "AGC", "GWL", "VGLJ", "BINA"], 2),                          # Delhi - Mumbai / Chennai
    (["VGLJ", "ORAI", "CNB"], 2),                                                             # Jhansi - Kanpur
    (["CNB", "LKO"], 2),                                                                      # Kanpur - Lucknow
] + MIN_TRACKS


def _raise_track_counts():
    upgraded = 0
    for codes, tracks in _MAIN_LINE_TRACKS:
        path = route_via(codes)
        if not path:
            logger.info("Main line %s not found on the graph; capacity left as built.", "-".join(codes))
            continue
        for a, b in zip(path, path[1:]):
            e = _edge_by_pair.get(frozenset((a, b)))
            if e and not e.freight_only and e.capacity < tracks:
                e.capacity = tracks
                upgraded += 1
    return upgraded


REGION_LINES = {}
# Disruption areas inside the regions, as station paths along their lines.
INDIA_FULL_AREAS = []
if INDIA_FULL_EDGES:
    logger.info("Main lines: %d sections given their real number of tracks.", _raise_track_counts())
    REGION_LINES = assign_regions(INDIA_FULL_STATIONS, route_via, _by_ref)
    for _region, _areas in DISRUPTION_AREAS.items():
        for _area_id, _name, _via in _areas:
            _path = route_via(_via)
            if _path and len(_path) >= 3:
                INDIA_FULL_AREAS.append({"id": _area_id, "name": _name, "region": _region, "stations": _path})
            else:
                logger.info("Disruption area %s not found on the graph.", _area_id)


# (service, type, station codes to run through, km per simulated minute, departure tick)
# Speeds are average running speeds: ~90 km/h for express passenger services,
# ~45 km/h for freight.
_SERVICES = [
    ("12951 RAJDHANI", "passenger", ["MMCT", "NDLS"], 1.5, 0),
    ("12301 RAJDHANI", "passenger", ["HWH", "NDLS"], 1.5, 2),
    ("12621 TAMIL NADU", "passenger", ["MAS", "NDLS"], 1.4, 4),
    ("12841 COROMANDEL", "passenger", ["HWH", "MAS"], 1.4, 6),
    ("12859 GITANJALI", "passenger", ["CSMT", "DR", "HWH"], 1.4, 8),
    ("12627 KARNATAKA", "passenger", ["SBC", "NDLS"], 1.3, 10),
    ("12625 KERALA", "passenger", ["TVC", "NDLS"], 1.3, 12),
    ("12423 RAJDHANI", "passenger", ["DBRG", "NDLS"], 1.3, 14),
    ("12426 JAMMU RAJDHANI", "passenger", ["JAT", "NDLS"], 1.4, 16),
    ("12007 SHATABDI", "passenger", ["MAS", "SBC"], 1.4, 18),
    ("12123 DECCAN QUEEN", "passenger", ["CSMT", "DR", "KYN", "PUNE"], 1.2, 20),
    ("12009 SHATABDI", "passenger", ["MMCT", "ADI"], 1.4, 22),
    ("12003 SHATABDI", "passenger", ["NDLS", "ALJN", "CNB", "LKO"], 1.5, 24),
    ("12723 TELANGANA", "passenger", ["SC", "NDLS"], 1.3, 26),
    ("12659 GURUDEV", "passenger", ["HWH", "CAPE"], 1.2, 28),
    ("12313 RAJDHANI", "passenger", ["SDAH", "NDLS"], 1.5, 30),
    ("FR-COAL-1", "freight", ["DHN", "NDLS"], 0.75, 34),
    ("FR-COAL-2", "freight", ["KRBA", "NGP"], 0.7, 38),
    ("FR-ORE-1", "freight", ["VSKP", "SC"], 0.7, 42),
    ("FR-CONT-1", "freight", ["PNVL", "ADI"], 0.75, 46),
    ("FR-STEEL-1", "freight", ["BSP", "HWH"], 0.7, 50),
    ("FR-GRAIN-1", "freight", ["LDH", "PUNE"], 0.7, 54),
    ("FR-CEMENT-1", "freight", ["STA", "BZA"], 0.7, 58),
]

# North Central Railway timetable: real trains on their real routes over the
# Delhi - Kanpur - Prayagraj and Delhi - Agra - Gwalior - Jhansi main lines,
# plus representative local and freight workings. Departure times are
# compressed into the first hour and a half so the zone fills up quickly.
_NCR_SERVICES = [
    # Delhi - Kanpur - Prayagraj
    ("12033 KANPUR SHATABDI", "passenger", ["CNB", "TDL", "ALJN", "NDLS"], 1.5, 2),
    ("12034 KANPUR SHATABDI", "passenger", ["NDLS", "ALJN", "TDL", "CNB"], 1.5, 4),
    ("12418 PRAYAGRAJ EXPRESS", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ"], 1.3, 12),
    ("12417 PRAYAGRAJ EXPRESS", "passenger", ["PRYJ", "CNB", "ALJN", "NDLS"], 1.3, 14),
    ("12302 HOWRAH RAJDHANI", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ", "DDU", "HWH"], 1.5, 20),
    ("12451 SHRAM SHAKTI EXPRESS", "passenger", ["CNB", "ALJN", "NDLS"], 1.3, 22),
    ("12452 SHRAM SHAKTI EXPRESS", "passenger", ["NDLS", "ALJN", "CNB"], 1.3, 24),
    ("12004 LUCKNOW SHATABDI", "passenger", ["LKO", "CNB", "ALJN", "NDLS"], 1.5, 28),
    ("12314 SEALDAH RAJDHANI", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ", "DDU", "SDAH"], 1.5, 30),
    ("12419 GOMTI EXPRESS", "passenger", ["LKO", "CNB", "ALJN", "NDLS"], 1.3, 32),
    ("12310 RAJENDRA NAGAR RAJDHANI", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ", "DDU", "RJPB"], 1.5, 36),
    ("12382 POORVA EXPRESS", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ", "DDU", "HWH"], 1.3, 40),
    ("12802 PURUSHOTTAM EXPRESS", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ", "DDU", "PURI"], 1.3, 42),
    ("12398 MAHABODHI EXPRESS", "passenger", ["NDLS", "ALJN", "CNB", "PRYJ", "DDU", "GAYA"], 1.3, 44),
    # Delhi - Agra - Gwalior - Jhansi
    ("12002 BHOPAL SHATABDI", "passenger", ["NDLS", "MTJ", "AGC", "GWL", "VGLJ", "RKMP"], 1.6, 0),
    ("12049 GATIMAAN EXPRESS", "passenger", ["NZM", "MTJ", "AGC", "GWL", "VGLJ"], 1.8, 6),
    ("12050 GATIMAAN EXPRESS", "passenger", ["VGLJ", "GWL", "AGC", "MTJ", "NZM"], 1.8, 8),
    ("12001 BHOPAL SHATABDI", "passenger", ["RKMP", "VGLJ", "GWL", "AGC", "MTJ", "NDLS"], 1.6, 10),
    ("20172 VANDE BHARAT", "passenger", ["NZM", "MTJ", "AGC", "GWL", "VGLJ", "RKMP"], 1.7, 16),
    ("20171 VANDE BHARAT", "passenger", ["RKMP", "VGLJ", "GWL", "AGC", "MTJ", "NZM"], 1.7, 18),
    ("12616 GRAND TRUNK EXPRESS", "passenger", ["NDLS", "MTJ", "AGC", "VGLJ", "BPL", "NGP", "MAS"], 1.3, 26),
    ("12434 CHENNAI RAJDHANI", "passenger", ["NZM", "MTJ", "AGC", "VGLJ", "BPL", "NGP", "MAS"], 1.5, 34),
    ("22692 BENGALURU RAJDHANI", "passenger", ["NZM", "MTJ", "AGC", "VGLJ", "BPL", "NGP", "SBC"], 1.5, 38),
    # Local workings inside the zone
    ("PRYJ-CNB MEMU", "passenger", ["PRYJ", "FTP", "CNB"], 1.0, 3),
    ("CNB-PRYJ MEMU", "passenger", ["CNB", "FTP", "PRYJ"], 1.0, 5),
    ("VGLJ-CNB PASSENGER", "passenger", ["VGLJ", "ORAI", "CNB"], 0.9, 7),
    ("CNB-VGLJ PASSENGER", "passenger", ["CNB", "ORAI", "VGLJ"], 0.9, 9),
    ("VGLJ-MKP PASSENGER", "passenger", ["VGLJ", "MBA", "BNDA", "MKP"], 0.9, 11),
    ("MKP-VGLJ PASSENGER", "passenger", ["MKP", "BNDA", "MBA", "VGLJ"], 0.9, 13),
    ("AGC-TDL MEMU", "passenger", ["AGC", "TDL"], 1.0, 15),
    ("GWL-VGLJ MEMU", "passenger", ["GWL", "VGLJ"], 1.0, 17),
    # Freight: coal from the east to the zone's power stations over the
    # freight corridor where it runs, empties back, and local traffic.
    ("FR-NCR-COAL-1", "freight", ["DDU", "DER"], 0.75, 1),
    ("FR-NCR-COAL-2", "freight", ["DDU", "PNK"], 0.7, 19),
    ("FR-NCR-EMPTY-1", "freight", ["DER", "DDU"], 0.8, 21),
    ("FR-NCR-GRAIN-1", "freight", ["BRKY", "DDU"], 0.7, 23),
    ("FR-NCR-CEMENT-1", "freight", ["STA", "MKP", "PRYJ", "CNB"], 0.7, 25),
    ("FR-NCR-POL-1", "freight", ["MTJ", "AGC", "GWL", "VGLJ"], 0.7, 27),
    ("FR-NCR-CONT-1", "freight", ["CPA", "DER"], 0.75, 29),
    ("FR-NCR-STONE-1", "freight", ["MBA", "BNDA", "MKP", "PRYJ"], 0.7, 31),
    ("FR-NCR-COAL-3", "freight", ["DDU", "PIC"], 0.7, 33),
    ("FR-NCR-EMPTY-2", "freight", ["PNK", "DDU"], 0.8, 35),
]

# What each seeded freight working carries. Tonnage is on the simulator's
# own scale (sections are rated ~210 t per track), not real rake weights.
_CARGO = {
    "FR-COAL-1": ("Coal", 170.0), "FR-COAL-2": ("Coal", 165.0), "FR-ORE-1": ("Iron ore", 160.0),
    "FR-CONT-1": ("Containers", 120.0), "FR-STEEL-1": ("Steel", 150.0), "FR-GRAIN-1": ("Grain", 140.0),
    "FR-CEMENT-1": ("Cement", 155.0),
    "FR-NCR-COAL-1": ("Coal", 170.0), "FR-NCR-COAL-2": ("Coal", 165.0), "FR-NCR-COAL-3": ("Coal", 165.0),
    "FR-NCR-EMPTY-1": ("Empty coal wagons", 40.0), "FR-NCR-EMPTY-2": ("Empty coal wagons", 40.0),
    "FR-NCR-GRAIN-1": ("Grain", 140.0), "FR-NCR-CEMENT-1": ("Cement", 155.0),
    "FR-NCR-POL-1": ("Petroleum", 130.0), "FR-NCR-CONT-1": ("Containers", 120.0),
    "FR-NCR-STONE-1": ("Stone", 160.0),
    **REGION_CARGO,
}


def _build_seed():
    seed, missing = [], []
    for prefix, services in (("IN", _SERVICES), ("NCR", _NCR_SERVICES), *REGION_TIMETABLES.items()):
        for i, (service, kind, codes, speed, dep) in enumerate(services, 1):
            route = route_via(codes, freight=(kind == "freight"))
            if not route or len(route) < 2:
                missing.append("-".join(codes))
                continue
            # The listed stations are where trains that do not stop everywhere call.
            calls = [_by_ref[c] for c in codes if c in _by_ref]
            spec = {"id": f"{prefix}-{'P' if kind == 'passenger' else 'F'}{i:02d}", "service_id": service,
                    "type": kind, "route": route, "speed": speed, "dep_tick": dep, "calls": calls}
            if service in _CARGO:
                spec["cargo"], spec["quantity"] = _CARGO[service]
            seed.append(spec)
    if missing:
        logger.info("India seed services skipped (station code not in graph or no route): %s", ", ".join(missing))
    return seed


INDIA_FULL_TRAIN_SEED = _build_seed() if INDIA_FULL_EDGES else []
INDIA_FULL_ZONES = zone_summaries(INDIA_FULL_STATIONS, INDIA_FULL_EDGES, TIMETABLE_ZONES) if INDIA_FULL_STATIONS else []
INDIA_FULL_REGIONS = region_summaries(INDIA_FULL_STATIONS, INDIA_FULL_EDGES, REGION_LINES) if INDIA_FULL_STATIONS else []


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
