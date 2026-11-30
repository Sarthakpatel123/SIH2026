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
    STATIONS, fresh_edges, find_edge, find_alt_path, find_path_avoiding_edges,
    DISASTER_EDGE_ID, DISASTER_DURATION_MIN, START_CLOCK_MIN, fmt_clock, EMERGENCY_DEPOT_ID,
    JUNCTION_STATION_IDS, compute_junction_ids,
)
from .optimizer import resolve_network_tick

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

        depot_id = self.emergency_depot_id
        candidates = [
            path for target in (edge.from_id, edge.to_id)
            if (path := find_alt_path(self.edges, depot_id, target,
                                      avoid_edge_id=edge.id, avoid_blocked=True))
        ]
        route = min(candidates, key=len) if candidates else [depot_id, edge.to_id]
        relief_prefix = "E" if not self.server_code else f"E-{self.server_code.split('-')[0]}"
        relief = Train(id=f"{relief_prefix}-{300 + self._next_freight_seq}", type="emergency",
                       route=route, speed=0.14, dep_tick=self.tick_count)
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
            self._log(f"TRACK CLEAR — {self._edge_label(edge_id)} returned to service.", "info")
            return {"ok": True, "action": "clear", "edge_id": edge_id}
        return {"ok": False, "error": "Unknown track action"}

    def _is_train_on_blocked_edge(self, tr):
        """Authoritative physical-safety test for a train."""
        frm, to = tr.current_leg()
        if not frm or not to:
            return None
        for edge in self.edges:
            if edge.blocked and edge.connects(frm, to) and tr.progress > 0.001:
                return edge
        return None

    def _safety_gate(self, tr):
        """Absolute movement gate. Return False when the train may not move."""
        edge = self._is_train_on_blocked_edge(tr)
        if edge is None:
            return True

        tr.safety_hold = True
        tr.status = "waiting"
        tr.waiting_reason = "safety_hold"
        if tr.waiting_since_tick <= 0:
            tr.waiting_since_tick = self.tick_count
        # Safety holds are not operational delay.
        return False

    def _enforce_blocked_sections(self):
        """Apply the absolute safety rule to every train before and after dispatch."""
        if not hasattr(self, "_safety_logged"):
            self._safety_logged = set()

        for tr in self.trains:
            blocked = self._is_train_on_blocked_edge(tr)
            if blocked is not None:
                tr.safety_hold = True
                tr.status = "waiting"
                tr.waiting_reason = "safety_hold"
                if tr.waiting_since_tick <= 0:
                    tr.waiting_since_tick = self.tick_count
                key=f"{tr.id}:{blocked.id}"
                if key not in self._safety_logged:
                    self._safety_logged.add(key)
                    self._log(
                        f"SAFETY HOLD — {tr.service_id} frozen on "
                        f"{self._edge_label(blocked.id)}. Movement authority = 0.",
                        "critical",
                    )
            elif tr.safety_hold:
                # Do not release a hold merely because the train's current leg
                # changed; only the infrastructure clear operation may release it.
                continue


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
        avoid_freight_only = train_type not in ("freight", "emergency")
        forward = find_alt_path(
            edges, start, destination,
            avoid_edge_id=avoid_edge_id, avoid_blocked=True,
            avoid_node_ids=already_visited, avoid_freight_only=avoid_freight_only,
        )
        if forward:
            return forward
        unrestricted = find_alt_path(
            edges, start, destination,
            avoid_edge_id=avoid_edge_id, avoid_blocked=True,
            avoid_freight_only=avoid_freight_only,
        )
        if unrestricted or not avoid_freight_only:
            return unrestricted

        # Passenger train, no passenger-legal detour anywhere -- try again
        # allowing the freight-only corridor as an emergency exception.
        emergency = find_alt_path(
            edges, start, destination,
            avoid_edge_id=avoid_edge_id, avoid_blocked=True,
            avoid_node_ids=already_visited, avoid_freight_only=False,
        )
        if not emergency:
            emergency = find_alt_path(
                edges, start, destination,
                avoid_edge_id=avoid_edge_id, avoid_blocked=True,
                avoid_freight_only=False,
            )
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
        Trains waiting before the section are rerouted when possible.
        Trains already inside the section are halted in place; they never
        continue moving while the section is blocked.
        """
        for tr in self.trains:
            if tr.status in {"available", "arrived", "held"}:
                continue
            frm, to = tr.current_leg()
            if not frm or not to or not edge.connects(frm, to):
                continue

            # Train is already physically on the blocked section.
            # This is a HARD SAFETY HOLD: it must neither advance nor reverse,
            # and safety waiting is explicitly excluded from delay accrual.
            if tr.progress > 0.001:
                tr.status = "waiting"
                tr.safety_hold = True
                tr.waiting_reason = "safety_hold"
                if tr.waiting_since_tick <= 0:
                    tr.waiting_since_tick = self.tick_count
                self._log(
                    f"SAFETY STOP — {tr.service_id} halted in place on blocked "
                    f"{self._edge_label(edge.id)}. No movement or delay accrual until clearance.",
                    "critical",
                )
                continue

            # Train has not entered the blocked section: find an alternative
            # route immediately rather than waiting for the 10-minute threshold.
            if self.optimization_on and not tr.manual_route and not tr.manual_hold:
                alt = self._forward_alt_path(
                    self.edges, frm, tr.route[-1],
                    avoid_edge_id=edge.id,
                    already_visited=set(tr.route[:tr.route_idx]),
                    train_type=tr.type,
                )
                if alt and len(alt) > 1:
                    tr.route = tr.route[:tr.route_idx + 1] + alt[1:]
                    tr.rerouted = True
                    tr.waiting_since_tick = 0
                    tr.waiting_reason = ""
                    tr.status = "scheduled" if not tr.started else "waiting"
                    self.routing_stats["route_requests"] += 1
                    self.routing_stats["routes_calculated"] += 1
                    self.routing_stats["safe_routes"] += 1
                    self.routing_stats["successful_reroutes"] += 1
                    self._log(
                        f"AUTO REROUTE — {tr.service_id} diverted before "
                        f"{self._edge_label(edge.id)}: {self._route_text(tr.route)}.",
                        "reroute",
                    )
                else:
                    tr.status = "waiting"
                    tr.waiting_reason = "blocked"
                    tr.waiting_since_tick = self.tick_count
                    self.routing_stats["route_requests"] += 1
                    self.routing_stats["routes_calculated"] += 1
                    self.routing_stats["failed_routes"] += 1
                    self.routing_stats["failed_reroutes"] += 1
                    self._log(
                        f"ROUTE HOLD — {tr.service_id} has no safe path around "
                        f"blocked {self._edge_label(edge.id)}.",
                        "critical",
                    )

    def _reroute_affected_trains(self, edge):
        """Immediately re-route trains that have not entered the blocked section."""
        for tr in self.trains:
            if tr.status in {"available", "arrived"} or tr.manual_hold or tr.progress > 0.01:
                continue
            frm, to = tr.current_leg()
            if not frm or not to or not edge.connects(frm, to):
                continue
            if not self.optimization_on:
                continue
            alt = self._forward_alt_path(
                self.edges, frm, tr.route[-1], avoid_edge_id=edge.id,
                already_visited=set(tr.route[:tr.route_idx]),
                train_type=tr.type,
            )
            if alt and len(alt) > 1:
                tr.route = tr.route[:tr.route_idx + 1] + alt[1:]
                tr.rerouted = True
                self.routing_stats["route_requests"] += 1
                self.routing_stats["routes_calculated"] += 1
                self.routing_stats["safe_routes"] += 1
                self.routing_stats["successful_reroutes"] += 1
                self._log(f"AUTO REROUTE — {tr.service_id} diverted around {self._edge_label(edge.id)}: {self._route_text(tr.route)}.", "reroute")
            else:
                self.routing_stats["route_requests"] += 1
                self.routing_stats["routes_calculated"] += 1
                self.routing_stats["failed_routes"] += 1
                self.routing_stats["failed_reroutes"] += 1
                self._log(f"ROUTE FAILURE — {tr.service_id} has no safe path around {self._edge_label(edge.id)}.", "critical")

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
        path = find_alt_path(self.edges, origin, destination, avoid_edge_id="__none__", avoid_blocked=True)
        if not path:
            raise ValueError(f"No safe route from {origin} to {destination}")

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
                    alt = find_path_avoiding_edges(
                        self.edges, origin, destination,
                        avoid_edge_ids=used_edge_ids, avoid_blocked=True,
                    )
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
            train = Train(id=train_id, type="freight", route=path, speed=0.10, dep_tick=dep_tick,
                          cargo=cargo, quantity=quantity)
            train.home_terminal = path[0]
            self.trains.append(train)
        self.routing_stats["routes_calculated"] += 1
        self.routing_stats["route_requests"] += 1
        self.routing_stats["safe_routes"] += 1
        return train_id

    def change_train_route(self, train_id: str, destination: str, via: Optional[List[str]] = None) -> Dict:
        """Manual dispatcher route authority. Route changes are only accepted at a station,
        never while a train is physically mid-section. The requested path is validated against
        the current fictional network and blocked tracks are rejected."""
        tr = next((t for t in self.trains if t.id == train_id), None)
        if tr is None:
            return {"ok": False, "error": "Train not found"}
        if destination not in {st.id for st in self.stations}:
            return {"ok": False, "error": "Unknown destination"}
        if tr.progress > 0.01:
            return {"ok": False, "error": "Train is mid-section; route changes are accepted at the next station"}
        current = tr.route[tr.route_idx]
        via = via or []
        waypoints = [current] + [v for v in via if v != current] + [destination]
        # Validate every waypoint and choose shortest safe paths between them.
        full = [waypoints[0]]
        for a,b in zip(waypoints, waypoints[1:]):
            if a not in {st.id for st in self.stations} or b not in {st.id for st in self.stations}:
                return {"ok": False, "error": "Invalid waypoint"}
            segment = find_alt_path(self.edges, a, b, avoid_edge_id="__none__", avoid_blocked=True,
                                    avoid_freight_only=(tr.type not in ("freight", "emergency")))
            if not segment:
                return {"ok": False, "error": f"No safe route from {a} to {b}"}
            full.extend(segment[1:])
        tr.route = full
        tr.base_route = list(full)
        tr.route_idx = 0
        tr.progress = 0.0
        tr.rerouted = False
        tr.manual_route = True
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
        tr = next((t for t in self.trains if t.id == train_id), None)
        if tr is None:
            return False
        tr.manual_hold = hold
        if hold:
            tr.status = "held"
            self._log(f"DISPATCHER HOLD — {tr.id} held from movement.", "critical")
        elif tr.status == "held":
            tr.status = "waiting" if tr.started else "scheduled"
            self._log(f"DISPATCHER RELEASE — {tr.id} cleared to proceed.", "info")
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

    def _proactive_route_audit(self):
        """Proactively protect trains from already-known blocked sections.

        If a train's remaining route contains a flooded/failed/blocked edge,
        reroute it before it reaches that edge. Distance is secondary to
        safety: any route containing a blocked section is invalid.
        """
        if not self.optimization_on:
            return

        for tr in self.trains:
            if tr.status in {"available", "arrived"} or tr.manual_hold or tr.safety_hold:
                continue

            # Manual route authority is respected, but a route that enters a
            # known blocked section cannot be allowed to proceed.
            remaining = tr.route[tr.route_idx:] if tr.route else []
            if len(remaining) < 2:
                continue

            blocked_ahead = None
            for a, b in zip(remaining, remaining[1:]):
                edge = self._find_edge(a, b)
                if edge and edge.blocked:
                    blocked_ahead = edge
                    break

            if blocked_ahead is None:
                continue

            # A train already mid-way across its current leg (progress > 0)
            # has physically left tr.route[tr.route_idx] behind and cannot be
            # reversed onto it. Since blocked_ahead is by definition further
            # along than the current leg (that leg would have tripped the
            # hard safety-hold checks first), the train may safely continue
            # to the station it is already travelling toward and only needs
            # a new plan from there onward.
            splice_idx = tr.route_idx + 1 if tr.progress > 0 else tr.route_idx
            current = tr.route[splice_idx]
            destination = tr.route[-1]
            if not current or not destination or current == destination:
                continue

            # Find an alternative that excludes every currently blocked edge.
            alt = self._forward_alt_path(
                self.edges, current, destination,
                avoid_edge_id=blocked_ahead.id,
                already_visited=set(tr.route[:splice_idx]),
                train_type=tr.type,
            )

            if alt and len(alt) > 1 and alt != tr.route[splice_idx:]:
                # Keep everything already traveled (including the leg in
                # progress) intact; only replace the plan beyond it.
                # route_idx / progress are deliberately left untouched so the
                # train's physical position never jumps.
                tr.route = tr.route[:splice_idx] + alt
                tr.rerouted = True
                tr.waiting_since_tick = 0
                tr.waiting_reason = ""
                tr.status = "scheduled" if not tr.started else "running"
                self.routing_stats["route_requests"] += 1
                self.routing_stats["routes_calculated"] += 1
                self.routing_stats["safe_routes"] += 1
                self.routing_stats["successful_reroutes"] += 1
                self._log(
                    f"PROACTIVE REROUTE — {tr.service_id}: known blocked "
                    f"{self._edge_label(blocked_ahead.id)} ahead. Safe route selected: "
                    f"{self._route_text(tr.route)}.",
                    "reroute",
                )
            else:
                # No safe alternative yet, but the block is further down the
                # route than the train's current leg -- it is not in danger
                # right now, so leave it running. _proactive_dispatch_check
                # holds it at the last safe platform once it actually
                # reaches the blocked leg. (See the matching note there for
                # why this must not freeze the train immediately.)
                self._log(
                    f"NOTICE — {tr.service_id}: blocked {blocked_ahead.id} is "
                    f"ahead with no detour yet. Continuing toward last safe platform.",
                    "warning",
                )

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

    def _blocked_edge_ahead(self, tr):
        """Return the first blocked edge still present in the train's route."""
        if not tr.route:
            return None
        remaining = tr.route[tr.route_idx:]
        for a, b in zip(remaining, remaining[1:]):
            edge = self._find_edge(a, b)
            if edge is not None and edge.blocked:
                return edge
        return None

    def _force_safety_hold(self, tr, edge):
        """Absolute physical safety state. No movement, reverse, reroute or delay."""
        tr.status = "waiting"
        tr.safety_hold = True
        tr.waiting_reason = "safety_hold"
        if tr.waiting_since_tick <= 0:
            tr.waiting_since_tick = self.tick_count
        if not hasattr(self, "_safety_logged"):
            self._safety_logged = set()
        key = f"{tr.id}:{edge.id}"
        if key not in self._safety_logged:
            self._safety_logged.add(key)
            self._log(
                f"SAFETY HOLD — {tr.service_id} stopped at its exact position "
                f"on blocked {self._edge_label(edge.id)}. Movement authority = 0.",
                "critical",
            )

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
            if tr.progress > 0.001:
                self._force_safety_hold(tr, current_block)
                return False

            # At the entrance of a blocked section: never enter it.
            if self.optimization_on and not tr.manual_route and not tr.manual_hold:
                destination = tr.route[-1] if tr.route else None
                frm, _ = tr.current_leg()
                alt = self._forward_alt_path(
                    self.edges, frm, destination,
                    avoid_edge_id=current_block.id,
                    already_visited=set(tr.route[:tr.route_idx]),
                    train_type=tr.type,
                ) if frm and destination else None

                if alt and len(alt) > 1:
                    tr.route = tr.route[:tr.route_idx] + alt
                    # route_idx stays put: alt[0] == frm == tr.route[route_idx],
                    # unchanged, so the index is still correct. progress is 0
                    # here anyway (we're at the entrance of the blocked leg).
                    tr.progress = 0.0
                    tr.rerouted = True
                    tr.safety_hold = False
                    tr.waiting_reason = ""
                    tr.waiting_since_tick = 0
                    tr.status = "scheduled" if not tr.started else "waiting"
                    self.routing_stats["route_requests"] += 1
                    self.routing_stats["routes_calculated"] += 1
                    self.routing_stats["safe_routes"] += 1
                    self.routing_stats["successful_reroutes"] += 1
                    self._log(
                        f"PROACTIVE REROUTE — {tr.service_id}: blocked "
                        f"{self._edge_label(current_block.id)} detected at departure. Safe route: "
                        f"{self._route_text(tr.route)}.",
                        "reroute",
                    )
                    return False

            tr.status = "waiting"
            tr.waiting_reason = "blocked_ahead"
            if tr.waiting_since_tick <= 0:
                tr.waiting_since_tick = self.tick_count
            return False

        # If any known blocked section is farther ahead, reroute BEFORE the train
        # reaches it. This is unconditional for automatic routing; a longer safe
        # path is preferred over any path containing a blocked edge.
        ahead = self._blocked_edge_ahead(tr)
        if ahead is not None:
            if self.optimization_on and not tr.manual_route and not tr.manual_hold:
                destination = tr.route[-1]
                # Same rule as _proactive_route_audit: a train mid-way across
                # its current leg (progress > 0) has already left
                # tr.route[tr.route_idx] behind and cannot be snapped back to
                # it. `ahead` is guaranteed to be beyond the current leg (the
                # current-edge case is handled by current_block above), so
                # the train may safely keep moving to the station it's
                # already heading toward; only the plan past that changes.
                splice_idx = tr.route_idx + 1 if tr.progress > 0 else tr.route_idx
                current = tr.route[splice_idx]
                if current == destination:
                    alt = None
                else:
                    alt = self._forward_alt_path(
                        self.edges, current, destination,
                        avoid_edge_id=ahead.id,
                        already_visited=set(tr.route[:splice_idx]),
                        train_type=tr.type,
                    )
                if alt and len(alt) > 1 and alt != tr.route[splice_idx:]:
                    # Preserve the already-traveled prefix (and the leg in
                    # progress) untouched; route_idx / progress are NOT
                    # reset, so the train's physical position never jumps
                    # backward.
                    tr.route = tr.route[:splice_idx] + alt
                    tr.rerouted = True
                    tr.safety_hold = False
                    tr.waiting_reason = ""
                    tr.waiting_since_tick = 0
                    if tr.progress <= 0:
                        # Train hasn't left this station yet -- same
                        # scheduling semantics as before.
                        tr.status = "scheduled" if not tr.started else "waiting"
                    # else: leave status alone; the train is mid-leg and
                    # step() will correctly keep advancing it as "running".
                    self.routing_stats["route_requests"] += 1
                    self.routing_stats["routes_calculated"] += 1
                    self.routing_stats["safe_routes"] += 1
                    self.routing_stats["successful_reroutes"] += 1
                    self._log(
                        f"PROACTIVE REROUTE — {tr.service_id}: {self._edge_label(ahead.id)} is "
                        f"blocked ahead. Safe route: {self._route_text(tr.route)}.",
                        "reroute",
                    )
                    return False

            # No safe alternative exists yet, but the block is still further
            # down the route than the leg the train is currently on -- it is
            # not in any danger right now. Let it keep running normally; it
            # will be caught by the `current_block` check above (and held at
            # the last safe platform) once it actually reaches the blocked
            # leg. Freezing it here, potentially stations away, is what
            # produced the "whole network stops the instant a flood hits"
            # symptom -- most passenger routes on a single-trunk map cross
            # the incident somewhere, so all of them would seize up at once
            # regardless of how far they were from it.
            if not hasattr(self, "_ahead_logged"):
                self._ahead_logged = set()
            key = f"{tr.id}:{ahead.id}"
            if key not in self._ahead_logged:
                self._ahead_logged.add(key)
                self._log(
                    f"NOTICE — {tr.service_id}: {ahead.id} is blocked further "
                    f"along its route with no detour available yet. Continuing "
                    f"toward it; will hold at the last safe platform.",
                    "warning",
                )
            return True

        # A safety hold can only be released by infrastructure becoming safe.
        if tr.safety_hold:
            return False

        return True

    def _enforce_blocked_sections(self):
        """Final physical safety sweep: every train on every blocked edge is frozen."""
        for tr in self.trains:
            edge = self._blocked_edge_for_train(tr)
            if edge is not None and tr.progress > 0.001:
                self._force_safety_hold(tr, edge)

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

            if tr.status in ("available", "held", "completed"):
                continue

            if not tr.started:
                if self.tick_count >= tr.dep_tick:
                    tr.started = True
                    if tr.type == "freight" and tr.quantity <= 0:
                        self._assign_freight_load(tr)
                else:
                    continue

            # THIS is the only entry to movement authority.
            if not self._proactive_dispatch_check(tr):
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
        still_blocked_edge_ids = {d["edge_id"] for d in remaining}

        for d in due:
            edge_id = d["edge_id"]
            edge = self._find_edge(*self._edge_endpoints(edge_id))
            label = self._edge_label(edge_id)
            still_covered = edge_id in still_blocked_edge_ids

            if edge and not still_covered:
                edge.blocked = False
                edge.incident_type = ""
                for tr in self.trains:
                    frm, to = tr.current_leg()
                    if tr.safety_hold and frm and to and edge.connects(frm, to):
                        tr.safety_hold = False
                        tr.status = "running" if tr.progress > 0.001 else ("scheduled" if not tr.started else "waiting")
                        tr.waiting_since_tick = 0
                        tr.waiting_reason = ""
                self._log(f"Track {label} cleared. Direct service restored.", "info")
            elif edge:
                # Another still-active incident record covers this same edge;
                # keep it physically blocked and reflect the surviving
                # incident's type rather than clearing anything.
                other = next((x for x in remaining if x["edge_id"] == edge_id), None)
                if other:
                    edge.incident_type = other.get("incident_type", edge.incident_type)
                self._log(f"One incident on {label} cleared; another incident on this track remains active.", "warning")

        if hasattr(self, "_safety_logged"):
            self._safety_logged.clear()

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

