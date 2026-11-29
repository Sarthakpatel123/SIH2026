"""Full Maharashtra network loaded from the geographic build artifact.

Must import cleanly even without the build artifact present -- see the
matching note in network_india_full.py. A missing/broken JSON degrades to
an empty zone instead of crashing every other zone in the backend.
"""
import json
import logging
from pathlib import Path
from .models import Station, Edge

logger = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent / "data" / "maharashtra_full.json"


def _load():
    if not DATA.exists():
        logger.warning(
            "maharashtra_full.json is missing -- the maharashtra_full server "
            "will start with zero stations/edges. Run "
            "tools/build_full_maharashtra.py to generate it, then restart "
            "the backend."
        )
        return [], []
    try:
        raw=json.load(open(DATA,encoding="utf-8"))
        stations=[Station(**s) for s in raw["stations"]]
        edges=[Edge(**e) for e in raw["edges"]]
        return stations, edges
    except Exception:
        logger.exception(
            "Failed to load/parse maharashtra_full.json -- the "
            "maharashtra_full server will start with zero stations/edges. "
            "Re-run tools/build_full_maharashtra.py to regenerate it."
        )
        return [], []

MAHARASHTRA_FULL_STATIONS, MAHARASHTRA_FULL_EDGES = _load()

# Lightweight recurring services generated from the real graph. They are only
# seeds; the routing engine handles actual pathfinding on the reconstructed graph.
_hubs=[s.id for s in MAHARASHTRA_FULL_STATIONS if s.kind=="hub"]
_cities=[s.id for s in MAHARASHTRA_FULL_STATIONS if s.kind=="city"]
_terminals=[]
for s in MAHARASHTRA_FULL_STATIONS:
    n=s.name.lower()
    if any(k in n for k in ("terminal","terminus","cst","csmt")):
        _terminals.append(s.id)

_seed_nodes=list(dict.fromkeys(_terminals+_hubs+_cities))[:24]
MAHARASHTRA_FULL_TRAIN_SEED=[]
for i in range(0,max(0,len(_seed_nodes)-1),2):
    if i+1 >= len(_seed_nodes): break
    a,b=_seed_nodes[i],_seed_nodes[i+1]
    MAHARASHTRA_FULL_TRAIN_SEED.append({"id":f"MH-F-{i//2+1:02d}","type":"passenger","route":[a,b],"speed":0.18,"dep_tick":i*2})
for i in range(0,max(0,len(_hubs)-1),2):
    if i+1 >= len(_hubs): break
    MAHARASHTRA_FULL_TRAIN_SEED.append({"id":f"MH-C-{i//2+1:02d}","type":"freight","route":[_hubs[i],_hubs[i+1]],"speed":0.10,"dep_tick":40+i*2})
