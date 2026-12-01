"""
SimulationEngine owns all mutable state and advances it one tick at a time.

Design goal: the same step() logic must be usable both by the live
WebSocket-driven engine and by disposable forks used for what-if comparison
(optimizer.what_if_compare). That's why fork() deep-copies everything and
why step() never touches anything outside self.
"""
import copy
import heapq
import math
import random
import re
import time
from typing import List, Dict, Optional, Set, Tuple

from .models import Station, Edge, Train
from .network import (
    STATIONS, fresh_edges, find_edge, find_alt_path,
    DISASTER_EDGE_ID, DISASTER_DURATION_MIN, START_CLOCK_MIN, fmt_clock, EMERGENCY_DEPOT_ID,
    JUNCTION_STATION_IDS, compute_junction_ids,
)
from .optimizer import resolve_network_tick
from .regions import SPEED_SECTIONS
from .demos import DEMOS


def _km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(a)))


# Minimum scheduled halt at an intermediate station before a train may depart
# again -- boarding/alighting for passenger services, longer for freight
# (shunting, load checks), effectively none for emergency traffic which gets
# waved through. This is physically enforced in step(), not just a solver hint.
MIN_DWELL = {"passenger": 1.0, "freight": 2.0, "emergency": 0.0}  # minutes, demo networks
ON_TIME_TOLERANCE_MIN = 15.0
DEFAULT_DWELL = 1.0
TURNAROUND_MIN = 6.0

# Kinds of train on the national network, picked by a word in the service
# name: (word, label, top speed km/h, minutes at each stop, minutes lost
# braking for a stop and accelerating away, turnaround minutes, where it
# stops). "calls" = the stations its timetable lists; "all" = every
# station; "major" = those plus the network's major stations on its way.
TRAIN_CLASSES = [
    ("GATIMAAN", "Gatimaan Express", 160, 2.0, 1.5, 20.0, "calls"),
    ("VANDE BHARAT", "Vande Bharat", 160, 2.0, 1.0, 20.0, "calls"),
    ("RAJDHANI", "Rajdhani", 130, 5.0, 1.5, 20.0, "calls"),
    ("SHATABDI", "Shatabdi", 130, 2.0, 1.5, 20.0, "calls"),
    ("DURONTO", "Duronto", 130, 5.0, 1.5, 20.0, "calls"),
    ("TEJAS", "Tejas Express", 130, 2.0, 1.5, 20.0, "calls"),
    ("FAST LOCAL", "Fast local", 100, 0.5, 0.6, 6.0, "calls"),
    ("LOCAL", "Suburban local", 100, 0.5, 0.6, 6.0, "all"),
    ("MEMU", "MEMU", 100, 1.0, 0.8, 10.0, "all"),
    ("DEMU", "DEMU", 100, 1.0, 0.8, 10.0, "all"),
    ("PASSENGER", "Passenger", 100, 1.0, 0.8, 10.0, "all"),
]
MAIL_EXPRESS_CLASS = ("Mail/Express", 110, 2.0, 1.5, 20.0, "major")
FREIGHT_CLASS = ("Freight", 100, 0.0, 3.0, 20.0, "none")  # 75 km/h off the freight corridors
RELIEF_CLASS = ("Relief train", 100, 0.0, 1.0, 5.0, "none")
# Precedence, as section controllers give it: relief trains, then premium
# trains, mail and express, fast locals, other locals and passenger trains,
# then freight. When trains compete for a track the higher one goes first,
# and a lower one ready to leave a station waits there for a higher one that
# would otherwise be held up behind it (_precedence_for).
CLASS_PRIORITY = {
    "Relief train": 6,
    "Gatimaan Express": 5, "Vande Bharat": 5, "Rajdhani": 5, "Shatabdi": 5, "Duronto": 5, "Tejas Express": 5,
    "Mail/Express": 4,
    "Fast local": 3,
    "Suburban local": 2, "MEMU": 2, "DEMU": 2, "Passenger": 2,
    "Freight": 1,
}
PRIORITY_WEIGHT = {1: 1, 2: 2, 3: 4, 4: 8, 5: 16, 6: 32}  # each level counts double the one below
FREIGHT_LINE_KMH = 75.0
# Trains average about 72% of the line or train top speed between stops
# (acceleration, curves, signals, permanent restrictions). Calibrated so
# the Kanpur Shatabdi takes about 5 h and the Mumbai Rajdhani about 16 h.
# Suburban trains, with stations two or three km apart, rarely reach top
# speed: a CSMT - Kalyan slow local takes about 1 h 25 min.
RUNNING_FACTOR = 0.72
CLASS_RUNNING = {"Suburban local": 0.5, "Fast local": 0.55, "MEMU": 0.55, "DEMU": 0.55, "Passenger": 0.55}
LOCAL_SERVICE_WORDS = ("LOCAL", "MEMU", "DEMU", "EMU", "PASSENGER")
JUNCTION_LOCK_MIN = 2.0

TRAIN_SEED = [
    dict(id="P-101", type="passenger", route=["A","B","C","E","H"], speed=0.16, dep_tick=0),
    dict(id="P-102", type="passenger", route=["H","E","B","A"], speed=0.16, dep_tick=3),
    dict(id="F-201", type="freight", route=["A","D","K","E","I"], speed=0.10, dep_tick=6),
    dict(id="F-202", type="freight", route=["G","D","K","B","C","E"], speed=0.10, dep_tick=9),
    dict(id="P-103", type="passenger", route=["L","J","E","B","K"], speed=0.16, dep_tick=12),
    dict(id="F-203", type="freight", route=["C","B","K","F","J","L"], speed=0.10, dep_tick=15),
    dict(id="P-104", type="passenger", route=["D","K","B","E","J"], speed=0.16, dep_tick=18),
    dict(id="P-105", type="passenger", route=["G","F","K","B","C","H"], speed=0.16, dep_tick=21),
    dict(id="F-204", type="freight", route=["I","E","K","D","G"], speed=0.10, dep_tick=24),
    dict(id="P-106", type="passenger", route=["C","E","J","L"], speed=0.16, dep_tick=27),
]


from .network_catalog import get_server_spec, DEFAULT_SERVER_ID, list_servers_info

def build_seed_trains(seed_specs: Optional[List[Dict]] = None,
                       edges: Optional[List[Edge]] = None,
                       start_clock: float = START_CLOCK_MIN) -> List[Train]:
    """Trains from timetable data. The engine then sets each one's kind of
    service, stops and timetable (SimulationEngine._prepare_train)."""
    specs = seed_specs if seed_specs is not None else TRAIN_SEED
    trains = [Train(**spec) for spec in specs]
    for tr in trains:
        tr.home_terminal = tr.route[0]
        tr.dep_at = start_clock + tr.dep_tick
        tr.dwell = MIN_DWELL.get(tr.type, DEFAULT_DWELL)
        tr.turnaround = TURNAROUND_MIN
    return trains


class SimulationEngine:
    def __init__(self, server_id: str = DEFAULT_SERVER_ID):
        spec = get_server_spec(server_id)
        self.server_id: str = spec.id
        self.server_name: str = spec.name
        self.server_code: str = spec.code
        self.server_region: str = spec.region_tag
        self.server_icon: str = spec.icon
        self.server_description: str = spec.description
        self.server_ping: int = spec.ping_ms
        self.recommended_cargo: List[str] = list(spec.recommended_cargo)
        self.default_disaster_edge: str = spec.default_disaster_edge
        self.default_disaster_type: str = spec.default_disaster_type
        self.emergency_depot_id: str = spec.emergency_depot_id
        self.start_clock_min: float = spec.start_clock_min

        self.stations: List[Station] = list(spec.stations)
        self._station_by_id: Dict[str, Station] = {st.id: st for st in self.stations}
        self.edges_factory = spec.edges_factory
        self.edges: List[Edge] = spec.edges_factory()
        self._rebuild_edge_indexes()
        # Disruption areas: stretches where several sections can fail at once.
        self.areas: List[Dict] = self._build_areas(spec.areas)
        self._area_by_id: Dict[str, Dict] = {a["id"]: a for a in self.areas}
        self._next_group = 1
        self.train_seed: List[Dict] = spec.train_seed
        self.trains: List[Train] = build_seed_trains(spec.train_seed, self.edges, spec.start_clock_min)
        self.junction_station_ids: Set[str] = compute_junction_ids(self.edges)
        # Real coordinates mean the national network: real line speeds, kinds
        # of train, stopping patterns and timetables (_setup_services).
        self._geo: bool = any(s.lat or s.lng for s in self.stations[:200])
        self._setup_services()

        self.tick_count: int = 0
        self.sim_time: float = spec.start_clock_min
        self.delta_min_per_tick: float = 1.0   # sim-minutes advanced per tick
        self.speed_mult: int = 2               # how many ticks worth of time per real tick
        self.running: bool = False
        self.optimization_on: bool = True
        # Multiple infrastructure incidents can be active at once (e.g. two
        # track failures triggered together). Each entry has the same shape
        # as the old singular `disaster` dict.
        self.disasters: List[Dict] = []
        self.events: List[Dict] = []
        self.platform_occupancy: Dict[str, Set[str]] = {s.id: set() for s in self.stations}
        self._next_freight_seq = 1
        self.junction_locks: Dict[str, int] = {}
        self._reroute_after: Dict[str, int] = {}  # train id -> first tick it may try another congestion reroute
        self._safety_logged: Set[str] = set()  # "train:section" safety stops already logged
        self._ahead_logged: Set[str] = set()   # "train:section" blocked-ahead notices already logged
        # (train, working, section) -> minute until which its wait-or-detour decision stands (_settle)
        self._no_detour: Dict[tuple, float] = {}
        # Trains sent round a closed section, by train id: the route they were
        # booked on, so they can go back to it if the section reopens before
        # they reach the point where the detour leaves it.
        self._detours: Dict[str, Dict] = {}
        self.scheduled_incidents: List[Dict] = []  # demo incidents waiting for their moment
        self.demo: Optional[Dict] = None           # the demo running, if any
        self.arrivals_log: List[tuple] = []        # (minute, station, minutes late) for passenger stops
        self.saved_log: List[tuple] = []           # (minute, station, minutes saved) by detours
        self._freight_cycle = self._timetabled_freight()
        self.routing_stats = {"route_requests": len(self.trains), "safe_routes": len(self.trains), "failed_routes": 0, "routes_calculated": len(self.trains), "successful_reroutes": 0, "failed_reroutes": 0, "manual_routes": 0, "precedence": 0}
        self._log(f"[{self.server_name}] Simulation initialized. {len(self.stations)} stations, {len(self.edges)} track segments, {len(self.trains)} scheduled services.", "info")

    def _setup_services(self):
        """Line speeds, and each train's kind of service, stops and timetable."""
        if self._geo:
            self._set_line_speeds()
        self._seed_calls = {tr.id: list(tr.calls) for tr in self.trains}
        # Major stations: the ends and listed stops of long-distance trains
        # (not of locals, whose lists name suburban halts).
        self._major = {s for tr in self.trains
                       if tr.type == "passenger" and not any(w in tr.service_id.upper() for w in LOCAL_SERVICE_WORDS)
                       for s in (*tr.calls, tr.route[0], tr.route[-1])}
        for tr in self.trains:
            self._prepare_train(tr)

    def _rebuild_edge_indexes(self):
        """Build constant-time lookups for the national graph.

        `find_edge()` is intentionally a simple list scan for compatibility
        with the older network modules, but doing that scan from every train
        on every tick is prohibitively expensive once India has 100k+ track
        features. The simulation owns its edge list, so it can safely keep
        these indexes alongside it.
        """
        self._edge_by_id = {e.id: e for e in self.edges}
        self._edge_by_pair = {}
        self._adj_live: Dict[str, List] = {}
        for e in self.edges:
            self._edge_by_pair.setdefault(frozenset((e.from_id, e.to_id)), e)
            self._adj_live.setdefault(e.from_id, []).append((e.to_id, e))
            self._adj_live.setdefault(e.to_id, []).append((e.from_id, e))

    def _find_edge(self, s1: str, s2: str):
        return self._edge_by_pair.get(frozenset((s1, s2)))

    def _build_areas(self, specs) -> List[Dict]:
        """Disruption areas as ordered stations and the sections between them;
        an area needs at least two sections."""
        out = []
        for a in specs or []:
            stations = [s for s in a.get("stations", []) if s in self._station_by_id]
            edges = []
            for x, y in zip(stations, stations[1:]):
                e = self._find_edge(x, y)
                if e is None:
                    edges = []
                    break
                edges.append(e.id)
            if len(edges) >= 2:
                out.append({
                    "id": a["id"], "name": a["name"], "region": a.get("region", ""),
                    "stations": stations, "edges": edges,
                    "km": round(sum(self._edge_by_id[e].length for e in edges), 1),
                })
        return out

    def _route_is_clear(self, route: List[str]) -> bool:
        """Every consecutive pair is joined by a section that is not blocked."""
        for a, b in zip(route, route[1:]):
            e = self._find_edge(a, b)
            if e is None or e.blocked:
                return False
        return True

    def _relief_depot(self, edge: Edge) -> str:
        """Where a relief train for an incident sets out from: the timetabled
        terminal nearest the blocked section. The national network has one
        configured depot (Nagpur), so a flood near Mumbai or in Kashmir got a
        relief train from the middle of India that arrived hours after the
        section had reopened. The demo networks, which have no real
        coordinates, keep their configured depot."""
        here = self._station_by_id.get(edge.from_id)
        if here is None or not (here.lat or here.lng):
            return self.emergency_depot_id
        terminals = {end for t in self.trains if t.type != "emergency" and t.base_route
                     for end in (t.base_route[0], t.base_route[-1])}
        terminals -= {edge.from_id, edge.to_id}
        terminals = [self._station_by_id[s] for s in terminals if s in self._station_by_id]
        if not terminals:
            return self.emergency_depot_id
        return min(terminals, key=lambda s: _km(here.lat, here.lng, s.lat, s.lng)).id

    def _typical_speed(self, kind: str) -> float:
        """Median timetabled speed of one kind of train on this network.

        Trains added while it runs (booked freight, relief trains) used the
        demo networks' fixed speeds, 0.10 and 0.14 km a minute: on the national
        network, where timetabled freight runs at about 0.7, a booked freight
        train crawled at 6 km/h and a relief train took days to reach a flood."""
        speeds = sorted(s["speed"] for s in (self.train_seed or [])
                        if s.get("type") == kind and s.get("speed"))
        if speeds:
            return speeds[len(speeds) // 2]
        return {"passenger": 0.16, "freight": 0.10}.get(kind, 0.14)

    def _blocked_edges(self) -> List[Edge]:
        """Sections closed by an active incident (usually none, or a few)."""
        out = []
        for d in self.disasters:
            if d.get("active"):
                e = self._edge_by_id.get(d.get("edge_id"))
                if e is not None and e.blocked:
                    out.append(e)
        return out

    def _safe_path(self, start: str, end: str, avoid_edge_ids=(), avoid_freight_only: bool = False,
                   avoid_nodes=()) -> Optional[List[str]]:
        """Shortest open path by track length: A* over the engine's adjacency.

        network.find_alt_path() rebuilds the whole graph on every call, about
        0.1 s on the national network, and incident handling needs one search
        per affected train. This reads the prebuilt adjacency instead and
        steers the search by straight-line distance to the destination, which
        never exceeds the distance along the track."""
        if start == end:
            return [start]
        if start not in self._adj_live or end not in self._adj_live:
            return None
        avoid_e = set(avoid_edge_ids)
        avoid_n = set(avoid_nodes) - {start, end}
        goal = self._station_by_id.get(end)
        geo = bool(goal and (goal.lat or goal.lng))
        stations = self._station_by_id

        def h(node: str) -> float:
            s = stations.get(node) if geo else None
            return 0.98 * _km(s.lat, s.lng, goal.lat, goal.lng) if s else 0.0

        best = {start: 0.0}
        via: Dict[str, str] = {}
        heap = [(h(start), 0.0, start)]
        while heap:
            _, cost, node = heapq.heappop(heap)
            if cost > best.get(node, math.inf):
                continue
            if node == end:
                path = [node]
                while path[-1] != start:
                    path.append(via[path[-1]])
                return path[::-1]
            for nxt, e in self._adj_live.get(node, ()):
                if e.blocked or e.id in avoid_e or nxt in avoid_n or (avoid_freight_only and e.freight_only):
                    continue
                nc = cost + e.length
                if nc < best.get(nxt, math.inf):
                    best[nxt] = nc
                    via[nxt] = node
                    heapq.heappush(heap, (nc + h(nxt), nc, nxt))
        return None

    # ---------------- logging ----------------
    def _log(self, text: str, level: str = "info"):
        self.events.append({"t": self.sim_time, "text": text, "level": level})
        self.events = self.events[-80:]

    # ---------------- lifecycle ----------------
    def reset(self):
        self.edges = self.edges_factory()
        self._rebuild_edge_indexes()
        self.trains = build_seed_trains(self.train_seed, self.edges, self.start_clock_min)
        self.junction_station_ids = compute_junction_ids(self.edges)
        self._setup_services()
        self.tick_count = 0
        self.sim_time = self.start_clock_min
        self.running = False
        self.disasters = []
        self.events = []
        self.platform_occupancy = {s.id: set() for s in self.stations}
        self.junction_locks = {}
        self._reroute_after = {}
        self._safety_logged = set()
        self._ahead_logged = set()
        self._no_detour = {}
        self._detours = {}
        self.scheduled_incidents = []
        self.demo = None
        self.arrivals_log = []
        self.saved_log = []
        self._freight_cycle = self._timetabled_freight()
        self.routing_stats = {"route_requests": len(self.trains), "safe_routes": len(self.trains), "failed_routes": 0, "routes_calculated": len(self.trains), "successful_reroutes": 0, "failed_reroutes": 0, "manual_routes": 0, "precedence": 0}
        self._log(f"[{self.server_name}] Simulation reset.", "info")

    def _timetabled_freight(self) -> Dict[str, tuple]:
        """Seeded freight rakes and what they carry outward; they cycle."""
        return {t.id: (t.service_id, t.cargo, t.quantity) for t in self.trains if t.type == "freight"}

    def fork(self) -> "SimulationEngine":
        """Deep-copy engine state into a fresh, detached engine (used for what-if runs)."""
        clone = SimulationEngine.__new__(SimulationEngine)
        clone.server_id = self.server_id
        clone.server_name = self.server_name
        clone.server_code = self.server_code
        clone.server_region = self.server_region
        clone.server_icon = self.server_icon
        clone.server_description = self.server_description
        clone.server_ping = self.server_ping
        clone.recommended_cargo = list(self.recommended_cargo)
        clone.default_disaster_edge = self.default_disaster_edge
        clone.default_disaster_type = self.default_disaster_type
        clone.emergency_depot_id = self.emergency_depot_id
        clone.start_clock_min = self.start_clock_min
        clone.stations = self.stations  # static, safe to share
        clone._station_by_id = self._station_by_id
        clone.edges_factory = self.edges_factory
        clone.train_seed = self.train_seed
        clone.junction_station_ids = set(self.junction_station_ids)
        clone._geo = self._geo
        clone._seed_calls = self._seed_calls
        clone._major = self._major
        clone.scheduled_incidents = copy.deepcopy(self.scheduled_incidents)
        clone.demo = self.demo
        clone.areas = self.areas  # static, safe to share
        clone._area_by_id = self._area_by_id
        clone._next_group = self._next_group
        clone.arrivals_log = list(self.arrivals_log)
        clone.saved_log = list(self.saved_log)
        # Copy only the mutable per-edge state; the (large, immutable) track
        # geometry is shared rather than deep-copied on every what-if run.
        clone.edges = []
        for e in self.edges:
            ce = copy.copy(e)
            ce.occupied_by = list(e.occupied_by)
            clone.edges.append(ce)
        clone._rebuild_edge_indexes()
        clone.trains = copy.deepcopy(self.trains)
        clone.tick_count = self.tick_count
        clone.sim_time = self.sim_time
        clone.delta_min_per_tick = self.delta_min_per_tick
        clone.speed_mult = self.speed_mult
        clone.running = False
        clone.optimization_on = self.optimization_on
        clone.disasters = copy.deepcopy(self.disasters)
        clone.events = []  # forks don't pollute the live log
        clone.platform_occupancy = copy.deepcopy(self.platform_occupancy)
        clone._next_freight_seq = self._next_freight_seq
        clone.junction_locks = copy.deepcopy(self.junction_locks)
        clone._reroute_after = dict(self._reroute_after)
        clone._safety_logged = set(self._safety_logged)
        clone._ahead_logged = set(self._ahead_logged)
        clone._no_detour = dict(self._no_detour)
        clone._detours = {k: dict(v) for k, v in self._detours.items()}
        clone._track_boxes = getattr(self, "_track_boxes", None)
        clone._freight_cycle = dict(self._freight_cycle)
        clone.routing_stats = copy.deepcopy(self.routing_stats)
        return clone

    # ---------------- external actions ----------------
    def _incident_already_active(self, edge_id, incident_type=None):
        """Return True when this exact infrastructure incident is already active."""
        for d in self.disasters:
            if not d.get("active"):
                continue
            if d.get("edge_id") == edge_id and (
                incident_type is None or d.get("incident_type") == incident_type
            ):
                return True
        return False

    def trigger_disasters(self, edge_ids: List[str],
                           duration_min: Optional[float] = None,
                           silent: bool = False,
                           incident_type: Optional[str] = None):
        """Trigger multiple simultaneous incidents (e.g. two track failures
        at once) in a single call. Returns one result dict per edge."""
        results = []
        for edge_id in edge_ids:
            results.append(self.trigger_disaster(
                edge_id=edge_id, duration_min=duration_min,
                silent=silent, incident_type=incident_type,
            ))
        return results

    def trigger_disaster(self, edge_id: Optional[str] = None,
                          duration_min: Optional[float] = None,
                          silent: bool = False,
                          incident_type: Optional[str] = None,
                          auto_clear: bool = False):
        """Close a section (flood or track failure). `duration_min` is how
        long it is expected to take, or None when that is not known. A live
        closure stays until the controller reopens it; the closure forecast's
        copies (auto_clear) reopen it at the time they assume."""
        edge_id = edge_id or self.default_disaster_edge
        incident_type = incident_type or self.default_disaster_type

        # Guard on the edge alone (not edge+type): two different incident
        # types stacked on the same edge is what caused the premature-clear
        # bug (a short flood's timer would unblock an edge a longer track
        # failure was still supposed to be holding). One edge, one incident
        # at a time -- exactly matching control_track()'s guard below.
        if self._incident_already_active(edge_id):
            self._log(f"Incident already active on {self._edge_label(edge_id)}; duplicate trigger ignored.", "warning")
            return {"ok": False, "duplicate": True, "edge_id": edge_id, "incident_type": incident_type}

        """Block a synthetic track section and let the routing engine react.
        Multiple different sections may be blocked at the same time -- each
        gets its own entry in self.disasters -- so this no longer refuses
        just because another, different section is already down."""
        endpoints = self._edge_endpoints(edge_id)
        edge = self._find_edge(*endpoints)
        if edge is None:
            return {"ok": False, "error": f"Track {edge_id} not found"}
        incident_type = incident_type if incident_type in {"flood", "track_failure"} else "flood"
        if auto_clear and not duration_min:
            duration_min = DISASTER_DURATION_MIN  # a forecast needs a time to reopen at
        return self._close_section(edge, incident_type, duration_min,
                                   manual=not auto_clear, log=not silent, silent=silent)

    def _close_section(self, edge: Edge, incident_type: str, duration_min: Optional[float],
                       manual: bool = True, log: bool = True, silent: bool = False,
                       group: str = "", relief: bool = True, by: str = "") -> Dict:
        """Close a whole section, every line of it, in both directions.

        A closure stays until the controller reopens it. `duration_min` is the
        time it is expected to take, or None when nobody knows: trains weigh
        waiting against a detour only when the time is known (_divert_around).
        Only the closure forecast's copies of the network (manual=False)
        reopen sections by themselves, at the time they assume."""
        expected = float(duration_min) if duration_min else None
        clear_at = self.sim_time + max(1.0, expected) if expected else None
        edge.blocked = True
        edge.incident_type = incident_type
        self._no_detour.clear()
        self.disasters.append({
            "active": True,
            "since": self.sim_time,
            "clear_at": clear_at,
            "manual": manual,
            "edge_id": edge.id,
            "incident_type": incident_type,
            "group": group,
        })
        # In the map data other sections can run over the same rails (lines
        # sharing the approach to a big station, through sections that skip
        # one). They close with it, so no train runs over the closed track.
        also = []
        for other, f0, f1 in self._shared_track(edge):
            if any(d.get("active") and d.get("edge_id") == other.id and not d.get("shadow_of")
                   for d in self.disasters):
                continue  # closed in its own right already
            if not other.blocked:
                other.incident_type = incident_type
            other.blocked = True
            self.disasters.append({
                "active": True, "since": self.sim_time, "clear_at": clear_at, "manual": manual,
                "edge_id": other.id, "incident_type": incident_type, "group": group,
                "shadow_of": edge.id, "span": [round(f0, 4), round(f1, 4)],
            })
            also.append(other)
        if log:
            what = "FLOOD" if incident_type == "flood" else "TRACK FAILURE"
            when = (f"expected to reopen in about {expected:.0f} min" if expected
                    else "reopening time not known, so trains heading for it take another route")
            shared = ""
            if also:
                names = ", ".join(self._edge_label(e.id) for e in also[:3])
                more = f" and {len(also) - 3} more" if len(also) > 3 else ""
                shared = f" Its track also carries {names}{more}, closed with it."
            self._log(f"⚠ {what} — {self._edge_label(edge.id)} is BLOCKED{by}, both directions; {when}.{shared}",
                      "critical")
        self._apply_blocked_edge_safety(edge)
        for other in also:
            self._apply_blocked_edge_safety(other)
        self._proactive_route_audit()
        out = {"ok": True, "edge_id": edge.id, "incident_type": incident_type}
        if relief:
            out.update(self._dispatch_relief(edge, silent))
        return out

    def _dispatch_relief(self, edge: Edge, silent: bool = False) -> Dict:
        """Send a relief (emergency) train to a section that has just closed,
        as the base model did for every flood and track failure: from the
        timetabled terminal nearest the section to its nearer end. It works
        there until the section reopens, then runs back and stands by for the
        next incident. A relief unit standing by at that terminal goes first."""
        on_way = next((t for t in self.trains if t.type == "emergency" and t.mission_edge == edge.id
                       and not t.returning_home and t.status not in ("available", "completed")), None)
        if on_way:
            return {"relief_train": on_way.id, "relief_from": on_way.home_terminal}
        depot_id = self._relief_depot(edge)
        candidates = [p for target in (edge.from_id, edge.to_id)
                      if (p := self._safe_path(depot_id, target)) and len(p) > 1]
        if not candidates:
            if not silent:
                self._log(f"No relief train can reach {self._edge_label(edge.id)} from "
                          f"{self._station_name(depot_id)} while it is blocked.", "warning")
            return {"relief_train": None, "relief_from": None}
        route = min(candidates, key=len)
        relief = next((t for t in self.trains if t.type == "emergency" and t.status == "available"
                       and t.route and t.route[t.route_idx] == depot_id), None)
        if relief is None:
            relief_prefix = "E" if not self.server_code else f"E-{self.server_code.split('-')[0]}"
            # Relief trains run a little below the network's usual passenger
            # speed (0.14 against 0.16 on the demo networks).
            relief = Train(id=f"{relief_prefix}-{300 + self._next_freight_seq}", type="emergency",
                           route=route, speed=round(0.875 * self._typical_speed("passenger"), 3),
                           dep_at=self.sim_time)
            self._next_freight_seq += 1
            self.trains.append(relief)
        else:
            relief.route, relief.base_route = route, list(route)
            relief.route_idx, relief.progress = 0, 0.0
            relief.status, relief.started, relief.dep_at = "scheduled", False, self.sim_time
            relief.delay, relief.rerouted, relief.manual_route = 0.0, False, False
            relief.returning_home, relief.relief_working = False, False
            self._clear_waiting(relief)
        relief.home_terminal = depot_id
        relief.mission_edge = edge.id
        self._prepare_train(relief)
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["route_requests"] += 1
        self.routing_stats["safe_routes"] += 1
        if not silent:
            self._log(
                f"Relief train {relief.service_id} dispatched from {self._station_name(route[0])} to "
                f"{self._station_name(route[-1])}: {self._route_text(route)}.",
                "emergency",
            )
        return {"relief_train": relief.id, "relief_from": depot_id}

    def control_track_multi(self, edge_ids: List[str], action: str, duration_min: Optional[float] = None,
                            limit_kmh: Optional[float] = None) -> Dict:
        """Apply the same dispatcher action (flood/track_failure/restrict/clear)
        to several tracks in one call -- e.g. two simultaneous track failures
        entered together. Returns per-edge results plus an overall summary."""
        results = [self.control_track(eid, action, duration_min, limit_kmh) for eid in edge_ids]
        ok = all(r.get("ok") for r in results)
        return {"ok": ok, "results": results}

    def control_track(self, edge_id: str, action: str, duration_min: Optional[float] = None,
                      limit_kmh: Optional[float] = None, group: str = "", relief: bool = True,
                      log: bool = True) -> Dict:
        """Dispatcher control of a section: close it (flood, track failure),
        every line of it in both directions; restrict its speed (fog, rain,
        track work); or return it to service. Closures and restrictions stay
        until the controller clears them. `duration_min` is how long they are
        expected to take, or None when that is not known."""
        edge = self._edge_by_id.get(edge_id)
        if edge is None:
            return {"ok": False, "error": f"Track {edge_id} not found"}
        action = action.lower().strip()
        if action in {"restrict", "speed_restriction", "caution"}:
            # A caution order: trains keep running, no faster than the limit.
            if self._incident_already_active(edge_id):
                return {"ok": False, "error": f"{edge_id} already has an active incident", "edge_id": edge_id}
            limit = float(max(10.0, min(160.0, limit_kmh or 30.0)))
            edge.caution = limit
            edge.incident_type = "speed_restriction"
            self.disasters.append({"active": True, "since": self.sim_time,
                                   "clear_at": self.sim_time + max(1.0, duration_min) if duration_min else None,
                                   "manual": True, "edge_id": edge_id, "incident_type": "speed_restriction",
                                   "limit_kmh": limit, "group": group})
            if log:
                when = f"expected for about {duration_min:.0f} min" if duration_min else "for a time not known"
                self._log(f"⚠ SPEED RESTRICTION — {self._edge_label(edge_id)}: {limit:.0f} km/h, {when}, "
                          f"until lifted.", "critical")
            return {"ok": True, "action": "speed_restriction", "edge_id": edge_id, "limit_kmh": limit}
        if action in {"block", "flood", "track_failure", "failure"}:
            incident_type = "flood" if action == "flood" else "track_failure"
            recs = [d for d in self.disasters if d.get("active") and d.get("edge_id") == edge_id]
            if any(not d.get("shadow_of") for d in recs):
                return {"ok": False, "error": f"{edge_id} already has an active incident", "edge_id": edge_id}
            # Closed so far only because it shares track with a closed section:
            # it now closes in its own right.
            self.disasters = [d for d in self.disasters if not any(d is r for r in recs)]
            out = self._close_section(edge, incident_type, duration_min, log=log, group=group,
                                      relief=relief, by=" by dispatcher command")
            return {**out, "action": incident_type}
        if action == "clear":
            # Its own incidents, and the closures of sections sharing its track.
            # A closure it shares with another closed section stays.
            gone = [d for d in self.disasters
                    if (d.get("edge_id") == edge_id and not d.get("shadow_of")) or d.get("shadow_of") == edge_id]
            self.disasters = [d for d in self.disasters if not any(d is g for g in gone)]
            edge.caution = 0.0
            reopened = []
            for eid in dict.fromkeys([edge_id] + [d["edge_id"] for d in gone]):
                e = self._edge_by_id.get(eid)
                if e is None or any(d.get("active") and d.get("edge_id") == eid for d in self.disasters):
                    continue
                e.blocked = False
                e.incident_type = "speed_restriction" if e.caution else ""
                reopened.append(e)
            gone_ids = {e.id for e in reopened}
            self._ahead_logged = {k for k in self._ahead_logged if k.rsplit(":", 1)[-1] not in gone_ids}
            self._no_detour.clear()
            if log:
                if edge in reopened:
                    self._log(f"TRACK CLEAR — {self._edge_label(edge_id)} returned to service.", "info")
                else:
                    self._log(f"{self._edge_label(edge_id)} stays closed: it runs on the same track as a closed "
                              f"section.", "warning")
            for e in reopened:
                self._restore_booked_routes(e)
            self._enforce_blocked_sections()  # trains stopped on it run on straight away
            return {"ok": True, "action": "clear", "edge_id": edge_id}
        return {"ok": False, "error": "Unknown track action"}

    # ---------------- disruption areas: several sections at once ----------------
    def disrupt_area(self, area_id: str, pattern: str = "continuous", count: int = 3, action: str = "flood",
                     duration_min: Optional[float] = None) -> Dict:
        """Close several sections of a disruption area at once: `count`
        sections in a row ("continuous"), or here and there along the area
        with gaps between them ("scattered"). Each closes completely, both
        directions. Sections that already have an incident are left as they
        are. `duration_min` is the expected time, or None when not known."""
        area = self._area_by_id.get(area_id)
        if area is None:
            return {"ok": False, "error": "There is no such disruption area on this network."}
        if action not in ("flood", "track_failure"):
            return {"ok": False, "error": "Choose a flood or a track failure."}
        free = [e for e in area["edges"] if not self._incident_already_active(e)]
        if not free:
            return {"ok": False, "error": "Every section in this area already has an incident."}
        n = max(1, min(int(count), len(free)))
        position = {e: i for i, e in enumerate(area["edges"])}
        if pattern == "scattered":
            order = list(free)
            random.shuffle(order)
            chosen: List[str] = []
            for e in order:  # gaps between them where the area allows
                if len(chosen) < n and all(abs(position[e] - position[c]) > 1 for c in chosen):
                    chosen.append(e)
            for e in order:
                if len(chosen) < n and e not in chosen:
                    chosen.append(e)
        else:
            runs, run = [], []
            for e in area["edges"]:
                if e in free:
                    run.append(e)
                else:
                    if run:
                        runs.append(run)
                    run = []
            if run:
                runs.append(run)
            long_enough = [r for r in runs if len(r) >= n]
            pick = random.choice(long_enough) if long_enough else max(runs, key=len)
            start = random.randint(0, max(0, len(pick) - n))
            chosen = pick[start:start + n]
        chosen.sort(key=position.get)
        return self._disrupt_sections(area, chosen, action, duration_min,
                                      "in a row" if pattern != "scattered" else "here and there")

    def _disrupt_sections(self, area: Dict, edge_ids: List[str], action: str, duration_min: Optional[float],
                          how: str = "", label: str = "") -> Dict:
        """Close the given sections of an area together, as one incident group,
        with one relief train for the group."""
        group = f"G{self._next_group}"
        self._next_group += 1
        closed, relief = [], {}
        for eid in edge_ids:
            e = self._edge_by_id.get(eid)
            if e is None or self._incident_already_active(eid):
                continue
            r = self.control_track(eid, action, duration_min, group=group, relief=not closed, log=False)
            if r.get("ok"):
                if not closed:
                    relief = {k: r.get(k) for k in ("relief_train", "relief_from")}
                closed.append(eid)
        if not closed:
            return {"ok": False, "error": "None of those sections could be closed."}
        what = "flooded" if action == "flood" else "failed"
        when = (f"Expected to reopen in about {duration_min:.0f} min" if duration_min
                else "Reopening time not known, so trains heading for them take other routes")
        names = "; ".join(self._edge_label(e) for e in closed)
        self._log(f"⚠ DISRUPTION — {label or area['name']}: {len(closed)} section{'s' if len(closed) > 1 else ''} "
                  f"{what}{(' ' + how) if how else ''}, both directions: {names}. {when}; "
                  f"they stay closed until reopened.", "critical")
        return {"ok": True, "area_id": area["id"], "group": group, "edges": closed, **relief}

    def clear_area(self, area_id: str) -> Dict:
        """Reopen every section of a disruption area that has an incident."""
        area = self._area_by_id.get(area_id)
        if area is None:
            return {"ok": False, "error": "There is no such disruption area on this network."}
        reopened = [e for e in area["edges"] if self._incident_already_active(e)]
        for e in reopened:
            self.control_track(e, "clear", log=False)
        if reopened:
            self._log(f"AREA REOPENED — {area['name']}: {len(reopened)} section"
                      f"{'s' if len(reopened) > 1 else ''} back in use.", "info")
        return {"ok": True, "area_id": area_id, "reopened": reopened}

    def _apply_blocked_edge_safety(self, edge):
        """Immediately enforce a blocked section in train state.
        A train already on the section, however little of it it has run,
        stops exactly where it is until the section reopens: it neither
        advances, reverses nor jumps back to the station behind it. A train
        at its entrance stays at the station; what it does next (wait a
        little, go round or turn back) is decided by _proactive_dispatch_check,
        and trains further away by _proactive_route_audit."""
        for tr in self.trains:
            if tr.status in {"available", "arrived", "completed"}:
                continue
            frm, to = tr.current_leg()
            if not frm or not to or not edge.connects(frm, to):
                continue
            if tr.progress > 0 and not self._clear_of_closure(tr, edge):
                self._force_safety_hold(tr, edge)

    def add_freight_order(self, origin: str, destination: str, cargo: str, quantity: float):
        """Spawns freight train(s) fulfilling a business shipment request.

        An order that fits within what the route can carry in one working
        (its tightest per-slot track rating) is dispatched as a single
        train, same as before. An order that exceeds that -- e.g. 1000t
        requested over a route whose tightest section only rates 210t per
        slot -- is automatically split into multiple workings, each within
        capacity, rather than accepted as one overloaded train or silently
        rejected. Returns a single train_id (str) for an unsplit order, or
        a list of train_ids when it had to be split.
        """
        path = self._safe_path(origin, destination)
        if not path:
            raise ValueError(f"No safe route from {self._station_name(origin)} to {self._station_name(destination)}")

        route_edges = [self._find_edge(a, b) for a, b in zip(path, path[1:])]
        per_slot_ratings = [e.max_load / max(1, e.capacity) for e in route_edges if e and e.max_load > 0]
        ceiling = min(per_slot_ratings) if per_slot_ratings else None

        if ceiling and quantity > ceiling:
            remaining = quantity
            train_ids = []
            distinct_routes = 1
            used_edge_ids: set = {e.id for e in route_edges if e}
            current_path, current_ceiling = path, ceiling
            # How many concurrent workings the tightest track on the current
            # route can actually hold before it's full -- only once we've
            # placed that many trains on it does it make sense to go looking
            # for a different physical corridor.
            current_path_capacity = min((e.capacity for e in route_edges if e), default=1)
            chunks_on_current_path = 0
            i = 0
            while remaining > 0.05 and i < 50:  # hard cap: never loop forever
                chunk = round(min(current_ceiling, remaining), 1)
                remaining -= chunk
                train_ids.append(self._spawn_single_freight_working(
                    current_path, cargo, chunk, dep_offset=i * 3,
                ))
                chunks_on_current_path += 1
                i += 1
                if remaining > 0.05:
                    # Keep loading the route we already have as long as it
                    # still has spare concurrent-train capacity -- no reason
                    # to detour onto a longer corridor when the direct one
                    # is open. Only once it's actually full do we look for a
                    # genuinely different route (one that shares no edges
                    # with any route already used by this order), and fall
                    # back to reusing an already-used route (still staggered
                    # in departure time) when no alternate physical path exists.
                    if chunks_on_current_path < current_path_capacity:
                        continue
                    alt = self._safe_path(origin, destination, used_edge_ids)
                    if alt and len(alt) > 1:
                        alt_edges = [self._find_edge(a, b) for a, b in zip(alt, alt[1:])]
                        alt_ratings = [e.max_load / max(1, e.capacity) for e in alt_edges if e and e.max_load > 0]
                        current_path = alt
                        current_ceiling = min(alt_ratings) if alt_ratings else ceiling
                        current_path_capacity = min((e.capacity for e in alt_edges if e), default=1)
                        chunks_on_current_path = 0
                        used_edge_ids |= {e.id for e in alt_edges if e}
                        distinct_routes += 1
                    else:
                        current_path, current_ceiling = path, ceiling
            n_workings = len(train_ids)
            route_note = (f" across {distinct_routes} distinct routes" if distinct_routes > 1
                         else f" via {self._route_text(path)}")
            self._log(
                f"Freight order accepted: {quantity}t {cargo} {origin}→{destination} exceeds "
                f"{ceiling:.0f}t per working on this route; split into {n_workings} workings"
                f"{route_note} ({', '.join(train_ids)}).",
                "freight",
            )
            return train_ids

        train_id = self._spawn_single_freight_working(path, cargo, quantity, dep_offset=0)
        service_label = next((t.service_id for t in self.trains if t.id == train_id), train_id)
        self._log(f"Freight order accepted: {quantity}t {cargo} from {self._station_name(origin)} to "
                  f"{self._station_name(destination)}. Working {service_label}: {self._route_text(path)}.", "freight")
        return train_id

    def _spawn_single_freight_working(self, path: List[str], cargo: str, quantity: float, dep_offset: int) -> str:
        dep_at = self.sim_time + dep_offset
        reusable = next((t for t in self.trains if t.type == "freight"
                         and t.status == "available"
                         and t.route[t.route_idx] == path[0]), None)
        if reusable:
            reusable.route = path
            reusable.base_route = list(path)
            reusable.route_idx = 0
            reusable.progress = 0.0
            reusable.service_id = self._next_working_number(reusable)
            reusable.status = "scheduled"
            reusable.started = False
            reusable.dep_at = dep_at
            reusable.returning_home = False
            reusable.manual_route = False
            reusable.rerouted = False
            reusable.cargo = cargo
            reusable.quantity = quantity
            self._prepare_train(reusable)
            train_id = reusable.id
        else:
            train_id = f"F-{300 + self._next_freight_seq}"
            self._next_freight_seq += 1
            train = Train(id=train_id, type="freight", route=path, speed=self._typical_speed("freight"),
                          dep_at=dep_at, cargo=cargo, quantity=quantity)
            train.home_terminal = path[0]
            self.trains.append(train)
            self._prepare_train(train)
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["route_requests"] += 1
        self.routing_stats["safe_routes"] += 1
        return train_id

    def change_train_route(self, train_id: str, destination: str, via: Optional[List[str]] = None) -> Dict:
        """Manual dispatcher route authority. A train standing at a station takes the
        new route from there; a train between stations runs on to the station ahead
        and takes it from there, so it never jumps or reverses. The requested path is
        validated against the network and blocked sections are avoided."""
        tr = next((t for t in self.trains if t.id == train_id), None)
        if tr is None:
            return {"ok": False, "error": "Train not found"}
        if destination not in self._station_by_id:
            return {"ok": False, "error": "Unknown destination"}
        mid_section = tr.progress > 0 and tr.current_leg()[1] is not None
        anchor = tr.route_idx + 1 if mid_section else tr.route_idx
        current = tr.route[anchor]
        waypoints = [current]
        for stop in [*(via or []), destination]:
            if stop not in self._station_by_id:
                return {"ok": False, "error": "Invalid waypoint"}
            if stop != waypoints[-1]:
                waypoints.append(stop)
        # Shortest safe path between each pair of waypoints.
        full = [current]
        for a, b in zip(waypoints, waypoints[1:]):
            segment = self._safe_path(a, b, avoid_freight_only=(tr.type not in ("freight", "emergency")))
            if not segment:
                return {"ok": False, "error": f"No safe route from {self._station_name(a)} to {self._station_name(b)}"}
            full.extend(segment[1:])
        # Keep the ground already covered (and the section in progress) so
        # route_idx and progress still describe where the train is.
        tr.route = tr.route[:anchor] + full
        tr.base_route = list(tr.route)
        tr.rerouted = False
        tr.manual_route = True
        if not mid_section:
            tr.progress = 0.0
            tr.status = "held" if tr.manual_hold else ("waiting" if tr.started else "scheduled")
        # New stops for the new route, and a timetable from where the train
        # takes it.
        self._prepare_train(tr, plan=False)
        reach = self._path_minutes(tr, tr.route[tr.route_idx:anchor + 1], tr.progress) if mid_section else 0.0
        self._plan_timetable(tr, from_idx=anchor, start=max(self.sim_time, tr.dep_at) + reach)
        self.routing_stats["route_requests"] += 1
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["safe_routes"] += 1
        self.routing_stats["manual_routes"] += 1
        self._log(f"MANUAL ROUTE — {tr.service_id}: {self._route_text(full)}.", "route")
        return {"ok": True, "train_id": tr.id, "unit_id": tr.unit_id, "service_id": tr.service_id, "route": full}

    def _next_working_number(self, tr: Train) -> str:
        """Number the consist's next working. The physical unit keeps its id.

        A numbered train comes back as its pair, the way Indian Railways
        numbers return workings (12033 out, 12034 back); a local working named
        after its two ends swaps them (PRYJ-CNB MEMU back as CNB-PRYJ MEMU).
        Anything else gets the unit id with a working count."""
        tr.working_cycle += 1
        sid = tr.service_id or ""
        numbered = re.match(r"^(\d{5})(\s.+)$", sid)
        if numbered:
            n = int(numbered.group(1))
            return f"{n + 1 if n % 2 else n - 1:05d}{numbered.group(2)}"
        local = re.match(r"^([A-Z]+)-([A-Z]+)(\s.+)$", sid)
        if local:
            return f"{local.group(2)}-{local.group(1)}{local.group(3)}"
        return f"{tr.unit_id}-R{tr.working_cycle}"

    def _start_next_service_working(self, tr: Train, origin: str) -> bool:
        """Turn passenger/freight stock around and dispatch the next working.
        The physical train remains in the fleet; its service number changes."""
        if tr.type == "emergency":
            return False

        # Continue the same service pattern back toward the home terminal.
        target = tr.home_terminal
        if origin == target:
            # At home: resume the original outward working.
            route = list(tr.base_route)
            if not route or route[0] != origin:
                route = find_alt_path(self.edges, origin, tr.base_route[-1] if tr.base_route else origin,
                                      avoid_edge_id="__none__", avoid_blocked=True,
                                      avoid_freight_only=(tr.type not in ("freight", "emergency"))) or [origin]
        else:
            # At the destination: run back the way the outward working came,
            # as a real return working does, unless part of it is now blocked.
            back = list(reversed(tr.base_route))
            if len(back) > 1 and back[0] == origin and back[-1] == target and self._route_is_clear(back):
                route = back
            else:
                route = find_alt_path(self.edges, origin, target,
                                      avoid_edge_id="__none__", avoid_blocked=True,
                                      avoid_freight_only=(tr.type not in ("freight", "emergency")))
        if not route or len(route) < 2:
            tr.status = "available"
            tr.returning_home = False
            self._log(
                f"{tr.service_id} completed at {self._station_name(origin)} but no safe next working "
                f"exists; {tr.unit_id} is AVAILABLE.",
                "track",
            )
            return False

        tr.service_id = self._next_working_number(tr)
        tr.route = route
        tr.route_idx = 0
        tr.progress = 0.0
        tr.started = False
        tr.dep_at = self.sim_time
        tr.status = "scheduled"
        tr.returning_home = False
        tr.manual_route = False
        tr.rerouted = False
        tr.manual_hold = False
        tr.actual_arrival = 0.0
        tr.delay = 0.0
        tr.safety_hold = False
        tr.waiting_since = 0.0
        tr.waiting_reason = ""
        tr.auto_routing_attempts = 0
        tr.safety_hold = False
        if tr.type == "freight":
            tr.cargo = ""
            tr.quantity = 0.0
        self._prepare_train(tr)
        self._log(
            f"TURNAROUND — {tr.unit_id}: {tr.service_id} formed at "
            f"{self._station_name(origin)} for "
            f"{self._station_name(route[-1])}: {self._route_text(route)}.",
            "turnaround",
        )
        self.routing_stats["route_requests"] += 1
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["safe_routes"] += 1
        return True

    # What a timetabled empty working carries on its way back.
    _RELOAD = {"Empty coal wagons": ("Coal", 165.0), "Empty wagons": ("Grain", 140.0),
               "Empty container flats": ("Containers", 120.0)}

    def _start_freight_cycle_leg(self, tr: Train, origin: str) -> bool:
        """Next leg of a timetabled freight rake: back from where it unloaded,
        or out again from where it loads. False if it cannot run either."""
        service, cargo, quantity = self._freight_cycle[tr.id]
        outward = tr.base_route
        if not outward or len(outward) < 2:
            return False
        if origin == outward[-1]:
            route, loaded = list(reversed(outward)), False
        elif origin == outward[0]:
            route, loaded = list(outward), True
        else:
            return False
        if not self._route_is_clear(route):
            route = find_alt_path(self.edges, origin, route[-1], avoid_edge_id="__none__", avoid_blocked=True)
            if not route or len(route) < 2:
                return False
        if loaded:
            tr.service_id, tr.cargo, tr.quantity = service, cargo, quantity
        else:
            tr.service_id = f"{service} RETURN"
            tr.cargo, tr.quantity = self._RELOAD.get(cargo, ("Empty wagons", 35.0))
        tr.working_cycle += 1
        tr.route = route
        tr.route_idx = 0
        tr.progress = 0.0
        tr.started = False
        tr.dep_at = self.sim_time
        tr.status = "scheduled"
        tr.returning_home = False
        tr.manual_route = tr.manual_hold = tr.rerouted = tr.safety_hold = False
        tr.delay = 0.0
        tr.actual_arrival = 0.0
        tr.waiting_since = 0.0
        tr.waiting_reason = ""
        tr.auto_routing_attempts = 0
        self._prepare_train(tr)
        self._log(
            f"{service} {'loaded again' if loaded else 'unloaded'} at {self._station_name(origin)}; "
            f"{tr.service_id} now runs to {self._station_name(route[-1])} with {tr.cargo.lower()}.",
            "freight",
        )
        return True

    def _assign_freight_load(self, tr: Train):
        """Randomly load a freight working with goods when it departs.
        Only called for freight trains that don't already have an explicit
        load (e.g. from a dispatcher-placed freight order, which carries
        its own cargo/quantity and is left untouched).
        Quantity is capped against each track's rating divided by how many
        trains that track can hold at once (its capacity) -- not the full
        rating -- so that even when a multi-capacity segment is carrying as
        many simultaneous trains as it allows, their combined tonnage still
        can't exceed what the corridor is actually rated for.
        """
        cargo_options = self.recommended_cargo or ["Steel", "Electronics", "Machinery", "Grain"]
        tr.cargo = random.choice(cargo_options)
        route_edges = [self._find_edge(a, b) for a, b in zip(tr.route, tr.route[1:])]
        per_slot_ratings = [e.max_load / max(1, e.capacity) for e in route_edges if e and e.max_load > 0]
        ceiling = min(per_slot_ratings) if per_slot_ratings else 200.0
        floor = min(60.0, ceiling * 0.3)
        tr.quantity = round(random.uniform(floor, max(floor, ceiling * 0.85)), 1)
        self._log(
            f"{tr.service_id} departing {self._station_name(tr.route[0])} loaded with "
            f"{tr.quantity}t {tr.cargo}.",
            "freight",
        )

    def _finish_working(self, tr: Train, final_station: str):
        """Handle completion of one working without removing the physical train."""
        if tr.type == "emergency" and tr.mission_edge and not tr.returning_home:
            site = self._edge_by_id.get(tr.mission_edge)
            if site is not None and site.blocked:
                # At the site: it works there, clear of the platforms, until
                # the section reopens, and looks again every minute.
                if not tr.relief_working:
                    tr.relief_working = True
                    self._release_platform(final_station, tr.id)
                    self._log(f"Relief train {tr.service_id} at {self._station_name(final_station)}, working on "
                              f"{self._edge_label(site.id)} until it reopens.", "emergency")
                tr.turnaround_until = self.sim_time + 1.0
                return
            tr.relief_working = False
        self._release_platform(final_station, tr.id)
        tr.completed_services += 1
        tr.completed_arrivals += 1
        # On time = arrived within ON_TIME_TOLERANCE_MIN of its running time.
        # tr.delay holds only time lost to congestion, blocks and holds (not
        # booked stops); the timetable figure mixes ticks with minutes, so it
        # marked every long-distance train late.
        if tr.delay <= ON_TIME_TOLERANCE_MIN:
            tr.on_time_arrivals += 1

        if tr.type == "emergency":
            # Emergency consists return to their designated depot, then remain available.
            if final_station != tr.home_terminal and not tr.returning_home:
                back = find_alt_path(self.edges, final_station, tr.home_terminal,
                                     avoid_edge_id="__none__", avoid_blocked=True)
                if back and len(back) > 1:
                    tr.route = back
                    tr.route_idx = 0
                    tr.progress = 0.0
                    tr.returning_home = True
                    tr.status = "returning"
                    # The run back is a new working with its own timetable.
                    tr.delay = 0.0
                    tr.dep_at = self.sim_time
                    self._prepare_train(tr)
                    self._log(
                        f"{tr.service_id} completed relief work; {tr.unit_id} returning to "
                        f"{self._station_name(tr.home_terminal)}.",
                        "emergency",
                    )
                    return
            tr.returning_home = False
            tr.mission_edge = ""
            tr.status = "available"
            self._log(
                f"{tr.unit_id} returned to {self._station_name(final_station)} and is AVAILABLE for emergency duty.",
                "info",
            )
            return

        if tr.type == "freight":
            # Timetabled freight cycles like a real rake: unload, run back
            # (empties go back loaded), load again. Without this every seeded
            # freight train sat idle after its first trip, and within a
            # simulated day the network had no freight moving at all.
            if tr.id in self._freight_cycle and self._start_freight_cycle_leg(tr, final_station):
                return
            # A dispatcher-booked working is a one-shot delivery: the consist
            # stays where it delivered and becomes AVAILABLE, and
            # add_freight_order() reuses any AVAILABLE consist standing at a
            # new order's origin instead of always spawning a new train.
            tr.status = "available"
            tr.returning_home = False
            tr.route = [final_station]
            tr.route_idx = 0
            tr.progress = 0.0
            tr.cargo = ""
            tr.quantity = 0.0
            self._log(
                f"{tr.service_id} delivered its load to {self._station_name(final_station)}; "
                f"{tr.unit_id} is AVAILABLE there for the next freight order.",
                "freight",
            )
            return

        # Passenger: never disappears. Form a new working for the same consist.
        self._start_next_service_working(tr, final_station)

    # ---------------- dispatcher controls ----------------
    def set_manual_hold(self, train_id: str, hold: bool) -> bool:
        """Dispatcher hold. A train at a station is held there. A train between
        stations runs on to the station ahead and is held there, the way a
        controller holds a train at the next signal; it never stops mid-section
        or jumps back to the station behind it."""
        tr = next((t for t in self.trains if t.id == train_id), None)
        if tr is None:
            return False
        tr.manual_hold = hold
        if tr.status in ("available", "completed"):
            return True  # not running a working; the hold applies to its next one
        if hold:
            if tr.progress > 0 and tr.current_leg()[1]:
                self._log(f"DISPATCHER HOLD — {tr.service_id} will be held at "
                          f"{self._station_name(tr.route[tr.route_idx + 1])}.", "critical")
            else:
                tr.status = "held"
                self._log(f"DISPATCHER HOLD — {tr.service_id} held at "
                          f"{self._station_name(tr.route[tr.route_idx])}.", "critical")
        elif tr.status == "held":
            tr.status = "waiting" if tr.started else "scheduled"
            self._log(f"DISPATCHER RELEASE — {tr.service_id} cleared to proceed.", "info")
        else:
            self._log(f"DISPATCHER RELEASE — {tr.service_id} will run on without a hold.", "info")
        return True

    def _junction_available(self, station_id: str) -> bool:
        return self.junction_locks.get(station_id, 0.0) <= self.sim_time

    def _lock_junction(self, station_id: str):
        if station_id in JUNCTION_STATION_IDS:
            self.junction_locks[station_id] = self.sim_time + JUNCTION_LOCK_MIN

    # ---------------- congestion-aware dispatch helpers ----------------
    WAIT_REROUTE_THRESHOLD_MIN = 10.0
    WAIT_ALERT_THRESHOLD_MIN = 5.0
    REROUTE_RETRY_MIN = 5.0  # simulated minutes between congestion reroute searches for one train

    def _set_waiting(self, tr: Train, reason: str, delta: float):
        """Record real operational waiting and accumulate delay once per tick."""
        if tr.waiting_since == 0 or tr.waiting_reason != reason:
            tr.waiting_since = self.sim_time
            tr.waiting_reason = reason
        tr.status = "waiting"
        tr.delay += delta

    def _clear_waiting(self, tr: Train):
        tr.waiting_since = 0.0
        tr.waiting_reason = ""
        tr.giving_way_to = ""

    def _waiting_minutes(self, tr: Train) -> float:
        if tr.waiting_since <= 0:
            return 0.0
        return max(0.0, self.sim_time - tr.waiting_since)

    @staticmethod
    def _live_edge_cost(e: Edge) -> float:
        """Distance plus penalties for how full the section is and the delay
        that predicts (the weights the congestion reroute has always used)."""
        occupancy = len(e.occupied_by)
        ratio = min(2.0, occupancy / e.capacity) if e.capacity > 0 else 1.0
        predicted_delay = max(0.0, occupancy - max(0, e.capacity - 1)) * 2.0
        return e.length + 10.0 * ratio * ratio + 4.0 * predicted_delay

    def _live_best_route(self, origin: str, destination: str, avoid_freight_only: bool,
                         avoid_nodes=()) -> Optional[tuple]:
        """Lowest live-cost route, read straight off the engine's adjacency.

        Rebuilding route objects for every section on each call cost ~0.3 s on
        the national network, once per waiting train per tick."""
        avoid = set(avoid_nodes) - {origin, destination}
        best = {origin: 0.0}
        via: Dict[str, str] = {}
        heap = [(0.0, origin)]
        while heap:
            cost, node = heapq.heappop(heap)
            if cost > best.get(node, math.inf):
                continue
            if node == destination:
                path = [node]
                while path[-1] != origin:
                    path.append(via[path[-1]])
                return path[::-1], cost
            for nxt, e in self._adj_live.get(node, ()):
                if e.blocked or nxt in avoid or (avoid_freight_only and e.freight_only):
                    continue
                nc = cost + self._live_edge_cost(e)
                if nc < best.get(nxt, math.inf):
                    best[nxt] = nc
                    via[nxt] = node
                    heapq.heappush(heap, (nc, nxt))
        return None

    def _congestion_route(self, tr: Train) -> Optional[Dict]:
        """Find a genuinely lower-cost safe route using live edge occupancy."""
        frm, to = tr.current_leg()
        if not frm or not to or not tr.route:
            return None
        destination = tr.route[-1]

        avoid_freight_only = tr.type not in ("freight", "emergency")
        result = (self._live_best_route(frm, destination, avoid_freight_only, tr.route[:tr.route_idx])
                  or self._live_best_route(frm, destination, avoid_freight_only))
        if not result:
            return None
        new_route, score = result

        current_score = 0.0
        blocked_current = False
        for a, b in zip(tr.route[tr.route_idx:], tr.route[tr.route_idx + 1:]):
            e = self._find_edge(a, b)
            if not e:
                continue
            if e.blocked:
                blocked_current = True
            else:
                current_score += self._live_edge_cost(e)

        # Only divert when it materially improves the decision or the current
        # path is blocked. This prevents route oscillation.
        if new_route == tr.route[tr.route_idx:] and not blocked_current:
            return None
        if not blocked_current and current_score > 0 and score >= current_score * 0.90:
            return None

        distance = sum(e.length for e in (self._find_edge(a, b) for a, b in zip(new_route, new_route[1:])) if e)
        return {"route": new_route, "score": score, "diagnostics": {"distance": distance}, "blocked_current": blocked_current}

    def _try_auto_reroute_waiting(self, tr: Train, reason: str) -> bool:
        if not self.optimization_on or tr.manual_route or tr.manual_hold:
            return False
        waited = self._waiting_minutes(tr)
        if waited < self.WAIT_REROUTE_THRESHOLD_MIN:
            return False
        # Congestion clears over minutes, not ticks: searching again for the
        # same train on every tick only burns time on the national network.
        if self.sim_time < self._reroute_after.get(tr.id, 0.0):
            return False
        self._reroute_after[tr.id] = self.sim_time + self.REROUTE_RETRY_MIN

        result = self._congestion_route(tr)
        tr.auto_routing_attempts += 1
        if result:
            new_route = result["route"]
            # A longer way round means a later arrival: count the extra
            # running time as delay, as for detours round closed sections.
            tr.delay += max(0.0, self._path_minutes(tr, new_route) - self._path_minutes(tr, tr.route[tr.route_idx:]))
            tr.route = new_route
            tr.route_idx = 0
            tr.progress = 0.0
            tr.rerouted = True
            tr.status = "scheduled" if not tr.started else "waiting"
            self.routing_stats["route_requests"] += 1
            self.routing_stats["routes_calculated"] += 1
            self.routing_stats["safe_routes"] += 1
            self.routing_stats["successful_reroutes"] += 1
            self._log(
                f"AUTO REROUTE — {tr.service_id} waited {waited:.0f} min "
                f"({reason}); selected {self._route_text(new_route)}.",
                "reroute",
            )
            self._clear_waiting(tr)
            return True

        if waited >= 20 and tr.auto_routing_attempts == 1:
            self.routing_stats["route_requests"] += 1
            self.routing_stats["routes_calculated"] += 1
            self.routing_stats["failed_routes"] += 1
            self.routing_stats["failed_reroutes"] += 1
            self._log(
                f"ROUTE ALERT — {tr.service_id} has waited {waited:.0f} min; "
                f"no lower-cost safe alternative found ({reason}). Dispatcher action required.",
                "critical",
            )
        return False

    # ---------------- detours round closed sections ----------------
    def _route_km(self, stations) -> float:
        """Track distance along a list of stations."""
        km = 0.0
        for a, b in zip(stations, stations[1:]):
            e = self._find_edge(a, b)
            if e is not None:
                km += e.length
        return km

    def _minutes_to(self, tr: Train, idx: int) -> float:
        """Running time from where a train is to route[idx], with its stops."""
        return self._path_minutes(tr, tr.route[tr.route_idx:idx + 1], tr.progress)

    def _reopen_in(self, edge: Edge) -> Optional[float]:
        """Minutes until a closed section is expected to reopen, or None when
        that is not known: no time was given, or the time given has passed
        (closures stay until the controller reopens them)."""
        recs = [d for d in self.disasters if d.get("active") and d.get("edge_id") == edge.id]
        if not recs:
            return 0.0
        if any(d.get("clear_at") is None for d in recs):
            return None
        left = max(d["clear_at"] for d in recs) - self.sim_time
        if left > 0:
            return left
        return None if any(d.get("manual") for d in recs) else 0.0

    def _closed_since(self, edge: Edge) -> float:
        """When the section's current closure began."""
        times = [d.get("since", self.sim_time) for d in self.disasters
                 if d.get("active") and d.get("edge_id") == edge.id]
        return min(times) if times else self.sim_time

    CLOSURE_WAIT_MIN = 10.0  # at a closed section with no known reopening time: wait this long, then go round
    TURN_BACK_MIN = 15.0     # a way round that starts by turning back must save this much over one ahead

    DETOUR_RETRY_MIN = 5.0  # simulated minutes before a train waiting for a closed section weighs a detour again

    def _queue_minutes(self, tr: Train, edge: Edge, frm: str) -> float:
        """Once a closed section reopens, the trains already lined up for it go
        first: any stopped on it run off the rest of it, then those waiting at
        its ends enter one by one (from both ends of a single line; only from
        this end where each direction has its own track). Minutes until `tr`,
        entering from station `frm`, gets its turn after reopening.

        Leaving these out made a train decide to wait "until the reopening" at
        a single line with another train stuck on it, and then stand there for
        the hour that train took to crawl off the section."""
        single = edge.capacity <= 1
        tracks = 1 if single else max(1, edge.capacity // 2)
        total = 0.0
        for t in self.trains:
            if t is tr or t.status in ("available", "arrived", "completed"):
                continue
            a, b = t.current_leg()
            if not a or not b or not edge.connects(a, b) or (not single and a != frm):
                continue
            if t.progress > 0:
                km = edge.length * (1.0 - t.progress)
            elif t.waiting_reason == "blocked_ahead" and not (0 < tr.waiting_since < t.waiting_since):
                km = edge.length  # queued before tr: it waited first, or tr is not waiting yet
            else:
                continue
            if edge.auto_signal:
                km = min(km, self.BLOCK_KM)  # the next train may follow a block behind
            total += km / self._run_speed(t, edge, caution=False)
        return total / tracks

    def _settle(self, key: tuple, outcome: str):
        """Remember a wait-or-detour decision. It stands until a section closes
        or reopens, which empties the record, except a decision to wait for a
        closed section: that is weighed again every DETOUR_RETRY_MIN, since the
        queue in front of the train changes while it waits."""
        again = self.DETOUR_RETRY_MIN if outcome == "wait" else float("inf")
        self._no_detour[key] = self.sim_time + again

    def _settled(self, key: tuple) -> bool:
        return self._no_detour.get(key, float("-inf")) > self.sim_time

    def _divert_around(self, tr: Train, edge: Edge, edge_idx: int, splice_idx: int) -> str:
        """Take another route round the closed section at route[edge_idx],
        from route[splice_idx], when that pays.

        Reopening time not known (none was given, or the time given has
        passed): there is nothing to wait for, so the train takes the best
        other route at once. Reopening time known: it waits instead if that
        loses less time, counting the closure still to run and the trains
        queued for the section (_queue_minutes) against the detour's extra
        running time. The new route may start by turning back where that is
        clearly the better way (_detour_path). The extra running time counts
        as delay, since the train arrives that much later.

        Returns "diverted" when the train now runs a route that avoids the
        section; "after_reopen" when it will only get there after the section
        has reopened and the trains queued for it have gone; "wait" when
        waiting for its turn loses less time than the detour; "no_path" when
        there is no other route.

        Before the reopening time counted, every train with a closed section
        anywhere on its route was diverted at once: a train still in Kerala
        took a long detour round a 42-minute flood in Gujarat that would have
        reopened hours before it got there. Now that a closure with no known
        end does divert trains at once, they go back to their booked route if
        it reopens before they reach the detour (_restore_booked_routes)."""
        start, destination = tr.route[splice_idx], tr.route[-1]
        if start == destination:
            return "no_path"
        reopen_in = self._reopen_in(edge)
        wait = None
        if reopen_in is not None:
            wait = (reopen_in + self._queue_minutes(tr, edge, tr.route[edge_idx])
                    - self._minutes_to(tr, edge_idx))
            if wait <= 0:
                return "after_reopen"
        alt, via_freight = self._detour_path(tr, start, destination, edge.id, set(tr.route[:splice_idx]))
        if not alt or len(alt) < 2:
            return "no_path"
        extra = max(0.0, self._path_minutes(tr, alt) - self._path_minutes(tr, tr.route[splice_idx:]))
        if wait is not None and extra >= wait:
            return "wait"
        # Keep the ground already covered, and the section in progress, so
        # route_idx and progress still describe where the train is.
        booked, was_rerouted = tr.route, tr.rerouted
        tr.route = tr.route[:splice_idx] + alt
        tr.rerouted = True
        tr.delay += extra
        self._remember_detour(tr, edge, booked, splice_idx, extra, was_rerouted)
        if wait is not None:
            self.saved_log.append((self.sim_time, edge.from_id, wait - extra))
        self.routing_stats["route_requests"] += 1
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["safe_routes"] += 1
        self.routing_stats["successful_reroutes"] += 1
        back = splice_idx > 0 and alt[1] == booked[splice_idx - 1]
        how = f"turns back at {self._station_name(start)} and goes" if back else "goes"
        why = (f"{extra:.0f} min longer instead of about {wait:.0f} min waiting" if wait is not None
               else f"its reopening time is not known; {extra:.0f} min longer")
        self._log(f"AUTO REROUTE — {tr.service_id} {how} round closed {self._edge_label(edge.id)}, {why}: "
                  f"{self._route_text(tr.route)}.", "reroute")
        if via_freight:
            self._log(f"EMERGENCY DIVERSION — {tr.service_id}: no passenger line runs round "
                      f"{self._edge_label(edge.id)}; it is routed over the freight corridor as a one-off "
                      f"exception.", "warning")
        return "diverted"

    def _detour_path(self, tr: Train, start: str, destination: str, avoid_edge_id: str,
                     behind) -> Tuple[Optional[List[str]], bool]:
        """The best route round a closed section from station `start`, and
        whether it needs a freight-only corridor: on ahead where there is a
        way, or turning back (through stations already passed, `behind`)
        where that is the only way or quicker by TURN_BACK_MIN or more.
        Passenger trains keep off the freight-only corridors unless that is
        the only way round."""
        passenger = tr.type not in ("freight", "emergency")
        for keep_off in ((True, False) if passenger else (False,)):
            ahead = self._safe_path(start, destination, (avoid_edge_id,), keep_off, behind)
            anyway = self._safe_path(start, destination, (avoid_edge_id,), keep_off)
            best = ahead
            if anyway and (not ahead or (anyway != ahead and self._path_minutes(tr, anyway) + self.TURN_BACK_MIN
                                         < self._path_minutes(tr, ahead))):
                best = anyway
            if best:
                return best, passenger and not keep_off
        return None, False

    def _remember_detour(self, tr: Train, edge: Edge, booked: List[str], splice_idx: int, extra: float,
                         was_rerouted: bool):
        """Note where a detour leaves the booked route (the last station they
        share), so the train can go back to its booked route if the section
        reopens before it gets there."""
        new = tr.route
        branch = splice_idx
        while branch + 1 < len(new) and branch + 1 < len(booked) and new[branch + 1] == booked[branch + 1]:
            branch += 1
        self._detours[tr.id] = {"edge": edge.id, "booked": booked, "now": tuple(new), "branch": branch,
                                "extra": extra, "was_rerouted": was_rerouted}

    def _restore_booked_routes(self, edge: Edge):
        """A section has reopened: trains sent round it that have not yet left
        their booked route go back to it, if it is open all the way."""
        if not self._detours:
            return
        by_id = {t.id: t for t in self.trains}
        for tid, rec in list(self._detours.items()):
            if rec["edge"] != edge.id:
                continue
            del self._detours[tid]
            tr = by_id.get(tid)
            if tr is None or tuple(tr.route) != rec["now"]:
                continue  # its route has changed since
            if tr.route_idx > rec["branch"] or (tr.route_idx == rec["branch"] and tr.progress > 0):
                continue  # already on its way round
            booked = rec["booked"]
            rest = booked[tr.route_idx:]
            legs = [self._find_edge(a, b) for a, b in zip(rest, rest[1:])]
            if any(e is None or e.blocked for e in legs):
                continue  # another section on it is still closed
            tr.route = list(booked)
            tr.delay = max(0.0, tr.delay - rec["extra"])
            tr.rerouted = rec["was_rerouted"]
            self._log(f"ROUTE RESTORED — {tr.service_id} goes back to its booked route: "
                      f"{self._edge_label(edge.id)} has reopened.", "reroute")

    def _note_overdue(self):
        """A closure past the time it was expected to reopen: its reopening
        time is no longer known, so trains heading for it decide again, and
        take another route (_divert_around)."""
        due = [d for d in self.disasters
               if d.get("active") and d.get("manual") and d.get("clear_at") is not None
               and not d.get("overdue") and self.sim_time >= d["clear_at"]]
        if not due:
            return
        closures = False
        for d in due:
            d["overdue"] = True
            if d.get("incident_type") != "speed_restriction" and not d.get("shadow_of"):
                closures = True
                self._log(f"OVERDUE — {self._edge_label(d['edge_id'])} was expected to reopen by "
                          f"{fmt_clock(d['clear_at'])}; its reopening time is no longer known, so trains "
                          f"heading for it take another route.", "warning")
        if closures:
            self._no_detour.clear()
            self._proactive_route_audit()

    def _proactive_route_audit(self):
        """When a section closes, decide for every train that has it further
        along its route whether to divert now or carry on (_divert_around)."""
        if not self.optimization_on:
            return
        for tr in self.trains:
            if (tr.status in {"available", "arrived", "completed"} or tr.manual_hold
                    or tr.manual_route or tr.safety_hold):
                continue
            found = self._first_blocked_ahead(tr)
            if found is None:
                continue
            idx, edge = found
            if idx == tr.route_idx:
                continue  # on it or at its entrance: handled by the safety checks
            # A train part-way along its current section runs on to the
            # station ahead and takes any detour from there.
            splice_idx = tr.route_idx + 1 if tr.progress > 0 else tr.route_idx
            outcome = self._divert_around(tr, edge, idx, splice_idx)
            if outcome == "diverted":
                tr.waiting_since = 0.0
                tr.waiting_reason = ""
                if tr.progress <= 0:
                    tr.status = "scheduled" if not tr.started else "waiting"
            else:
                self._settle((tr.id, tr.service_id, edge.id), outcome)

    # ---------------- core tick ----------------
    def _blocked_edge_for_train(self, tr):
        """The closed section the train is on or about to enter, or None. On a
        section closed only because it shares track with a closed one, a train
        already past the shared stretch is clear of it (_clear_of_closure)."""
        frm, to = tr.current_leg()
        if not frm or not to:
            return None
        edge = self._find_edge(frm, to)
        if edge is not None and edge.blocked and not (tr.progress > 0 and self._clear_of_closure(tr, edge)):
            return edge
        return None

    def _clear_of_closure(self, tr: Train, edge: Edge) -> bool:
        """A train on a section closed only because it shares a stretch of
        track with a closed section, and already past that stretch: it runs on."""
        recs = [d for d in self.disasters if d.get("active") and d.get("edge_id") == edge.id]
        if not recs or any(not d.get("shadow_of") for d in recs):
            return False
        f0 = min(d["span"][0] for d in recs)
        f1 = max(d["span"][1] for d in recs)
        if tr.route[tr.route_idx] == edge.from_id:  # running from_id -> to_id
            return tr.progress > f1 + 0.02
        return 1.0 - tr.progress < f0 - 0.02

    # ---------------- sections drawn on the same rails ----------------
    SHARED_TRACK_M = 15.0       # drawn this close together, two sections run on the same rails
    SHARED_TRACK_MIN_KM = 0.25  # ... over at least this long a stretch

    def _line_of(self, e: Edge) -> List[List[float]]:
        if e.geometry and len(e.geometry) >= 2:
            return e.geometry
        a, b = self._station_by_id.get(e.from_id), self._station_by_id.get(e.to_id)
        return [[a.lng, a.lat], [b.lng, b.lat]] if a and b else []

    def _track_box_index(self) -> Dict[str, tuple]:
        """Bounding box of every section's drawn track, built once."""
        boxes = getattr(self, "_track_boxes", None)
        if boxes is None:
            boxes = {}
            for e in self.edges:
                line = self._line_of(e)
                if line:
                    xs = [p[0] for p in line]
                    ys = [p[1] for p in line]
                    boxes[e.id] = (min(xs), min(ys), max(xs), max(ys))
            self._track_boxes = boxes
        return boxes

    @staticmethod
    def _track_samples(line, step_km: float, lng0: float, lat0: float, kx: float, ky: float):
        """Points every step_km along a polyline, in km from (lng0, lat0),
        with the fraction of the line's length each lies at."""
        pts = [((p[0] - lng0) * kx, (p[1] - lat0) * ky) for p in line]
        segs = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
        total = sum(segs) or 1e-9
        out = [(pts[0][0], pts[0][1], 0.0)]
        run = 0.0
        for (a, b), seg in zip(zip(pts, pts[1:]), segs):
            n = max(1, int(seg / step_km))
            for k in range(1, n + 1):
                t = k / n
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, (run + seg * t) / total))
            run += seg
        return out

    def _shared_track(self, edge: Edge) -> List[tuple]:
        """Other sections drawn on the same rails as `edge` for at least
        SHARED_TRACK_MIN_KM, as (section, f0, f1): the shared stretch as
        fractions along that section from its from_id end. National network
        only; the demo networks are drawn schematically."""
        if not self._geo:
            return []
        boxes = self._track_box_index()
        line = self._line_of(edge)
        if len(line) < 2 or edge.id not in boxes:
            return []
        x0, y0, x1, y1 = boxes[edge.id]
        pad = 0.0005  # degrees, about 50 m
        lat0 = (y0 + y1) / 2
        kx, ky = 111.32 * math.cos(math.radians(lat0)), 110.57
        cell = 0.03  # km
        grid: Dict[tuple, list] = {}
        for px, py, _ in self._track_samples(line, 0.01, x0, lat0, kx, ky):
            grid.setdefault((int(px // cell), int(py // cell)), []).append((px, py))
        tol = self.SHARED_TRACK_M / 1000.0
        out = []
        for other in self.edges:
            if other is edge:
                continue
            b = boxes.get(other.id)
            if b is None or b[2] < x0 - pad or b[0] > x1 + pad or b[3] < y0 - pad or b[1] > y1 + pad:
                continue
            hits = []
            for px, py, frac in self._track_samples(self._line_of(other), 0.025, x0, lat0, kx, ky):
                cx, cy = int(px // cell), int(py // cell)
                if any((qx - px) ** 2 + (qy - py) ** 2 <= tol * tol
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1) for qx, qy in grid.get((cx + dx, cy + dy), ())):
                    hits.append(frac)
            if len(hits) * 0.025 >= self.SHARED_TRACK_MIN_KM:
                out.append((other, min(hits), max(hits)))
        return out

    def _first_blocked_ahead(self, tr):
        """(index, edge) of the first blocked section still on the train's
        route, or None.

        Looks each blocked section up in the route (list.index runs in C)
        rather than walking every train's whole route pair by pair on every
        tick, which cost about 50 ms a tick on the national network."""
        if not tr.route:
            return None
        blocked = self._blocked_edges()
        if not blocked:
            return None
        route, n = tr.route, len(tr.route)
        start = tr.route_idx
        if tr.progress > 0 and start + 1 < n:
            cur = self._find_edge(route[start], route[start + 1])
            if cur is not None and cur.blocked and self._clear_of_closure(tr, cur):
                start += 1  # past the shared stretch of the section it is on
        first = None
        for e in blocked:
            for a, b in ((e.from_id, e.to_id), (e.to_id, e.from_id)):
                i = start
                while True:
                    try:
                        i = route.index(a, i, n - 1)
                    except ValueError:
                        break
                    if route[i + 1] == b:
                        if first is None or i < first[0]:
                            first = (i, e)
                        break
                    i += 1
        return first

    def _force_safety_hold(self, tr, edge):
        """Stop a train exactly where it is on a blocked section: no movement,
        no reversing and no reroute until the section reopens."""
        tr.status = "waiting"
        tr.safety_hold = True
        tr.waiting_reason = "safety_hold"
        if tr.waiting_since <= 0:
            tr.waiting_since = self.sim_time
        key = f"{tr.id}:{edge.id}"
        if key not in self._safety_logged:
            self._safety_logged.add(key)
            self._log(f"SAFETY HOLD — {tr.service_id} stopped where it is on blocked "
                      f"{self._edge_label(edge.id)} until the section reopens.", "critical")

    def _release_safety_hold(self, tr):
        """The section under a stopped train has reopened: let it run on."""
        tr.safety_hold = False
        tr.waiting_since = 0.0
        tr.waiting_reason = ""
        if tr.progress > 0:
            tr.status = "running"  # a dispatcher hold, if any, takes effect at the next station
        elif tr.manual_hold:
            tr.status = "held"
        else:
            tr.status = "waiting" if tr.started else "scheduled"
        self._safety_logged = {k for k in self._safety_logged if not k.startswith(f"{tr.id}:")}

    def _proactive_dispatch_check(self, tr):
        """Decide what must happen before a train is allowed to move.

        Priority:
          1. Current physical edge blocked -> HARD SAFETY HOLD.
          2. Known blocked edge farther ahead -> reroute before entering it.
          3. Otherwise -> normal movement.
        """
        if tr.status in {"available", "arrived", "held"}:
            return False

        current_block = self._blocked_edge_for_train(tr)
        if current_block is not None:
            if tr.progress > 0:
                self._force_safety_hold(tr, current_block)
                return False

            # At the station before a closed section: it never enters it.
            # Reopening time known: it takes another route when that beats
            # waiting for its turn after the reopening, weighed again every
            # few minutes (_settle). Not known: it waits CLOSURE_WAIT_MIN in
            # case the section reopens soon, then takes another route,
            # turning back if that is the way (_divert_around).
            tr.status = "waiting"
            tr.waiting_reason = "blocked_ahead"
            if tr.waiting_since <= 0:
                tr.waiting_since = self.sim_time
            key = (tr.id, tr.service_id, current_block.id, "at")
            if self.optimization_on and not tr.manual_route and not tr.manual_hold and not self._settled(key):
                # Waiting for this closure: since it closed, or since the
                # train got here if later (not any wait before the closure).
                waited = self.sim_time - max(tr.waiting_since, self._closed_since(current_block))
                if self._reopen_in(current_block) is None and waited < self.CLOSURE_WAIT_MIN:
                    self._no_detour[key] = self.sim_time + (self.CLOSURE_WAIT_MIN - waited)
                    note = f"{tr.id}:wait:{current_block.id}"
                    if note not in self._ahead_logged:
                        self._ahead_logged.add(note)
                        self._log(f"WAITING — {tr.service_id} waits at {self._station_name(tr.route[tr.route_idx])} "
                                  f"up to {self.CLOSURE_WAIT_MIN:.0f} min in case closed "
                                  f"{self._edge_label(current_block.id)} reopens, then takes another route.",
                                  "warning")
                    return False
                outcome = self._divert_around(tr, current_block, tr.route_idx, tr.route_idx)
                if outcome == "diverted":
                    tr.safety_hold = False
                    tr.waiting_reason = ""
                    tr.waiting_since = 0.0
                    tr.status = "scheduled" if not tr.started else "waiting"
                    return False
                self._settle(key, outcome)
                note = f"{tr.id}:hold:{current_block.id}"
                if outcome == "no_path" and note not in self._ahead_logged:
                    self._ahead_logged.add(note)
                    self.routing_stats["route_requests"] += 1
                    self.routing_stats["routes_calculated"] += 1
                    self.routing_stats["failed_routes"] += 1
                    self.routing_stats["failed_reroutes"] += 1
                    self._log(f"ROUTE HOLD — {tr.service_id} has no other route round blocked "
                              f"{self._edge_label(current_block.id)}; it waits at "
                              f"{self._station_name(tr.route[tr.route_idx])} until the section reopens.",
                              "critical")
            return False

        # A blocked section further along the route: divert before reaching it
        # if that beats waiting for it to reopen (_divert_around).
        found = self._first_blocked_ahead(tr)
        if found is not None:
            idx, ahead = found
            key = (tr.id, tr.service_id, ahead.id)
            if self.optimization_on and not tr.manual_route and not tr.manual_hold and not self._settled(key):
                # A train part-way along its current section runs on to the
                # station ahead and takes any detour from there.
                splice_idx = tr.route_idx + 1 if tr.progress > 0 else tr.route_idx
                outcome = self._divert_around(tr, ahead, idx, splice_idx)
                if outcome == "diverted":
                    tr.safety_hold = False
                    tr.waiting_reason = ""
                    tr.waiting_since = 0.0
                    if tr.progress <= 0:
                        tr.status = "scheduled" if not tr.started else "waiting"
                    return False
                self._settle(key, outcome)

            # Carrying on: the section is not in the train's way yet. It
            # keeps running and, if the section is still closed when it gets
            # there, waits at the station before it (the current_block case
            # above). Stopping it here, perhaps hundreds of km away, is what
            # once made the whole network seize up the moment a flood hit.
            note = f"{tr.id}:{ahead.id}"
            if note not in self._ahead_logged and self.optimization_on:
                self._ahead_logged.add(note)
                why = ("there is no other route" if self._reopen_in(ahead) is None
                       else "no other route saves time")
                self._log(
                    f"NOTICE — {tr.service_id}: {self._edge_label(ahead.id)} is blocked further "
                    f"along its route and {why}; it carries on and will wait there if the "
                    f"section is still closed.",
                    "warning",
                )
            return True

        # A safety hold can only be released by infrastructure becoming safe.
        if tr.safety_hold:
            return False

        return True

    def _enforce_blocked_sections(self):
        """Physical safety sweep: every train on a blocked section stops where
        it is, and is released as soon as that section reopens, whether its
        incident ran out or a dispatcher reopened it."""
        for tr in self.trains:
            edge = self._blocked_edge_for_train(tr)
            if edge is not None and tr.progress > 0:
                self._force_safety_hold(tr, edge)
            elif tr.safety_hold:
                self._release_safety_hold(tr)

    # ---------------- kinds of train, line speeds and timetables ----------------
    def _set_line_speeds(self):
        """Line speed limits and signalling on the national network: 130 km/h
        on double lines, 100 on single lines and the freight corridors, 100
        across suburban Mumbai, and the listed stretches in SPEED_SECTIONS
        (ghats, the Delhi - Agra 160 km/h line). Mumbai's suburban lines and
        NCR's double lines have automatic signalling: trains on one track
        follow each other a block apart instead of one per section."""
        S = self._station_by_id
        for e in self.edges:
            a, b = S.get(e.from_id), S.get(e.to_id)
            e.vmax = 100.0 if (e.freight_only or e.capacity <= 1) else 130.0
            e.auto_signal = False
            if a and b and a.region == b.region == "mumbai":
                e.vmax = min(e.vmax, 100.0)
                e.auto_signal = True
            elif a and b and a.zone == b.zone == "NCR" and e.capacity >= 2:
                e.auto_signal = True
        by_ref = {s.ref: s.id for s in self.stations if s.ref}
        for a, b, kmh, _label in SPEED_SECTIONS:
            if a in by_ref and b in by_ref:
                path = self._safe_path(by_ref[a], by_ref[b], avoid_freight_only=True) or []
                for x, y in zip(path, path[1:]):
                    e = self._find_edge(x, y)
                    if e is not None:
                        e.vmax = float(kmh)

    def _prepare_train(self, tr: Train, plan: bool = True):
        """Set a train's kind of service, top speed, stops and timetable for
        its current working (national network; the demo networks keep their
        timetable speeds and stop everywhere)."""
        if self._geo:
            if tr.type == "freight":
                spec = FREIGHT_CLASS
            elif tr.type == "emergency":
                spec = RELIEF_CLASS
            else:
                name = (tr.service_id or "").upper()
                spec = next((c[1:] for c in TRAIN_CLASSES if c[0] in name), MAIL_EXPRESS_CLASS)
            label, vmax, dwell, penalty, turnaround, stops = spec
            tr.cls, tr.vmax, tr.dwell, tr.stop_penalty, tr.turnaround = label, float(vmax), dwell, penalty, turnaround
            tr.priority = CLASS_PRIORITY.get(label, tr.priority)
            tr.run_factor = CLASS_RUNNING.get(label, RUNNING_FACTOR)
            tr.speed = round(vmax * tr.run_factor / 60, 3)
            if stops == "all":
                tr.stops_all, calls = True, set()
            else:
                tr.stops_all = False
                calls = set(self._seed_calls.get(tr.id, ())) if stops != "none" else set()
                calls -= {tr.route[0], tr.route[-1]}
                # A premium train whose timetable lists only its two ends
                # still calls at the major stations on its way.
                if stops == "major" or (stops == "calls" and not calls):
                    calls |= {s for s in tr.route if s in self._major}
            calls.discard(tr.route[0])
            calls.discard(tr.route[-1])
            tr.calls = sorted(calls)
        if plan:
            self._plan_timetable(tr)

    def _run_speed(self, tr: Train, e: Edge, caution: bool = True) -> float:
        """Km per simulated minute for this train on this section: the lower of
        its top speed and the line limit, at RUNNING_FACTOR, and no more than a
        temporary speed restriction allows."""
        if tr.vmax > 0:
            kmh = min(tr.vmax, e.vmax) if e.vmax else tr.vmax
            if tr.type == "freight" and not e.freight_only:
                kmh = min(kmh, FREIGHT_LINE_KMH)
            v = kmh * (tr.run_factor or RUNNING_FACTOR) / 60
            if caution and e.caution:
                v = min(v, e.caution * 0.95 / 60)
        else:
            v = tr.speed
            if caution and e.caution:
                v *= min(1.0, e.caution / 100.0)  # demo networks have no real speeds
        return max(v, 1e-3)

    def _stops_at(self, tr: Train, station_id: str) -> bool:
        return tr.stops_all or station_id in tr.calls

    def _path_minutes(self, tr: Train, stations, from_progress: float = 0.0) -> float:
        """Unimpeded running time along a list of stations, stops included."""
        t = 0.0
        last = len(stations) - 1
        for i in range(last):
            e = self._find_edge(stations[i], stations[i + 1])
            if e is None:
                continue
            t += e.length * ((1.0 - from_progress) if i == 0 else 1.0) / self._run_speed(tr, e)
            if i + 1 < last and self._stops_at(tr, stations[i + 1]):
                t += tr.dwell + tr.stop_penalty
        return t

    def _plan_timetable(self, tr: Train, from_idx: int = 0, start: Optional[float] = None):
        """The working's timetable: departure, then arrival at each stop, at
        unimpeded running times. Lateness is measured against it."""
        route = tr.route[from_idx:]
        t = tr.dep_at if start is None else start
        sched = [[route[0], round(t, 2)]]
        for i in range(len(route) - 1):
            e = self._find_edge(route[i], route[i + 1])
            if e is not None:
                t += e.length / self._run_speed(tr, e, caution=False)
            if i + 2 == len(route):
                sched.append([route[i + 1], round(t, 2)])
            elif self._stops_at(tr, route[i + 1]):
                sched.append([route[i + 1], round(t, 2)])
                t += tr.dwell + tr.stop_penalty
        tr.sched = sched
        tr.sched_delay = tr.delay
        tr.scheduled_arrival = t

    # ---------------- core tick ----------------
    SUBSTEP_MIN = 0.5   # simulated minutes per internal step, whatever the playback speed
    BLOCK_KM = 1.2      # automatic signalling: trains on one track keep a block apart

    def step(self):
        """Advance one tick of playback: delta_min_per_tick * speed_mult
        simulated minutes, run as fixed half-minute steps.

        Each tick used to be a single step of speed_mult minutes, so the speed
        setting changed the simulation itself: at 5x every station stop lasted
        five minutes and a train could pass at most one station a tick, which
        made a Mumbai local about three times slower than at 1x. Now 1x, 2x and
        5x give the same journey times, delays and punctuality."""
        self.tick_count += 1
        total = self.delta_min_per_tick * self.speed_mult
        n = max(1, round(total / self.SUBSTEP_MIN))
        for _ in range(n):
            self._substep(total / n)

    def _substep(self, dt: float):
        # Safety is checked before anything can obtain movement authority.
        self._enforce_blocked_sections()
        self.sim_time += dt
        self._run_scheduled_incidents()
        # Incident clearance is processed before dispatch.
        self._maybe_clear_disaster()
        self._note_overdue()
        # If an incident cleared, trains may be released; if not, the sweep
        # keeps every occupied blocked section frozen.
        self._enforce_blocked_sections()
        self._tb = {t.id: t for t in self.trains}
        start = self.sim_time - dt

        pending_edges: Dict[str, List[Train]] = {}
        pending_platforms: Dict[str, List[Train]] = {}

        for tr in self.trains:
            tr.kmh = 0.0
            if tr.status == "arrived":
                if self.sim_time >= tr.turnaround_until:
                    self._finish_working(tr, tr.route[tr.route_idx])
                if tr.status == "arrived":  # still turning round, or a relief train at work
                    continue

            if tr.status == "held":
                # Time a dispatcher holds a train on its way is time it loses;
                # held before departure, only once it is due to leave.
                if tr.current_leg()[1] and (tr.started or self.sim_time >= tr.dep_at):
                    tr.delay += dt
                continue
            if tr.status in ("available", "completed"):
                continue

            if not tr.started:
                if self.sim_time >= tr.dep_at:
                    tr.started = True
                    if tr.type == "freight" and tr.quantity <= 0:
                        self._assign_freight_load(tr)
                else:
                    continue

            if tr.safety_hold:
                # Stopped where it is by an incident on its section; the time
                # is lost like any other wait.
                tr.delay += dt
                continue

            # THIS is the only entry to movement authority.
            if not self._proactive_dispatch_check(tr):
                if tr.status == "waiting" and tr.waiting_reason == "blocked_ahead":
                    tr.delay += dt
                continue

            frm, to = tr.current_leg()
            if to is None:
                tr.status = "arrived"
                continue

            edge = self._find_edge(frm, to)
            if edge is None:
                self._repair_route(tr, frm, to, dt)
                continue

            # Absolute final guard immediately before entering an edge.
            if edge.blocked:
                self._proactive_dispatch_check(tr)
                continue

            budget = dt
            if tr.progress == 0:
                if not self._try_depart(tr, frm, edge, dt, pending_edges, pending_platforms):
                    continue
                # Leave as soon as the stop is over, not at the next step.
                budget = self.sim_time - max(start, tr.dwell_until)
            else:
                if tr.safety_hold:
                    continue
                tr.status = "running"
                self._clear_waiting(tr)
            self._advance(tr, budget)

        self._resolve_contention(pending_edges, pending_platforms)

        # Final network-wide physical safety barrier.
        self._enforce_blocked_sections()
        self._prune_logs()

    # ---------------- precedence: who goes first ----------------
    PRECEDENCE_MAX_HOLD_MIN = 20.0  # longest a train is kept at one station for higher-priority trains
    PRECEDENCE_HORIZON = 10         # stations ahead of each train searched for the section in question

    @staticmethod
    def _index_pair(route, start: int, stop: int, a: str, b: str) -> Optional[int]:
        """First k in [start, stop) with route[k] == a and route[k + 1] == b."""
        k = start
        while k < stop:
            try:
                k = route.index(a, k, stop)
            except ValueError:
                return None
            if route[k + 1] == b:
                return k
            k += 1
        return None

    def _eta_to_enter(self, h: Train, j: int) -> Optional[float]:
        """Minutes until train h is ready to enter the section that starts at
        route[j]: running there, with its stops, then its stop there if any."""
        if j == h.route_idx:
            if h.progress > 0:
                return None  # already on it
            t = max(0.0, h.dwell_until - self.sim_time)
        else:
            t = self._path_minutes(h, h.route[h.route_idx:j + 1], h.progress)
            if h.progress <= 0:
                t += max(0.0, h.dwell_until - self.sim_time)
            if self._stops_at(h, h.route[j]):
                t += h.dwell + h.stop_penalty
        if not h.started:
            t += max(0.0, h.dep_at - self.sim_time)
        return t

    def _precedence_for(self, tr: Train, frm: str, edge: Edge):
        """Precedence, as a section controller gives it. A train about to leave
        station `frm` onto `edge` waits there when a higher-priority train
        would otherwise be held up behind it: following it on the same track
        where it cannot pass, or waiting at the far end of a single line to
        cross. It waits when the minutes the other train saves, weighted by
        priority (PRIORITY_WEIGHT), outweigh its own; for no more than
        PRECEDENCE_MAX_HOLD_MIN at one station; and only where the station
        has a line free for it to wait on, and another for the other train if
        that stops there too.

        Returns (train to go first, "pass" or "cross"), or None."""
        if tr.priority >= max(PRIORITY_WEIGHT) or tr.route_idx + 1 >= len(tr.route):
            return None
        single = edge.capacity <= 1
        if not single and edge.capacity // 2 > 1:
            return None  # a spare track each way: a faster train overtakes on it
        held = self._waiting_minutes(tr) if tr.waiting_reason == "precedence" else 0.0
        if held >= self.PRECEDENCE_MAX_HOLD_MIN:
            return None
        to = tr.route[tr.route_idx + 1]
        occupied = self.platform_occupancy.get(frm, set())
        spare = self._station_platforms(frm) - len(occupied) - (0 if tr.id in occupied else 1)
        if spare < 0:
            return None  # nowhere to wait off the running line
        v_t = self._run_speed(tr, edge, caution=False)
        occ_t = edge.length / v_t
        w_t = PRIORITY_WEIGHT.get(tr.priority, 1)
        best, best_gain = None, 0.0
        for h in self.trains:
            if (h is tr or h.priority <= tr.priority or h.status in ("available", "arrived", "completed", "held")
                    or h.safety_hold or h.manual_hold
                    or h.waiting_reason in ("blocked_ahead", "safety_hold", "precedence")):
                continue
            r, i = h.route, h.route_idx
            stop = min(len(r) - 1, i + self.PRECEDENCE_HORIZON)
            j = self._index_pair(r, i, stop, frm, to)
            kind = "pass"
            if j is None and single:
                j = self._index_pair(r, i, stop, to, frm)
                kind = "cross"
            if j is None:
                continue
            eta = self._eta_to_enter(h, j)
            if eta is None or eta > 45:
                continue
            v_h = self._run_speed(h, edge, caution=False)
            occ_h = edge.length / v_h
            if kind == "pass" and edge.auto_signal and not single:
                loss = occ_t + self.BLOCK_KM / v_t - (eta + occ_h)  # it would trail us a block behind
                cost = eta + self.BLOCK_KM / v_h                    # we follow it a block behind
            else:
                loss = occ_t - eta    # it would wait for us to clear the section
                cost = eta + occ_h    # we wait for it to clear the section
            if loss < 1.0 or held + cost > self.PRECEDENCE_MAX_HOLD_MIN:
                continue
            arrives_here = self._stops_at(h, frm) or (kind == "cross" and j + 2 == len(r))
            if arrives_here and spare < 1:
                continue  # it needs a platform here as well
            gain = PRIORITY_WEIGHT.get(h.priority, 1) * loss - w_t * cost
            if gain > best_gain:
                best, best_gain = (h, kind), gain
        return best

    def _give_way(self, tr: Train, found, station: str, dt: float):
        """Keep `tr` at `station` while the train found by _precedence_for goes first."""
        h, kind = found
        first = tr.waiting_reason != "precedence" or tr.giving_way_to != h.service_id
        self._set_waiting(tr, "precedence", dt)
        tr.giving_way_to = h.service_id
        tr.kmh = 0.0
        if first:
            self.routing_stats["precedence"] = self.routing_stats.get("precedence", 0) + 1
            self._log(
                f"PRECEDENCE — {tr.service_id} ({tr.cls or tr.type}) waits at {self._station_name(station)} "
                f"for {h.service_id} ({h.cls or h.type}) to {kind}.",
                "precedence",
            )

    def _try_depart(self, tr: Train, frm: str, edge: Edge, dt: float,
                    pending_edges: Dict[str, List[Train]], pending_platforms: Dict[str, List[Train]]) -> bool:
        """Checks before a train standing at a station may enter the next
        section; enters it when they pass."""
        if tr.manual_hold:
            tr.status = "held"
            return False
        if frm in JUNCTION_STATION_IDS and not self._junction_available(frm):
            self._set_waiting(tr, "route", dt)
            self._try_auto_reroute_waiting(tr, "route")
            return False
        # A train calling here needs a platform; one only passing through and
        # waiting at the signal does not.
        if (tr.route_idx == 0 or self._stops_at(tr, frm)) and tr.id not in self.platform_occupancy.get(frm, set()):
            if not self._acquire_platform(frm, tr.id):
                pending_platforms.setdefault(frm, []).append(tr)
                self._set_waiting(tr, "platform", dt)
                self._try_auto_reroute_waiting(tr, "platform")
                return False
        if self.sim_time < tr.dwell_until:
            tr.status = "dwelling"
            return False
        if not self._can_enter(tr, edge):
            pending_edges.setdefault(self._track_key(tr, edge), []).append(tr)
            self._set_waiting(tr, "congestion", dt)
            self._try_auto_reroute_waiting(tr, "congestion")
            return False
        give = self._precedence_for(tr, frm, edge)
        if give:
            self._give_way(tr, give, frm, dt)
            return False
        self._enter(tr, frm, edge)
        return True

    def _enter(self, tr: Train, frm: str, edge: Edge):
        self._release_platform(frm, tr.id)
        if tr.id not in edge.occupied_by:
            edge.occupied_by.append(tr.id)
        tr.status = "running"
        tr.progress = 1e-6
        tr.safety_hold = False
        self._clear_waiting(tr)
        self._lock_junction(frm)

    def _advance(self, tr: Train, budget: float):
        """Move a running train for `budget` minutes: along its section at the
        section's speed, behind any train ahead on the same track, straight
        through stations it does not call at, and to a stand at its next stop."""
        while budget > 1e-9:
            frm, to = tr.current_leg()
            if to is None:
                return
            edge = self._find_edge(frm, to)
            if edge is None or edge.blocked:
                return
            v = self._run_speed(tr, edge)
            tr.kmh = round(v * 60)
            reach_km = v * budget
            cap = self._follow_limit(tr, edge)
            if cap < 1.0:
                room_km = max(0.0, (cap - tr.progress) * edge.length)
                if reach_km >= room_km:
                    # Closed up behind the train ahead: run at its pace.
                    tr.progress += room_km / edge.length
                    tr.kmh = round(room_km / budget * 60)
                    return
            remaining_km = (1.0 - tr.progress) * edge.length
            if reach_km < remaining_km:
                tr.progress += reach_km / edge.length
                return
            budget -= remaining_km / v
            arrived_at = self.sim_time - budget
            if tr.id in edge.occupied_by:
                edge.occupied_by.remove(tr.id)
            tr.route_idx += 1
            tr.progress = 0.0
            station = tr.route[tr.route_idx]
            if tr.route_idx >= len(tr.route) - 1:
                self._arrive_final(tr, station, arrived_at)
                return
            if self._stops_at(tr, station) or tr.manual_hold:
                self._arrive_stop(tr, station, arrived_at)
                return
            # Passing through: straight on into the next section if it is free.
            nxt = self._find_edge(station, tr.route[tr.route_idx + 1])
            if (nxt is None or nxt.blocked or not self._can_enter(tr, nxt)
                    or (station in JUNCTION_STATION_IDS and not self._junction_available(station))):
                self._set_waiting(tr, "congestion", 0.0)  # stands at the signal
                tr.kmh = 0.0
                return
            give = self._precedence_for(tr, station, nxt)
            if give:
                # Into a loop here, to let the higher-priority train go first.
                self._acquire_platform(station, tr.id)
                self._give_way(tr, give, station, 0.0)
                return
            self._enter(tr, station, nxt)

    def _arrive_stop(self, tr: Train, station: str, at: float):
        tr.dwell_until = at + tr.dwell + tr.stop_penalty
        self._acquire_platform(station, tr.id)
        tr.status = "dwelling"
        tr.kmh = 0.0
        if tr.type == "passenger":
            self.arrivals_log.append((at, station, tr.delay - tr.sched_delay))

    def _arrive_final(self, tr: Train, station: str, at: float):
        held = self._acquire_platform(station, tr.id)
        tr.actual_arrival = at
        tr.turnaround_until = at + tr.turnaround
        tr.status = "arrived"
        tr.kmh = 0.0
        if tr.type == "passenger":
            self.arrivals_log.append((at, station, tr.delay - tr.sched_delay))
        self._log(
            f"{tr.service_id} ({tr.unit_id}) arrived at {self._station_name(station)}"
            + (" — turnaround platform secured." if held else " — platform unavailable; awaiting turnaround."),
            "arrive",
        )

    def _repair_route(self, tr: Train, frm: str, to: str, dt: float):
        """The route names two stations with no track between them, normally a
        data error: recalculate a real route to the same destination, or hold
        the train for the dispatcher if there is none."""
        if not tr.manual_route:
            alt = find_alt_path(self.edges, frm, tr.route[-1], avoid_edge_id="__none__", avoid_blocked=True,
                                avoid_freight_only=(tr.type not in ("freight", "emergency")))
            if alt and len(alt) > 1:
                tr.route = tr.route[:tr.route_idx + 1] + alt[1:]
                tr.rerouted = True
                self._log(
                    f"ROUTE REPAIR — {tr.service_id}: no track {self._station_name(frm)} → {self._station_name(to)} in the "
                    f"working timetable; recalculated via {self._route_text(alt)}.",
                    "reroute",
                )
                if tr.manual_hold:
                    tr.status = "held"  # the dispatcher's hold still stands
                return
        if tr.manual_hold:
            tr.status = "held"
            return
        self._set_waiting(tr, "invalid_route", dt)
        key = f"{tr.id}:fault:{frm}>{to}"
        if key not in self._safety_logged:  # once, not every half minute
            self._safety_logged.add(key)
            self._log(
                f"ROUTE FAULT — {tr.service_id}: no track exists between {self._station_name(frm)} and "
                f"{self._station_name(to)}, and no alternative path was found. Held for dispatcher correction.",
                "critical",
            )

    # ---------------- signalling ----------------
    def _direction_of(self, tr: Train, edge: Edge) -> bool:
        return tr.route[tr.route_idx] == edge.from_id

    def _track_key(self, tr: Train, edge: Edge) -> str:
        """Single lines are one resource for both directions; double and
        multiple lines have their own tracks each way."""
        return edge.id if edge.capacity <= 1 else f"{edge.id}|{int(self._direction_of(tr, edge))}"

    def _can_enter(self, tr: Train, edge: Edge) -> bool:
        """May the train enter this section now?

        Single line: only when no train is on it in either direction. Double
        line: a track each way (four lines: two each way), so trains the other
        way never block. Absolute block: one train per track. Automatic
        signalling: several per track, each a block behind the one ahead."""
        if tr.id in edge.occupied_by:
            return True
        fwd = self._direction_of(tr, edge)
        same, opposite = [], 0
        for tid in edge.occupied_by:
            o = self._tb.get(tid) if hasattr(self, "_tb") else None
            if o is None or o.route_idx + 1 >= len(o.route):
                continue
            if self._direction_of(o, edge) == fwd:
                same.append(o)
            else:
                opposite += 1
        if edge.capacity <= 1:
            return not same and not opposite
        tracks = max(1, edge.capacity // 2)
        if not edge.auto_signal:
            return len(same) < tracks
        if len(same) >= tracks * max(1, int(edge.length / self.BLOCK_KM)):
            return False
        if len(same) >= tracks and min(o.progress for o in same) * edge.length < self.BLOCK_KM:
            return False  # the train ahead has not cleared the first block yet
        return True

    def _follow_limit(self, tr: Train, edge: Edge) -> float:
        """How far along the section the train may go (as progress): a block
        behind the train ahead on the same track, where a direction has only
        one track and trains follow each other on it."""
        if not edge.auto_signal or edge.capacity <= 1 or edge.capacity // 2 > 1:
            return 1.0
        fwd = self._direction_of(tr, edge)
        ahead = 2.0
        for tid in edge.occupied_by:
            o = self._tb.get(tid) if hasattr(self, "_tb") else None
            if o is None or o is tr or o.route_idx + 1 >= len(o.route):
                continue
            if self._direction_of(o, edge) == fwd and o.progress > tr.progress:
                ahead = min(ahead, o.progress)
        if ahead > 1.0:
            return 1.0
        return max(tr.progress, ahead - self.BLOCK_KM / max(edge.length, 1e-6))

    def _resolve_contention(self, pending_edges: Dict[str, List[Train]], pending_platforms: Dict[str, List[Train]]):
        """Trains queued for the same track or platform: the optimizer picks
        who goes first, by priority (CLASS_PRIORITY: relief, premium, mail and
        express, locals and passenger trains, freight)."""
        resources: Dict[str, Dict] = {}
        for key, waiters in pending_edges.items():
            edge = self._edge_by_id.get(key.split("|", 1)[0])
            waiters = [t for t in waiters if not t.safety_hold]
            if edge is None or edge.blocked or not waiters or not self._can_enter(waiters[0], edge):
                continue
            resources[f"edge:{key}"] = {"capacity": 1, "requests": [
                {"id": t.id, "weight": t.priority, "duration": 1} for t in waiters]}
        for station_id, waiters in pending_platforms.items():
            remaining = self._station_platforms(station_id) - len(self.platform_occupancy.get(station_id, set()))
            waiters = [t for t in waiters if not t.safety_hold]
            if remaining > 0 and waiters:
                resources[f"platform:{station_id}"] = {"capacity": remaining, "requests": [
                    {"id": t.id, "weight": t.priority, "duration": 1} for t in waiters]}
        if not resources:
            return
        granted = resolve_network_tick(resources)
        for res_key, train_ids in granted.items():
            kind, rid = res_key.split(":", 1)
            for train_id in train_ids:
                winner = self._tb.get(train_id)
                if winner is None or winner.safety_hold:
                    continue
                if kind == "platform":
                    self._acquire_platform(rid, winner.id)
                    continue
                edge = self._edge_by_id.get(rid.split("|", 1)[0])
                frm, to = winner.current_leg()
                # A train queued for this section may have been rerouted since;
                # granting it the old one would leave a phantom occupation.
                if (edge is None or edge.blocked or winner.progress > 0 or not frm
                        or self._find_edge(frm, to) is not edge or not self._can_enter(winner, edge)
                        or winner.manual_hold or self.sim_time < winner.dwell_until
                        or not self._proactive_dispatch_check(winner)):
                    continue
                give = self._precedence_for(winner, frm, edge)
                if give:
                    self._give_way(winner, give, frm, 0.0)
                    continue
                self._enter(winner, frm, edge)

    # ---------------- scenarios and figures for the zone pages ----------------
    def _run_scheduled_incidents(self):
        if not self.scheduled_incidents:
            return
        due = [x for x in self.scheduled_incidents if self.sim_time >= x["at"]]
        if not due:
            return
        self.scheduled_incidents = [x for x in self.scheduled_incidents if x not in due]
        for x in due:
            self._log(f"SCENARIO — {x['label']}.", "critical")
            area = self._area_by_id.get(x.get("area_id", ""))
            if area is not None and x.get("edges"):
                self._disrupt_sections(area, x["edges"], x["action"], x.get("minutes"), label=x["label"])
            else:
                self.control_track(x["edge_id"], x["action"], x.get("minutes"), x.get("limit_kmh"))

    def _prune_logs(self):
        if len(self.arrivals_log) > 4000:
            cutoff = self.sim_time - 180
            self.arrivals_log = [a for a in self.arrivals_log if a[0] >= cutoff]

    def area_stats(self) -> Dict[str, Dict]:
        """For each zone and region: passenger arrivals at stops in the last
        hour, how many were on time, and the delay rerouting has saved there."""
        since = self.sim_time - 60
        out: Dict[str, Dict] = {}

        def buckets(station_id):
            s = self._station_by_id.get(station_id)
            if s is None:
                return []
            keys = [f"zone:{s.zone}"] if s.zone else []
            return keys + ([f"region:{s.region}"] if s.region else [])

        for at, station_id, late in self.arrivals_log:
            if at < since:
                continue
            for k in buckets(station_id):
                b = out.setdefault(k, {"arrivals": 0, "on_time": 0, "saved_min": 0.0})
                b["arrivals"] += 1
                b["on_time"] += late <= ON_TIME_TOLERANCE_MIN
        for _at, station_id, saved in self.saved_log:
            for k in buckets(station_id):
                b = out.setdefault(k, {"arrivals": 0, "on_time": 0, "saved_min": 0.0})
                b["saved_min"] += saved
        for b in out.values():
            b["saved_min"] = round(b["saved_min"])
        return out

    def _demo_area_sections(self, area: Dict, inc: Dict) -> List[str]:
        """The sections of a disruption area a demo puts out of use: a run of
        `count` from station `from`, or the ones starting at each station in
        `at` (all as station codes)."""
        refs = [self._station_by_id[s].ref for s in area["stations"]]
        last = len(area["edges"])
        if "from" in inc and inc["from"] in refs:
            k = refs.index(inc["from"])
            return area["edges"][k:min(last, k + max(1, int(inc.get("count", 1))))]
        return [area["edges"][refs.index(c)] for c in inc.get("at", []) if c in refs and refs.index(c) < last]

    def start_demo(self, area_type: str, area_id: str) -> Dict:
        """Reset, run the network up to a busy moment, and schedule the area's
        scripted incident (see demos.py)."""
        demo = DEMOS.get(f"{area_type}:{area_id}")
        if demo is None or not self._geo:
            return {"ok": False, "error": "There is no demo for this area."}
        inc = demo["incident"]
        if "area" in inc:
            area = self._area_by_id.get(inc["area"])
            sections = self._demo_area_sections(area, inc) if area else []
            if not sections:
                return {"ok": False, "error": "The demo's stretch of line is not on this network."}
        self.reset()
        warm = round(demo["warmup"] / self.SUBSTEP_MIN)
        for _ in range(warm):
            self._substep(self.SUBSTEP_MIN)
        at = self.sim_time + inc["after"]
        if "area" in inc:
            self.scheduled_incidents = [{"at": at, "area_id": area["id"], "edges": sections,
                                         "action": inc["action"], "minutes": inc.get("minutes"),
                                         "label": inc["label"]}]
        else:
            by_ref = {s.ref: s.id for s in self.stations if s.ref}
            a, b = (by_ref.get(c) for c in inc["between"])
            path = self._safe_path(a, b, avoid_freight_only=True) if a and b else None
            if not path or len(path) < 2:
                return {"ok": False, "error": "The demo's section is not on this network."}
            edges = [self._find_edge(x, y) for x, y in zip(path, path[1:])]
            # The section on that stretch that the most trains still have to run over.
            use: Dict[str, int] = {}
            for tr in self.trains:
                rest = tr.route[tr.route_idx:]
                pairs = {frozenset(p) for p in zip(rest, rest[1:])}
                for e in edges:
                    if frozenset((e.from_id, e.to_id)) in pairs:
                        use[e.id] = use.get(e.id, 0) + 1
            edge = max(edges, key=lambda e: use.get(e.id, 0))
            sections = [edge.id]
            self.scheduled_incidents = [{"at": at, "edge_id": edge.id, "action": inc["action"],
                                         "minutes": inc.get("minutes"), "limit_kmh": inc.get("limit_kmh"),
                                         "label": inc["label"]}]
        self.demo = {"area": {"type": area_type, "id": area_id}, "title": demo["title"], "text": demo["text"],
                     "incident": inc["label"], "incident_at": at, "edge_id": sections[0], "edge_ids": sections}
        self.speed_mult = demo.get("speed", 2)
        self.running = True
        self._log(f"DEMO — {demo['title']}. {inc['label']} at {fmt_clock(at)}.", "info")
        return {"ok": True, **self.demo}

    def _maybe_clear_disaster(self):
        """Clear any incidents whose timer has elapsed. Several may be due on
        the same tick since multiple sections can be down simultaneously.

        Defense in depth: trigger_disaster()/control_track() already refuse
        to stack a second incident on an edge that already has one active,
        so in normal operation `still_blocked_edge_ids` below will always be
        empty for a `due` edge. This check exists so that if that invariant
        is ever violated, an edge is never physically unblocked while a
        different, still-active incident record also claims it."""
        # Live closures are reopened by the controller (manual); only the
        # closure forecast's copies of the network clear them on a timer.
        due = [d for d in self.disasters
               if d.get("active") and not d.get("manual") and d.get("clear_at") is not None
               and self.sim_time >= d["clear_at"]]
        if not due:
            return
        remaining = [d for d in self.disasters if d not in due]
        self.disasters = remaining
        self._no_detour.clear()
        still_blocked_edge_ids = {d["edge_id"] for d in remaining}

        for d in due:
            edge_id = d["edge_id"]
            edge = self._find_edge(*self._edge_endpoints(edge_id))
            label = self._edge_label(edge_id)
            still_covered = edge_id in still_blocked_edge_ids

            if edge and not still_covered:
                was_restriction = d.get("incident_type") == "speed_restriction"
                edge.blocked = False
                edge.caution = 0.0
                edge.incident_type = ""
                self._restore_booked_routes(edge)
                # Trains stopped on it are released by _enforce_blocked_sections(),
                # which step() runs straight after this.
                self._ahead_logged = {k for k in self._ahead_logged if not k.endswith(f":{edge_id}")}
                self._log(f"Speed restriction on {label} lifted." if was_restriction
                          else f"Track {label} cleared. Direct service restored.", "info")
            elif edge:
                # Another still-active incident record covers this same edge;
                # keep it physically blocked and reflect the surviving
                # incident's type rather than clearing anything.
                other = next((x for x in remaining if x["edge_id"] == edge_id), None)
                if other:
                    edge.incident_type = other.get("incident_type", edge.incident_type)
                self._log(f"One incident on {label} cleared; another incident on this track remains active.", "warning")

    # ---------------- platform helpers ----------------
    def _acquire_platform(self, station_id: str, train_id: str) -> bool:
        occ = self.platform_occupancy.setdefault(station_id, set())
        if train_id in occ:
            return True
        if len(occ) >= self._station_platforms(station_id):
            return False
        occ.add(train_id)
        return True

    def _release_platform(self, station_id: str, train_id: str):
        occ = self.platform_occupancy.get(station_id)
        if occ:
            occ.discard(train_id)

    def _station_platforms(self, station_id: str) -> int:
        st = self._station_by_id.get(station_id)
        return st.platforms if st else 1

    # ---------------- helpers ----------------
    def _edge_endpoints(self, edge_id: str):
        e = self._edge_by_id.get(edge_id)
        return (e.from_id, e.to_id) if e else (None, None)

    def _station_name(self, station_id: str) -> str:
        st = self._station_by_id.get(station_id)
        return st.name if st else station_id

    def _edge_label(self, edge_id: str) -> str:
        frm, to = self._edge_endpoints(edge_id)
        if frm is None:
            return str(edge_id)
        return f"{self._station_name(frm)} ↔ {self._station_name(to)}"

    def _route_text(self, route) -> str:
        """Route for the control log: every station on short (demo) routes;
        on long national routes the two ends plus a few principal stations."""
        route = list(route or [])
        if len(route) <= 7:
            return " → ".join(self._station_name(s) for s in route)
        inner = route[1:-1]
        major = [s for s in inner if getattr(self._station_by_id.get(s), "kind", "") in ("hub", "junction")]
        pool = major if len(major) >= 3 else inner
        step = max(1, len(pool) // 4)
        picks = pool[step - 1::step][:3]
        names = [self._station_name(route[0])] + [self._station_name(s) for s in picks] + [self._station_name(route[-1])]
        return " → ".join(names) + f" ({len(route) - 1} sections)"

    def _affected_train_ids(self):
        # Active incidents are the authoritative source of blocked sections.
        # Avoid scanning the entire 100k-edge national graph for every train
        # on every websocket tick.
        if not any(d.get("incident_type") in ("flood", "track_failure") for d in self.disasters):
            return []
        # Trains on or at the entrance of a closed section, or caught on the
        # line that failed where only one line is out of use.
        return [tr.id for tr in self.trains
                if tr.status not in {"available", "arrived"} and self._blocked_edge_for_train(tr) is not None]

    def _recompute_freight_loads(self):
        """Live tonnage currently in transit on each track segment, derived
        from the freight trains physically occupying it right now. Recomputed
        each time state is sent rather than tracked incrementally, so it can
        never drift out of sync with train position/state."""
        # Build the tiny live freight lookup once. The previous implementation
        # scanned the entire train list for every edge, making a national graph
        # with tens of thousands of edges unnecessarily expensive on every
        # websocket tick. Occupancy is already tracked on each edge, so sum
        # only the trains that can actually contribute to that edge.
        freight_by_id = {
            tr.id: tr.quantity
            for tr in self.trains
            if tr.type == "freight" and tr.quantity > 0
        }
        for e in self.edges:
            e.freight_load = round(sum(
                freight_by_id.get(train_id, 0.0)
                for train_id in e.occupied_by
            ), 1)

    # ---------------- serialization ----------------
    def to_dict(self) -> Dict:
        self._recompute_freight_loads()
        total_delay = sum(t.delay for t in self.trains)
        counts = {"running": 0, "waiting": 0, "dwelling": 0, "arrived": 0, "held": 0, "scheduled": 0, "returning": 0, "available": 0, "completed": 0}
        for t in self.trains:
            key = t.status if t.started else "scheduled"
            counts[key] = counts.get(key, 0) + 1
        # Relief trains run to no timetable, so they do not count for punctuality.
        completed_count = sum(t.completed_arrivals for t in self.trains if t.type != "emergency")
        on_time_count = sum(t.on_time_arrivals for t in self.trains if t.type != "emergency")
        punctuality = round((on_time_count / completed_count) * 100, 1) if completed_count else None
        routing = dict(self.routing_stats)
        routing["blocked_tracks"] = sum(1 for e in self.edges if e.blocked)
        routing["affected_trains"] = self._affected_train_ids()
        routing["success_pct"] = round(routing["safe_routes"] * 100 / routing["route_requests"], 1) if routing["route_requests"] else None
        routing["efficiency_pct"] = routing["success_pct"]
        routing["long_waits"] = [
            {"train_id": t.id, "service_id": t.service_id,
             "wait_min": round(self._waiting_minutes(t), 1),
             "reason": t.waiting_reason}
            for t in self.trains if t.status == "waiting" and not t.safety_hold and self._waiting_minutes(t) >= self.WAIT_ALERT_THRESHOLD_MIN
        ]
        routing["critical_waits"] = [
            x for x in routing["long_waits"] if x["wait_min"] >= self.WAIT_REROUTE_THRESHOLD_MIN
        ]
        routing["completed_workings"] = sum(t.completed_services for t in self.trains)
        routing["passenger_workings"] = sum(t.completed_services for t in self.trains if t.type == "passenger")
        routing["freight_workings"] = sum(t.completed_services for t in self.trains if t.type == "freight")
        routing["emergency_missions"] = sum(t.completed_services for t in self.trains if t.type == "emergency")
        return {
            "server_id": self.server_id,
            "server_name": self.server_name,
            "server_code": self.server_code,
            "server_region": self.server_region,
            "server_icon": self.server_icon,
            "server_description": self.server_description,
            "server_ping": self.server_ping,
            "recommended_cargo": self.recommended_cargo,
            "default_disaster_edge": self.default_disaster_edge,
            "default_disaster_type": self.default_disaster_type,
            "emergency_depot_id": self.emergency_depot_id,
            "sim_time": self.sim_time, "clock": fmt_clock(self.sim_time),
            "running": self.running, "speed_mult": self.speed_mult,
            "optimization_on": self.optimization_on,
            # "disaster": kept for backward compatibility -- first active incident (or an
            # inactive placeholder). "disasters": full list, supports several at once.
            "disaster": (self.disasters[0] if self.disasters else
                         {"active": False, "clear_at": None, "edge_id": None, "incident_type": None}),
            "disasters": self.disasters,
            "total_delay": round(total_delay, 1), "on_time_pct": punctuality,
            "routing": routing,
            "counts": counts, "junction_locks": self.junction_locks,
            "junction_signal": {
                sid: (self.junction_locks.get(sid, 0) > self.sim_time) for sid in getattr(self, "junction_station_ids", JUNCTION_STATION_IDS)
            },
            "stations": [s.to_dict() for s in self.stations],
            "edges": [e.to_dict() for e in self.edges],
            # Defensive filter only -- freight now returns to "available" on
            # delivery (see _finish_working) rather than a terminal
            # "completed" status, so this should normally be a no-op. Left in
            # place in case any future code path still marks a train
            # "completed", so it can't silently reappear stuck in the list.
            "trains": [t.to_dict() for t in self.trains if t.status != "completed"],
            "service_stats": {
                "completed_workings": sum(t.completed_services for t in self.trains),
                "passenger_workings": sum(t.completed_services for t in self.trains if t.type == "passenger"),
                "freight_workings": sum(t.completed_services for t in self.trains if t.type == "freight"),
                "emergency_missions": sum(t.completed_services for t in self.trains if t.type == "emergency"),
            },
            "platform_occupancy": {sid: sorted(ids) for sid, ids in self.platform_occupancy.items()},
            "events": self.events[-40:],
        }

