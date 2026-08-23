"""Synthetic railway network for the Rail-Twin demo.

Primary passenger corridor:
North Yard -> Central Junction -> Riverside -> Airport Terminal

BC and CH are separate physical track sections. Alternate corridors allow
the routing engine to choose a longer safe path when a section is blocked.
"""

from collections import deque
from typing import Dict, List, Optional
from .models import Station, Edge

STATIONS: List[Station] = [
    Station(id="A", name="North Yard", x=70, y=80, kind="yard", platforms=3),
    Station(id="B", name="Central Junction", x=270, y=80, kind="hub", platforms=4),
    Station(id="C", name="Riverside", x=480, y=80, kind="city", platforms=3),
    Station(id="H", name="Airport Terminal", x=700, y=80, kind="city", platforms=2),
    Station(id="D", name="Industrial Hub", x=70, y=250, kind="yard", platforms=3),
    Station(id="K", name="Mountain Depot", x=270, y=250, kind="depot", platforms=2),
    Station(id="E", name="City Center", x=480, y=250, kind="city", platforms=3),
    Station(id="I", name="Port Logistics", x=700, y=250, kind="yard", platforms=3),
    Station(id="G", name="West Yard", x=70, y=410, kind="yard", platforms=2),
    Station(id="F", name="Emergency Depot", x=270, y=410, kind="depot", platforms=2),
    Station(id="J", name="East Junction", x=480, y=410, kind="hub", platforms=3),
    Station(id="L", name="South Freight", x=700, y=410, kind="yard", platforms=3),
]

<<<<<<< HEAD
def fresh_edges() -> List[Edge]:
    return [
        # Main passenger corridor: A -> B -> C -> H
        Edge(id="AB", from_id="A", to_id="B", length=8, capacity=2),
        Edge(id="BC", from_id="B", to_id="C", length=10, capacity=2),
        Edge(id="CH", from_id="C", to_id="H", length=9, capacity=2),

        # Central bypasses
        Edge(id="BK", from_id="B", to_id="K", length=5, capacity=1),
        Edge(id="KE", from_id="K", to_id="E", length=7, capacity=2),
        Edge(id="BE", from_id="B", to_id="E", length=9, capacity=1),

        # Riverside/airport alternative
        Edge(id="CE", from_id="C", to_id="E", length=6, capacity=1),
        Edge(id="EH", from_id="E", to_id="H", length=8, capacity=1),
        Edge(id="EI", from_id="E", to_id="I", length=7, capacity=2),

        # Western bypass
        Edge(id="AD", from_id="A", to_id="D", length=7, capacity=2),
        Edge(id="DK", from_id="D", to_id="K", length=6, capacity=1),
        Edge(id="DG", from_id="D", to_id="G", length=5, capacity=1),
        Edge(id="GF", from_id="G", to_id="F", length=6, capacity=1),
        Edge(id="KF", from_id="K", to_id="F", length=5, capacity=1),

        # Eastern/freight loop
        Edge(id="FJ", from_id="F", to_id="J", length=7, capacity=1),
        Edge(id="EJ", from_id="E", to_id="J", length=6, capacity=1),
        Edge(id="JI", from_id="J", to_id="I", length=7, capacity=1),
        Edge(id="JL", from_id="J", to_id="L", length=6, capacity=2),
        Edge(id="IL", from_id="I", to_id="L", length=5, capacity=1),
        Edge(id="JH", from_id="J", to_id="H", length=10, capacity=1),
=======
CAP1_MAX_LOAD = 900    # tonnes: light single-track branch axle-load ceiling
CAP2_MAX_LOAD = 1600   # tonnes: heavier double-track ceiling

def fresh_edges() -> List[Edge]:
    return [
        # Main passenger corridor: A -> B -> C -> H
        Edge(id="AB", from_id="A", to_id="B", length=8, capacity=2, max_load=CAP2_MAX_LOAD),
        Edge(id="BC", from_id="B", to_id="C", length=10, capacity=2, max_load=CAP2_MAX_LOAD),
        Edge(id="CH", from_id="C", to_id="H", length=9, capacity=2, max_load=CAP2_MAX_LOAD),

        # Central bypasses
        Edge(id="BK", from_id="B", to_id="K", length=5, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="KE", from_id="K", to_id="E", length=7, capacity=2, max_load=CAP2_MAX_LOAD),
        Edge(id="BE", from_id="B", to_id="E", length=9, capacity=1, max_load=CAP1_MAX_LOAD),

        # Riverside/airport alternative
        Edge(id="CE", from_id="C", to_id="E", length=6, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="EH", from_id="E", to_id="H", length=8, capacity=1, max_load=CAP1_MAX_LOAD),

        # Freight-only spur into Port Logistics — no seed passenger working
        # ever needs it, so this is safe to reserve outright.
        Edge(id="EI", from_id="E", to_id="I", length=7, capacity=2, max_load=CAP2_MAX_LOAD, freight_only=True),

        # Western bypass
        Edge(id="AD", from_id="A", to_id="D", length=7, capacity=2, max_load=CAP2_MAX_LOAD),
        Edge(id="DK", from_id="D", to_id="K", length=6, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="DG", from_id="D", to_id="G", length=5, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="GF", from_id="G", to_id="F", length=6, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="KF", from_id="K", to_id="F", length=5, capacity=1, max_load=CAP1_MAX_LOAD),

        # Eastern/freight loop. JI and IL sit entirely inside the Port
        # Logistics <-> South Freight yard triangle and are reserved for
        # freight; JL stays mixed because seed passenger workings P-103/
        # P-106 route through it.
        Edge(id="FJ", from_id="F", to_id="J", length=7, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="EJ", from_id="E", to_id="J", length=6, capacity=1, max_load=CAP1_MAX_LOAD),
        Edge(id="JI", from_id="J", to_id="I", length=7, capacity=1, max_load=CAP1_MAX_LOAD, freight_only=True),
        Edge(id="JL", from_id="J", to_id="L", length=6, capacity=2, max_load=CAP2_MAX_LOAD),
        Edge(id="IL", from_id="I", to_id="L", length=5, capacity=1, max_load=CAP1_MAX_LOAD, freight_only=True),
        Edge(id="JH", from_id="J", to_id="H", length=10, capacity=1, max_load=CAP1_MAX_LOAD),
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    ]

STATION_IDS = [s.id for s in STATIONS]
DISASTER_EDGE_ID = "BC"
DISASTER_DURATION_MIN = 42
START_CLOCK_MIN = 360
EMERGENCY_DEPOT_ID = "F"

def compute_junction_ids(edges: List[Edge], min_degree: int = 3) -> set:
<<<<<<< HEAD
    degree: Dict[str, int] = {}
    for e in edges:
        degree[e.from_id] = degree.get(e.from_id, 0) + 1
        degree[e.to_id] = degree.get(e.to_id, 0) + 1
=======
    degree = {s.id: 0 for s in STATIONS}
    for e in edges:
        degree[e.from_id] += 1
        degree[e.to_id] += 1
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    return {sid for sid, d in degree.items() if d >= min_degree}

JUNCTION_STATION_IDS = compute_junction_ids(fresh_edges())

def find_edge(edges: List[Edge], s1: str, s2: str) -> Optional[Edge]:
    for e in edges:
        if e.connects(s1, s2):
            return e
    return None

def build_adjacency(
    edges: List[Edge],
    avoid_edge_ids: Optional[set] = None,
    avoid_blocked: bool = False,
<<<<<<< HEAD
    avoid_freight_only: bool = False,
) -> Dict[str, List[str]]:
    avoid_edge_ids = avoid_edge_ids or set()
    adj: Dict[str, List[str]] = {}
    for e in edges:
        if e.from_id not in adj:
            adj[e.from_id] = []
        if e.to_id not in adj:
            adj[e.to_id] = []
        if e.id in avoid_edge_ids or (avoid_blocked and e.blocked):
            continue
        if avoid_freight_only and getattr(e, "freight_only", False):
            continue
=======
    exclude_freight_only: bool = False,
    min_load_capacity: Optional[float] = None,
    live_load: Optional[Dict[str, float]] = None,
) -> Dict[str, List[str]]:
    avoid_edge_ids = avoid_edge_ids or set()
    adj: Dict[str, List[str]] = {s.id: [] for s in STATIONS}
    for e in edges:
        if e.id in avoid_edge_ids or (avoid_blocked and e.blocked):
            continue
        if exclude_freight_only and e.freight_only:
            continue
        if min_load_capacity is not None and e.max_load > 0:
            # A track's tonnage ceiling (max_load) is a hard structural limit --
            # a shipment too heavy for the empty track is never usable on it.
            # On top of that, subtract whatever tonnage is already committed to
            # this track right now (live_load) so a track that's currently
            # carrying other freight is excluded once there genuinely isn't
            # enough *spare* capacity left for this shipment, not just when the
            # track could never carry it at all.
            already_committed = (live_load or {}).get(e.id, 0.0)
            available = e.max_load - already_committed
            if available < min_load_capacity:
                continue
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
        adj[e.from_id].append(e.to_id)
        adj[e.to_id].append(e.from_id)
    return adj

def find_alt_path(
    edges: List[Edge],
    start: str,
    end: str,
    avoid_edge_id: str,
    avoid_blocked: bool = False,
    avoid_node_ids: Optional[set] = None,
<<<<<<< HEAD
    avoid_freight_only: bool = False,
=======
    exclude_freight_only: bool = False,
    min_load_capacity: Optional[float] = None,
    live_load: Optional[Dict[str, float]] = None,
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
) -> Optional[List[str]]:
    """Shortest safe path from start to end.

    avoid_node_ids: stations to steer away from when possible (e.g. ground
    a train has already covered). These nodes are treated as unusable during
    the search; if that makes the destination unreachable, the caller should
    retry without avoid_node_ids rather than leave a train stranded -- this
    function itself does not fall back automatically.

<<<<<<< HEAD
    avoid_freight_only: when True, dedicated freight-only corridor tracks are
    excluded from the search -- used so passenger services never get
    auto-routed onto freight-only infrastructure (freight and emergency
    trains pass False and may use them).
    """
    adj = build_adjacency(edges, avoid_edge_ids={avoid_edge_id}, avoid_blocked=avoid_blocked,
                           avoid_freight_only=avoid_freight_only)
=======
    exclude_freight_only: when True, dedicated freight-only corridors are
    treated as unusable -- pass this for passenger/emergency trains outside
    an active infrastructure emergency; freight trains never need it.

    min_load_capacity: when set, any track without enough *spare* tonnage
    capacity for a shipment of this size is excluded from the search
    entirely, so the returned path (if any) is guaranteed able to carry it
    on every segment -- see live_load.

    live_load: {edge_id: tonnes already committed to that edge right now}.
    Combined with min_load_capacity, a track is excluded once
    (max_load - live_load) falls below the shipment size -- i.e. routing
    reacts to how full a track already is, not just its empty-track ceiling.
    Omit (or pass {}) to check only the structural ceiling.
    """
    adj = build_adjacency(edges, avoid_edge_ids={avoid_edge_id}, avoid_blocked=avoid_blocked,
                          exclude_freight_only=exclude_freight_only, min_load_capacity=min_load_capacity,
                          live_load=live_load)
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    if start == end:
        return [start]
    avoid_node_ids = (avoid_node_ids or set()) - {start, end}
    visited = {start}
    queue = deque([[start]])
    while queue:
        path = queue.popleft()
        for nxt in adj.get(path[-1], []):
            if nxt in visited or nxt in avoid_node_ids:
                continue
            new_path = path + [nxt]
            if nxt == end:
                return new_path
            visited.add(nxt)
            queue.append(new_path)
    return None

<<<<<<< HEAD
def find_path_avoiding_edges(
    edges: List[Edge],
    start: str,
    end: str,
    avoid_edge_ids: set,
    avoid_blocked: bool = True,
    avoid_freight_only: bool = False,
) -> Optional[List[str]]:
    """Shortest safe path from start to end that avoids an entire SET of
    edges (not just one) -- used to find a genuinely distinct physical
    route, e.g. when a large freight order is split across multiple
    workings and later chunks should use a different corridor than earlier
    ones rather than just queuing behind them on the same track.
    """
    adj = build_adjacency(edges, avoid_edge_ids=avoid_edge_ids, avoid_blocked=avoid_blocked,
                           avoid_freight_only=avoid_freight_only)
    if start == end:
        return [start]
    visited = {start}
    queue = deque([[start]])
    while queue:
        path = queue.popleft()
        for nxt in adj.get(path[-1], []):
            if nxt in visited:
                continue
            new_path = path + [nxt]
            if nxt == end:
                return new_path
            visited.add(nxt)
            queue.append(new_path)
    return None
=======
def path_bottleneck_load(edges: List[Edge], path: List[str],
                         live_load: Optional[Dict[str, float]] = None) -> float:
    """Heaviest single-train tonnage the tightest track along this path can
    carry right now. With live_load supplied, this is the track's *spare*
    capacity (max_load minus what's already committed to it), not just its
    empty-track ceiling. Returns 0 if the path has no tonnage-limited tracks
    at all (unrestricted)."""
    limits = []
    for a, b in zip(path, path[1:]):
        edge = find_edge(edges, a, b)
        if edge and edge.max_load > 0:
            already_committed = (live_load or {}).get(edge.id, 0.0)
            limits.append(max(0.0, edge.max_load - already_committed))
    return min(limits) if limits else 0


>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16

def fmt_clock(minutes: float) -> str:
    m = int(minutes)
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"
