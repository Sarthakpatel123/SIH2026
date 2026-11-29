"""Full India network loaded from the geographic build artifact.

This module must import cleanly even when the build artifact hasn't been
generated yet -- network_catalog.py imports it unconditionally alongside
every other zone, so raising here would take down the entire backend
(every server, not just this one) whenever india_full.json is absent.
Missing data degrades to an empty zone instead of a crash; run
tools/build_full_india.py to populate it.
"""
import json
import logging
from pathlib import Path
from .models import Station, Edge

logger = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent / "data" / "india_full.json"


def _load():
    if not DATA.exists():
        logger.warning(
            "india_full.json is missing -- the india_full server will start "
            "with zero stations/edges. Run tools/build_full_india.py to "
            "generate it, then restart the backend."
        )
        return [], []
    try:
        raw = json.load(open(DATA, encoding="utf-8"))
        stations = [Station(**s) for s in raw["stations"]]
        edges = [Edge(**e) for e in raw["edges"]]
        return stations, edges
    except Exception:
        logger.exception(
            "Failed to load/parse india_full.json -- the india_full server "
            "will start with zero stations/edges. Re-run "
            "tools/build_full_india.py to regenerate it."
        )
        return [], []


INDIA_FULL_STATIONS, INDIA_FULL_EDGES = _load()

# National OSM-derived data can legitimately contain disconnected systems.
# For the live demo, seed trains only inside the largest connected component
# so every seeded service has a valid path and the simulator never starts with
# impossible cross-island movements. The complete graph remains available to
# the routing engine and map.
_adj = {s.id: set() for s in INDIA_FULL_STATIONS}
for _e in INDIA_FULL_EDGES:
    if _e.from_id in _adj and _e.to_id in _adj and _e.from_id != _e.to_id:
        _adj[_e.from_id].add(_e.to_id); _adj[_e.to_id].add(_e.from_id)
_seen=set(); _components=[]
for _sid in _adj:
    if _sid in _seen: continue
    _stack=[_sid]; _seen.add(_sid); _comp=set()
    while _stack:
        _u=_stack.pop(); _comp.add(_u)
        for _v in _adj[_u]:
            if _v not in _seen: _seen.add(_v); _stack.append(_v)
    _components.append(_comp)
_LARGEST_COMPONENT = max(_components, key=len) if _components else set()

# Lightweight recurring services generated from the real graph -- seeds only;
# the routing engine handles actual pathfinding on the reconstructed graph.
# Capped harder than Maharashtra's (national hub/city count is much larger).
_hubs = [s.id for s in INDIA_FULL_STATIONS if s.kind == "hub" and s.id in _LARGEST_COMPONENT]
_cities = [s.id for s in INDIA_FULL_STATIONS if s.kind == "city" and s.id in _LARGEST_COMPONENT]
_terminals = []
for s in INDIA_FULL_STATIONS:
    n = s.name.lower()
    if s.id in _LARGEST_COMPONENT and any(k in n for k in ("terminal", "terminus", "cst", "csmt")):
        _terminals.append(s.id)

_seed_nodes = list(dict.fromkeys(_terminals + _hubs + _cities))[:40]
INDIA_FULL_TRAIN_SEED = []
for i in range(0, max(0, len(_seed_nodes) - 1), 2):
    if i + 1 >= len(_seed_nodes):
        break
    a, b = _seed_nodes[i], _seed_nodes[i + 1]
    INDIA_FULL_TRAIN_SEED.append({"id": f"IN-F-{i // 2 + 1:02d}", "type": "passenger", "route": [a, b], "speed": 0.18, "dep_tick": i * 2})
for i in range(0, max(0, len(_hubs) - 1), 2):
    if i + 1 >= len(_hubs):
        break
    INDIA_FULL_TRAIN_SEED.append({"id": f"IN-C-{i // 2 + 1:02d}", "type": "freight", "route": [_hubs[i], _hubs[i + 1]], "speed": 0.10, "dep_tick": 40 + i * 2})
