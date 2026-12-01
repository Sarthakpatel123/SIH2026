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
from typing import List, Dict, Optional, Set

from .models import Station, Edge, Train
from .network import (
    STATIONS, fresh_edges, find_edge, find_alt_path,
    DISASTER_EDGE_ID, DISASTER_DURATION_MIN, START_CLOCK_MIN, fmt_clock, EMERGENCY_DEPOT_ID,
    JUNCTION_STATION_IDS, compute_junction_ids,
)
from .optimizer import resolve_network_tick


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
MIN_DWELL_TICKS = {"passenger": 1, "freight": 2, "emergency": 0}
ON_TIME_TOLERANCE_MIN = 15.0
DEFAULT_DWELL_TICKS = 1
TURNAROUND_TICKS = 6
JUNCTION_LOCK_TICKS = 2

TRAIN_SEED = [
    dict(id="P-101", type="passenger", route=["A","B","C","E","H"], speed=0.16, dep_tick=0),
    dict(id="P-102", type="passenger", route=["H","E","B","A"], speed=0.16, dep_tick=3),
    dict(id="F-201", type="freight", route=["A","D","K","E","I"], speed=0.10, dep_tick=6),
    dict(id="F-202", type="freight", route=["G","D","K","B","C","E"], speed=0.10, dep_tick=9),
    dict(id="P-103", type="passenger", route=["L","J","E","B","K"], speed=0.16, dep_tick=12),
    dict(id="F-203", type="freight", route=["C","B","K","F","J","L"], speed=0.10, dep_tick=15),
    dict(id="P-104", type="passenger", route=["D","K","B","E","J"], speed=0.16, dep_tick=18),
    dict(id="P-105", type="passenger", route=["G","F","K","B","H"], speed=0.16, dep_tick=21),
    dict(id="F-204", type="freight", route=["I","E","K","D","G"], speed=0.10, dep_tick=24),
    dict(id="P-106", type="passenger", route=["C","E","J","L"], speed=0.16, dep_tick=27),
]


from .network_catalog import get_server_spec, DEFAULT_SERVER_ID, list_servers_info

def build_seed_trains(seed_specs: Optional[List[Dict]] = None,
                       edges: Optional[List[Edge]] = None,
                       start_clock: float = START_CLOCK_MIN) -> List[Train]:
    specs = seed_specs if seed_specs is not None else TRAIN_SEED
    train_edges = edges if edges is not None else fresh_edges()
    trains = [Train(**spec) for spec in specs]
    for tr in trains:
        tr.home_terminal = tr.route[0]
    edge_lengths = {(e.from_id, e.to_id): e.length for e in train_edges}
    edge_lengths.update({(e.to_id, e.from_id): e.length for e in train_edges})
    for tr in trains:
        travel = sum(edge_lengths.get((a, b), 0) / max(tr.speed, 0.01) for a, b in zip(tr.route, tr.route[1:]))
        dwells = max(0, len(tr.route) - 2) * MIN_DWELL_TICKS.get(tr.type, DEFAULT_DWELL_TICKS)
        tr.scheduled_arrival = start_clock + tr.dep_tick + travel + dwells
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
        self.train_seed: List[Dict] = spec.train_seed
        self.trains: List[Train] = build_seed_trains(spec.train_seed, self.edges, spec.start_clock_min)
        self.junction_station_ids: Set[str] = compute_junction_ids(self.edges)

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
        self._no_detour: Set[tuple] = set()    # (train, working, section) searched in vain since the last closure change
        self._freight_cycle = self._timetabled_freight()
        self.routing_stats = {"route_requests": len(self.trains), "safe_routes": len(self.trains), "failed_routes": 0, "routes_calculated": len(self.trains), "successful_reroutes": 0, "failed_reroutes": 0, "manual_routes": 0}
        self._log(f"[{self.server_name}] Simulation initialized. {len(self.stations)} stations, {len(self.edges)} track segments, {len(self.trains)} scheduled services.", "info")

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
        self._no_detour = set()
        self._freight_cycle = self._timetabled_freight()
        self.routing_stats = {"route_requests": len(self.trains), "safe_routes": len(self.trains), "failed_routes": 0, "routes_calculated": len(self.trains), "successful_reroutes": 0, "failed_reroutes": 0, "manual_routes": 0}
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
        clone._no_detour = set(self._no_detour)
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
                           duration_min: float = DISASTER_DURATION_MIN,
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
                          duration_min: float = DISASTER_DURATION_MIN,
                          silent: bool = False,
                          incident_type: Optional[str] = None):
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
        edge.blocked = True
        edge.incident_type = incident_type
        self._no_detour.clear()
        self.disasters.append({
            "active": True,
            "clear_at": self.sim_time + duration_min,
            "edge_id": edge_id,
            "incident_type": incident_type,
        })
        if not silent:
            label = "FLOOD" if incident_type == "flood" else "TRACK FAILURE"
            self._log(f"⚠ {label} — {self._edge_label(edge_id)} is BLOCKED.", "critical")
        self._apply_blocked_edge_safety(edge)
        self._proactive_route_audit()

        depot_id = self._relief_depot(edge)
        candidates = [path for target in (edge.from_id, edge.to_id) if (path := self._safe_path(depot_id, target))]
        if not candidates:
            if not silent:
                self._log(f"No relief train can reach {self._edge_label(edge_id)} from "
                          f"{self._station_name(depot_id)} while it is blocked.", "warning")
            return {"ok": True, "edge_id": edge_id, "incident_type": incident_type, "relief_train": None}
        route = min(candidates, key=len)
        relief_prefix = "E" if not self.server_code else f"E-{self.server_code.split('-')[0]}"
        # Relief trains run a little below the network's usual passenger speed
        # (0.14 against 0.16 on the demo networks).
        relief = Train(id=f"{relief_prefix}-{300 + self._next_freight_seq}", type="emergency",
                       route=route, speed=round(0.875 * self._typical_speed("passenger"), 3),
                       dep_tick=self.tick_count)
        relief.home_terminal = depot_id
        self._next_freight_seq += 1
        self.trains.append(relief)
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["route_requests"] += 1
        self.routing_stats["safe_routes"] += 1
        if not silent:
            self._log(
                f"Relief train {relief.id} dispatched from {self._station_name(route[0])} to "
                f"{self._station_name(route[-1])}: {self._route_text(route)}.",
                "emergency",
            )
        return {"ok": True, "edge_id": edge_id, "incident_type": incident_type, "relief_train": relief.id}

    def control_track_multi(self, edge_ids: List[str], action: str, duration_min: float = 42) -> Dict:
        """Apply the same dispatcher action (block/flood/track_failure/clear)
        to several tracks in one call -- e.g. two simultaneous track failures
        entered together. Returns per-edge results plus an overall summary."""
        results = [self.control_track(eid, action, duration_min) for eid in edge_ids]
        ok = all(r.get("ok") for r in results)
        return {"ok": ok, "results": results}

    def control_track(self, edge_id: str, action: str, duration_min: float = 42) -> Dict:
        """Dispatcher infrastructure authority for the synthetic network."""
        edge = self._edge_by_id.get(edge_id)
        if edge is None:
            return {"ok": False, "error": f"Track {edge_id} not found"}
        action = action.lower().strip()
        if action in {"block", "flood", "track_failure", "failure"}:
            incident_type = "flood" if action == "flood" else "track_failure"
            if self._incident_already_active(edge_id):
                return {"ok": False, "error": f"{edge_id} already has an active incident", "edge_id": edge_id}
            edge.blocked = True
            edge.incident_type = incident_type
            self._no_detour.clear()
            self.disasters.append({"active": True, "clear_at": self.sim_time + max(1, duration_min),
                             "edge_id": edge_id, "incident_type": incident_type})
            label = "FLOOD" if incident_type == "flood" else "TRACK FAILURE"
            self._log(f"⚠ {label} — {self._edge_label(edge_id)} is BLOCKED by dispatcher command.", "critical")
            self._apply_blocked_edge_safety(edge)
            self._proactive_route_audit()
            return {"ok": True, "action": incident_type, "edge_id": edge_id}
        if action == "clear":
            edge.blocked = False
            edge.incident_type = ""
            self.disasters = [d for d in self.disasters if d.get("edge_id") != edge_id]
            self._ahead_logged = {k for k in self._ahead_logged if not k.endswith(f":{edge_id}")}
            self._no_detour.clear()
            self._log(f"TRACK CLEAR — {self._edge_label(edge_id)} returned to service.", "info")
            self._enforce_blocked_sections()  # trains stopped on it run on straight away
            return {"ok": True, "action": "clear", "edge_id": edge_id}
        return {"ok": False, "error": "Unknown track action"}

    def _forward_alt_path(self, edges, start, destination, avoid_edge_id, already_visited, train_type="passenger"):
        """Find a detour that doesn't send the train backward through ground
        it has already covered, when that's possible; otherwise fall back to
        an unrestricted search so the train is never stranded.

        train_type gates dedicated freight-only corridors under NORMAL
        operation: passenger services are not auto-routed onto them day to
        day, freight and emergency trains may use them freely. This method
        is only ever called from disaster/blocked-edge rerouting paths
        (never from ordinary congestion routing), so as an emergency
        exception a passenger train IS allowed onto a freight-only corridor
        when it is the only way around a flood/track failure -- stranding a
        passenger service indefinitely because a working track exists but
        is off-limits by policy is worse than a one-off detour onto it.
        """
        # `edges` is kept for the callers' sake; the search runs on the
        # engine's own adjacency (see _safe_path).
        avoid_freight_only = train_type not in ("freight", "emergency")
        avoid = (avoid_edge_id,)
        forward = self._safe_path(start, destination, avoid, avoid_freight_only, already_visited)
        if forward:
            return forward
        unrestricted = self._safe_path(start, destination, avoid, avoid_freight_only)
        if unrestricted or not avoid_freight_only:
            return unrestricted

        # Passenger train, no passenger-legal detour anywhere -- try again
        # allowing the freight-only corridor as an emergency exception.
        emergency = (self._safe_path(start, destination, avoid, False, already_visited)
                     or self._safe_path(start, destination, avoid, False))
        if emergency:
            self._log(
                f"EMERGENCY DIVERSION — passenger route {start} → {destination}: "
                f"no passenger-only detour exists around {avoid_edge_id}; routed "
                f"via the freight corridor as a one-off exception.",
                "warning",
            )
        return emergency

    def _apply_blocked_edge_safety(self, edge):
        """Immediately enforce a blocked section in train state.
        A train already on the section, however little of it it has run,
        stops exactly where it is until the section reopens: it neither
        advances, reverses nor jumps back to the station behind it. Trains
        waiting to enter the section are rerouted when possible.
        """
        for tr in self.trains:
            if tr.status in {"available", "arrived", "completed"}:
                continue
            frm, to = tr.current_leg()
            if not frm or not to or not edge.connects(frm, to):
                continue

            if tr.progress > 0:
                self._force_safety_hold(tr, edge)
                continue
            if tr.status == "held":
                continue

            # Waiting to enter the section: divert now if that beats waiting
            # for it to reopen, otherwise wait at the station.
            if self.optimization_on and not tr.manual_route and not tr.manual_hold:
                outcome = self._divert_around(tr, edge, tr.route_idx, tr.route_idx)
                if outcome == "diverted":
                    tr.waiting_since_tick = 0
                    tr.waiting_reason = ""
                    tr.status = "scheduled" if not tr.started else "waiting"
                    continue
                self._no_detour.add((tr.id, tr.service_id, edge.id))
                if outcome == "no_path":
                    self.routing_stats["route_requests"] += 1
                    self.routing_stats["routes_calculated"] += 1
                    self.routing_stats["failed_routes"] += 1
                    self.routing_stats["failed_reroutes"] += 1
                    self._log(
                        f"ROUTE HOLD — {tr.service_id} has no safe path around "
                        f"blocked {self._edge_label(edge.id)}.",
                        "critical",
                    )
                tr.status = "waiting"
                tr.waiting_reason = "blocked_ahead"
                if tr.waiting_since_tick <= 0:
                    tr.waiting_since_tick = self.tick_count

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
        dep_tick = self.tick_count + dep_offset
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
            reusable.dep_tick = dep_tick
            reusable.returning_home = False
            reusable.manual_route = False
            reusable.rerouted = False
            reusable.cargo = cargo
            reusable.quantity = quantity
            train_id = reusable.id
        else:
            train_id = f"F-{300 + self._next_freight_seq}"
            self._next_freight_seq += 1
            train = Train(id=train_id, type="freight", route=path, speed=self._typical_speed("freight"),
                          dep_tick=dep_tick, cargo=cargo, quantity=quantity)
            train.home_terminal = path[0]
            self.trains.append(train)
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
        tr.dep_tick = self.tick_count
        tr.status = "scheduled"
        tr.returning_home = False
        tr.manual_route = False
        tr.rerouted = False
        tr.manual_hold = False
        tr.actual_arrival = 0.0
        tr.delay = 0.0
        tr.safety_hold = False
        tr.waiting_since_tick = 0
        tr.waiting_reason = ""
        tr.auto_routing_attempts = 0
        tr.safety_hold = False
        if tr.type == "freight":
            tr.cargo = ""
            tr.quantity = 0.0
        travel = sum(e.length / max(tr.speed, 0.01)
                     for e in (self._find_edge(a, b) for a, b in zip(route, route[1:])) if e)
        dwells = max(0, len(route) - 2) * MIN_DWELL_TICKS.get(tr.type, DEFAULT_DWELL_TICKS)
        tr.scheduled_arrival = self.sim_time + travel + dwells
        # Preserve the original outward pattern for future turnarounds.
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
        tr.dep_tick = self.tick_count
        tr.status = "scheduled"
        tr.returning_home = False
        tr.manual_route = tr.manual_hold = tr.rerouted = tr.safety_hold = False
        tr.delay = 0.0
        tr.actual_arrival = 0.0
        tr.waiting_since_tick = 0
        tr.waiting_reason = ""
        tr.auto_routing_attempts = 0
        travel = sum(e.length / max(tr.speed, 0.01)
                     for e in (self._find_edge(a, b) for a, b in zip(route, route[1:])) if e)
        dwells = max(0, len(route) - 2) * MIN_DWELL_TICKS.get(tr.type, DEFAULT_DWELL_TICKS)
        tr.scheduled_arrival = self.sim_time + travel + dwells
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
                    self._log(
                        f"{tr.service_id} completed relief work; {tr.unit_id} returning to "
                        f"{self._station_name(tr.home_terminal)}.",
                        "emergency",
                    )
                    return
            tr.returning_home = False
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
        return self.junction_locks.get(station_id, 0) <= self.tick_count

    def _lock_junction(self, station_id: str):
        if station_id in JUNCTION_STATION_IDS:
            self.junction_locks[station_id] = self.tick_count + JUNCTION_LOCK_TICKS

    # ---------------- congestion-aware dispatch helpers ----------------
    WAIT_REROUTE_THRESHOLD_MIN = 10.0
    WAIT_ALERT_THRESHOLD_MIN = 5.0
    REROUTE_RETRY_TICKS = 4

    def _set_waiting(self, tr: Train, reason: str, delta: float):
        """Record real operational waiting and accumulate delay once per tick."""
        if tr.waiting_since_tick == 0 or tr.waiting_reason != reason:
            tr.waiting_since_tick = self.tick_count
            tr.waiting_reason = reason
        tr.status = "waiting"
        tr.delay += delta

    def _clear_waiting(self, tr: Train):
        tr.waiting_since_tick = 0
        tr.waiting_reason = ""

    def _waiting_minutes(self, tr: Train) -> float:
        if tr.waiting_since_tick <= 0:
            return 0.0
        return max(0.0, (self.tick_count - tr.waiting_since_tick) * self.delta_min_per_tick * self.speed_mult)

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
        if self.tick_count < self._reroute_after.get(tr.id, 0):
            return False
        self._reroute_after[tr.id] = self.tick_count + self.REROUTE_RETRY_TICKS

        result = self._congestion_route(tr)
        tr.auto_routing_attempts += 1
        if result:
            new_route = result["route"]
            # A longer way round means a later arrival: count the extra
            # running time as delay, as for detours round closed sections.
            extra_km = self._route_km(new_route) - self._route_km(tr.route[tr.route_idx:])
            tr.delay += max(0.0, extra_km / max(tr.speed, 0.01))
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
        """Rough running time from where a train is to route[idx]: the track
        distance at its speed plus its booked stop at each station between."""
        km = self._route_km(tr.route[tr.route_idx:idx + 1])
        if tr.progress > 0 and tr.route_idx + 1 < len(tr.route):
            e = self._find_edge(tr.route[tr.route_idx], tr.route[tr.route_idx + 1])
            km -= e.length * tr.progress if e else 0.0
        dwell = MIN_DWELL_TICKS.get(tr.type, DEFAULT_DWELL_TICKS) * self.delta_min_per_tick * self.speed_mult
        return max(0.0, km) / max(tr.speed, 0.01) + max(0, idx - tr.route_idx - 1) * dwell

    def _minutes_until_reopen(self, edge: Edge) -> float:
        ends = [d["clear_at"] for d in self.disasters if d.get("active") and d.get("edge_id") == edge.id]
        return max(0.0, max(ends) - self.sim_time) if ends else 0.0

    def _divert_around(self, tr: Train, edge: Edge, edge_idx: int, splice_idx: int) -> str:
        """Take a detour round the closed section at route[edge_idx], from
        route[splice_idx], if it pays.

        Returns "diverted" when the train now runs a route that avoids the
        section; "wait" when carrying on and waiting for the section to reopen
        loses less time than the detour, which includes a train that will only
        get there after it has reopened; "no_path" when there is no way round.
        The detour's extra running time counts as delay, since the train will
        arrive that much later.

        Before this, every train with a closed section anywhere on its route
        was diverted at once: a train still in Kerala took a long detour round
        a 42-minute flood in Gujarat that would have reopened hours before it
        got there, and detours cost nothing in the delay figures or in the
        closure forecast."""
        start, destination = tr.route[splice_idx], tr.route[-1]
        if start == destination:
            return "no_path"
        alt = self._forward_alt_path(self.edges, start, destination, avoid_edge_id=edge.id,
                                     already_visited=set(tr.route[:splice_idx]), train_type=tr.type)
        if not alt or len(alt) < 2:
            return "no_path"
        extra = max(0.0, (self._route_km(alt) - self._route_km(tr.route[splice_idx:])) / max(tr.speed, 0.01))
        wait = self._minutes_until_reopen(edge) - self._minutes_to(tr, edge_idx)
        if wait <= 0 or extra >= wait:
            return "wait"
        # Keep the ground already covered, and the section in progress, so
        # route_idx and progress still describe where the train is.
        tr.route = tr.route[:splice_idx] + alt
        tr.rerouted = True
        tr.delay += extra
        self.routing_stats["route_requests"] += 1
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["safe_routes"] += 1
        self.routing_stats["successful_reroutes"] += 1
        self._log(
            f"AUTO REROUTE — {tr.service_id} diverted round blocked {self._edge_label(edge.id)}, "
            f"{extra:.0f} min longer instead of about {wait:.0f} min waiting: {self._route_text(tr.route)}.",
            "reroute",
        )
        return "diverted"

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
            if self._divert_around(tr, edge, idx, splice_idx) == "diverted":
                tr.waiting_since_tick = 0
                tr.waiting_reason = ""
                if tr.progress <= 0:
                    tr.status = "scheduled" if not tr.started else "waiting"
            else:
                self._no_detour.add((tr.id, tr.service_id, edge.id))

    # ---------------- core tick ----------------
    def _blocked_edge_for_train(self, tr):
        """Return the physical blocked edge currently occupied/entered by tr."""
        frm, to = tr.current_leg()
        if not frm or not to:
            return None
        edge = self._find_edge(frm, to)
        if edge is not None and edge.blocked:
            return edge
        return None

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
        first = None
        for e in blocked:
            for a, b in ((e.from_id, e.to_id), (e.to_id, e.from_id)):
                i = tr.route_idx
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
        if tr.waiting_since_tick <= 0:
            tr.waiting_since_tick = self.tick_count
        key = f"{tr.id}:{edge.id}"
        if key not in self._safety_logged:
            self._safety_logged.add(key)
            self._log(
                f"SAFETY HOLD — {tr.service_id} stopped where it is on blocked "
                f"{self._edge_label(edge.id)} until the section reopens.",
                "critical",
            )

    def _release_safety_hold(self, tr):
        """The section under a stopped train has reopened: let it run on."""
        tr.safety_hold = False
        tr.waiting_since_tick = 0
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

            # At the entrance of a blocked section: never enter it. Divert if
            # that beats waiting for it to reopen. A decision stands until a
            # section closes or reopens, which empties _no_detour.
            key = (tr.id, tr.service_id, current_block.id)
            if self.optimization_on and not tr.manual_route and not tr.manual_hold and key not in self._no_detour:
                if self._divert_around(tr, current_block, tr.route_idx, tr.route_idx) == "diverted":
                    tr.safety_hold = False
                    tr.waiting_reason = ""
                    tr.waiting_since_tick = 0
                    tr.status = "scheduled" if not tr.started else "waiting"
                    return False
                self._no_detour.add(key)

            tr.status = "waiting"
            tr.waiting_reason = "blocked_ahead"
            if tr.waiting_since_tick <= 0:
                tr.waiting_since_tick = self.tick_count
            return False

        # A blocked section further along the route: divert before reaching it
        # if that beats waiting for it to reopen (_divert_around).
        found = self._first_blocked_ahead(tr)
        if found is not None:
            idx, ahead = found
            key = (tr.id, tr.service_id, ahead.id)
            if self.optimization_on and not tr.manual_route and not tr.manual_hold and key not in self._no_detour:
                # A train part-way along its current section runs on to the
                # station ahead and takes any detour from there.
                splice_idx = tr.route_idx + 1 if tr.progress > 0 else tr.route_idx
                if self._divert_around(tr, ahead, idx, splice_idx) == "diverted":
                    tr.safety_hold = False
                    tr.waiting_reason = ""
                    tr.waiting_since_tick = 0
                    if tr.progress <= 0:
                        tr.status = "scheduled" if not tr.started else "waiting"
                    return False
                self._no_detour.add(key)

            # Carrying on: the section is not in the train's way yet. It
            # keeps running and, if the section is still closed when it gets
            # there, waits at the station before it (the current_block case
            # above). Stopping it here, perhaps hundreds of km away, is what
            # once made the whole network seize up the moment a flood hit.
            note = f"{tr.id}:{ahead.id}"
            if note not in self._ahead_logged:
                self._ahead_logged.add(note)
                self._log(
                    f"NOTICE — {tr.service_id}: {self._edge_label(ahead.id)} is blocked further "
                    f"along its route and no detour saves time; it carries on and will wait "
                    f"there if the section is still closed.",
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

    def step(self):
        """Advance one simulation tick."""
        # Safety is checked before anything can obtain movement authority.
        self._enforce_blocked_sections()

        self.tick_count += 1
        delta = self.delta_min_per_tick * self.speed_mult
        self.sim_time += delta

        # Incident clearance is processed before dispatch for this tick.
        self._maybe_clear_disaster()

        # If the incident was cleared, trains may be released. If it remains
        # active, the sweep below keeps all occupied blocked sections frozen.
        self._enforce_blocked_sections()

        pending_edges: Dict[str, List[Train]] = {}
        pending_platforms: Dict[str, List[Train]] = {}

        for tr in self.trains:
            if tr.status == "arrived":
                if self.tick_count >= tr.turnaround_until_tick:
                    final_station = tr.route[tr.route_idx]
                    self._finish_working(tr, final_station)
                else:
                    continue

            if tr.status == "held":
                # Time a dispatcher holds a train on its way is time it loses;
                # held before departure, only once it is due to leave.
                if tr.current_leg()[1] and (tr.started or self.tick_count >= tr.dep_tick):
                    tr.delay += delta
                continue
            if tr.status in ("available", "completed"):
                continue

            if not tr.started:
                if self.tick_count >= tr.dep_tick:
                    tr.started = True
                    if tr.type == "freight" and tr.quantity <= 0:
                        self._assign_freight_load(tr)
                else:
                    continue

            if tr.safety_hold:
                # Stopped where it is by an incident on its section; the time
                # is lost like any other wait.
                tr.delay += delta
                continue

            # THIS is the only entry to movement authority.
            if not self._proactive_dispatch_check(tr):
                if tr.status == "waiting" and tr.waiting_reason == "blocked_ahead":
                    tr.delay += delta
                continue

            frm, to = tr.current_leg()
            if to is None:
                tr.status = "arrived"
                continue

            edge = self._find_edge(frm, to)
            if edge is None:
                # The route data references a track that doesn't exist --
                # normally a data bug (e.g. a hand-written seed/freight route
                # written against an old topology). Rather than silently
                # waiting forever with no path to recover, try to recalculate
                # a real route through to the same final destination; only if
                # that's genuinely impossible do we leave it flagged.
                healed = False
                if not tr.manual_route and not tr.manual_hold:
                    alt = find_alt_path(self.edges, frm, tr.route[-1], avoid_edge_id="__none__", avoid_blocked=True,
                                        avoid_freight_only=(tr.type not in ("freight", "emergency")))
                    if alt and len(alt) > 1:
                        tr.route = tr.route[:tr.route_idx + 1] + alt[1:]
                        tr.rerouted = True
                        healed = True
                        self._log(
                            f"ROUTE REPAIR — {tr.service_id}: no track {self._station_name(frm)} → {self._station_name(to)} in the "
                            f"working timetable; recalculated via {self._route_text(alt)}.",
                            "reroute",
                        )
                if not healed:
                    self._set_waiting(tr, "invalid_route", delta)
                    self._log(
                        f"ROUTE FAULT — {tr.service_id}: no track exists between "
                        f"{self._station_name(frm)} and {self._station_name(to)}, and no "
                        f"alternative path was found. Held for dispatcher correction.",
                        "critical",
                    )
                continue

            # Absolute final guard immediately before entering an edge.
            if edge.blocked:
                self._proactive_dispatch_check(tr)
                continue

            if tr.progress == 0:
                if tr.manual_hold:
                    tr.status = "held"
                    continue

                if frm in JUNCTION_STATION_IDS and not self._junction_available(frm):
                    self._set_waiting(tr, "route", delta)
                    self._try_auto_reroute_waiting(tr, "route")
                    continue

                if tr.id not in self.platform_occupancy.get(frm, set()):
                    if not self._acquire_platform(frm, tr.id):
                        pending_platforms.setdefault(frm, []).append(tr)
                        self._set_waiting(tr, "platform", delta)
                        self._try_auto_reroute_waiting(tr, "platform")
                        continue

                if self.tick_count < tr.dwell_until_tick:
                    tr.status = "dwelling"
                    continue

                if not edge.has_room(tr.id):
                    pending_edges.setdefault(edge.id, []).append(tr)
                    self._set_waiting(tr, "congestion", delta)
                    self._try_auto_reroute_waiting(tr, "congestion")
                    continue

                # Final pre-departure safety check.
                if edge.blocked:
                    self._proactive_dispatch_check(tr)
                    continue

                self._release_platform(frm, tr.id)
                if tr.id not in edge.occupied_by:
                    edge.occupied_by.append(tr.id)

                tr.status = "running"
                tr.progress = 0.001
                tr.safety_hold = False
                self._clear_waiting(tr)
                self._lock_junction(frm)

            else:
                # A train already on an edge can NEVER move without this check.
                if edge.blocked:
                    self._force_safety_hold(tr, edge)
                    continue

                if tr.safety_hold:
                    continue

                tr.status = "running"
                self._clear_waiting(tr)

                # Last movement-authority check before changing physical position.
                if not self._proactive_dispatch_check(tr):
                    continue

                if edge.blocked:
                    self._force_safety_hold(tr, edge)
                    continue

                tr.progress += (tr.speed * delta) / edge.length

                if tr.progress >= 1:
                    if tr.id in edge.occupied_by:
                        edge.occupied_by.remove(tr.id)

                    tr.route_idx += 1
                    tr.progress = 0

                    if tr.route_idx >= len(tr.route) - 1:
                        final_station = tr.route[tr.route_idx]
                        held = self._acquire_platform(final_station, tr.id)
                        tr.actual_arrival = self.sim_time
                        tr.turnaround_until_tick = self.tick_count + TURNAROUND_TICKS
                        tr.status = "arrived"
                        self._log(
                            f"{tr.service_id} ({tr.unit_id}) arrived at "
                            f"{self._station_name(final_station)}"
                            + (" — turnaround platform secured." if held
                               else " — platform unavailable; awaiting turnaround."),
                            "arrive",
                        )
                    else:
                        tr.dwell_until_tick = (
                            self.tick_count +
                            MIN_DWELL_TICKS.get(tr.type, DEFAULT_DWELL_TICKS)
                        )
                        next_station = tr.route[tr.route_idx]
                        self._acquire_platform(next_station, tr.id)
                        tr.status = "dwelling"

        # Resource resolution happens only for trains that survived the safety gate.
        # resolve_network_tick() requires {resource_key: {"capacity": int, "requests": [...]}} --
        # build that shape, not a flat list of tuples.
        resources: Dict[str, Dict] = {}
        for edge_id, waiters in pending_edges.items():
            edge = self._edge_by_id.get(edge_id)
            if edge is None or edge.blocked:
                continue
            remaining = edge.capacity - len(edge.occupied_by)
            if remaining <= 0:
                continue
            requests = [{"id": tr.id, "weight": tr.priority, "duration": 1}
                        for tr in waiters if not tr.safety_hold]
            if requests:
                resources[f"edge:{edge_id}"] = {"capacity": remaining, "requests": requests}

        for station_id, waiters in pending_platforms.items():
            remaining = self._station_platforms(station_id) - len(
                self.platform_occupancy.get(station_id, set())
            )
            if remaining <= 0:
                continue
            requests = [{"id": tr.id, "weight": tr.priority, "duration": 1}
                        for tr in waiters if not tr.safety_hold]
            if requests:
                resources[f"platform:{station_id}"] = {"capacity": remaining, "requests": requests}

        if resources:
            granted = resolve_network_tick(resources)
            for res_key, train_ids in granted.items():
                resource_type, resource_id = res_key.split(":", 1)
                for train_id in train_ids:
                    winner = next((t for t in self.trains if t.id == train_id), None)
                    if winner is None or winner.safety_hold:
                        continue

                    if resource_type == "edge":
                        edge = self._edge_by_id.get(resource_id)
                        if edge is None or edge.blocked:
                            continue
                        if not edge.has_room(winner.id):
                            continue
                        # A train queued for this section may have been rerouted
                        # in the same tick. Granting it the old section would let
                        # it run its new route while still holding this one, a
                        # phantom occupation that is never released.
                        frm, to = winner.current_leg()
                        if winner.progress > 0 or not frm or self._find_edge(frm, to) is not edge:
                            continue
                        # Final safety gate before resource grant.
                        if not self._proactive_dispatch_check(winner):
                            continue
                        self._release_platform(winner.route[winner.route_idx], winner.id)
                        if winner.id not in edge.occupied_by:
                            edge.occupied_by.append(winner.id)
                        winner.status = "running"
                        winner.progress = max(winner.progress, 0.001)
                        winner.safety_hold = False
                        self._clear_waiting(winner)
                        self._lock_junction(winner.route[winner.route_idx])
                    else:
                        self._acquire_platform(resource_id, winner.id)

        # Final network-wide physical safety barrier.
        self._enforce_blocked_sections()

    def _maybe_clear_disaster(self):
        """Clear any incidents whose timer has elapsed. Several may be due on
        the same tick since multiple sections can be down simultaneously.

        Defense in depth: trigger_disaster()/control_track() already refuse
        to stack a second incident on an edge that already has one active,
        so in normal operation `still_blocked_edge_ids` below will always be
        empty for a `due` edge. This check exists so that if that invariant
        is ever violated, an edge is never physically unblocked while a
        different, still-active incident record also claims it."""
        due = [d for d in self.disasters if d.get("active") and self.sim_time >= d.get("clear_at", 0)]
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
                edge.blocked = False
                edge.incident_type = ""
                # Trains stopped on it are released by _enforce_blocked_sections(),
                # which step() runs straight after this.
                self._ahead_logged = {k for k in self._ahead_logged if not k.endswith(f":{edge_id}")}
                self._log(f"Track {label} cleared. Direct service restored.", "info")
            elif edge:
                # Another still-active incident record covers this same edge;
                # keep it physically blocked and reflect the surviving
                # incident's type rather than clearing anything.
                other = next((x for x in remaining if x["edge_id"] == edge_id), None)
                if other:
                    edge.incident_type = other.get("incident_type", edge.incident_type)
                self._log(f"One incident on {label} cleared; another incident on this track remains active.", "warning")

    # ---------------- platform helpers ----------------
    def _dwell_ticks(self, train_type: str) -> int:
        return MIN_DWELL_TICKS.get(train_type, DEFAULT_DWELL_TICKS)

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
        blocked_pairs = set()
        for incident in self.disasters:
            edge = self._edge_by_id.get(incident.get("edge_id"))
            if edge is not None:
                blocked_pairs.add(frozenset((edge.from_id, edge.to_id)))
        if not blocked_pairs:
            return []
        ids = []
        for tr in self.trains:
            if tr.status in {"available", "arrived"}:
                continue
            frm, to = tr.current_leg()
            if frm and to and frozenset((frm, to)) in blocked_pairs:
                ids.append(tr.id)
        return ids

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
        completed_count = sum(t.completed_arrivals for t in self.trains)
        on_time_count = sum(t.on_time_arrivals for t in self.trains)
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
                sid: (self.junction_locks.get(sid, 0) > self.tick_count) for sid in getattr(self, "junction_station_ids", JUNCTION_STATION_IDS)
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

