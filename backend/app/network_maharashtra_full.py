"""Full Maharashtra network loaded from the geographic build artifact."""
import json
from pathlib import Path
from .models import Station, Edge

DATA = Path(__file__).resolve().parent / "data" / "maharashtra_full.json"


def _load():
    if not DATA.exists():
        raise RuntimeError("maharashtra_full.json is missing. Run tools/build_full_maharashtra.py first.")
    raw=json.load(open(DATA,encoding="utf-8"))
    stations=[Station(**s) for s in raw["stations"]]
    edges=[Edge(**e) for e in raw["edges"]]
    return stations, edges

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
