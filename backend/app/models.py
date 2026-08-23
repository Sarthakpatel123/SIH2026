"""
Core data models for the railway digital twin.

Everything here is a plain dataclass so it can be freely deep-copied
(used by the what-if simulator to fork state without touching the live sim)
and serialized to dict/JSON for the WebSocket feed.
"""
from dataclasses import dataclass, field, asdict
from typing import List
import copy


@dataclass
class Station:
    id: str
    name: str
    x: float
    y: float
    kind: str = "yard"  # yard | hub | city | depot
    platforms: int = 2  # concurrent trains this station can hold/dwell at once

    def to_dict(self):
        return asdict(self)


@dataclass
class Edge:
    id: str
    from_id: str
    to_id: str
    length: float          # km
    capacity: int = 1      # concurrent trains this track segment can carry at once (1 = single track)
    blocked: bool = False
<<<<<<< HEAD
    incident_type: str = ""  # "flood" | "track_failure" | "" (set when blocked, per-edge so
                              # multiple simultaneous incidents can each show their own kind)
    occupied_by: List[str] = field(default_factory=list)  # train ids currently on this segment
    freight_only: bool = False  # dedicated freight corridor: passenger services are never auto-routed here;
                                 # opens up for emergency relief trains while a disaster is active
    max_load: float = 0.0       # tonnes this corridor is rated for (0 = capacity not tracked/shown)
    freight_load: float = 0.0   # tonnes currently in transit on this corridor
=======
    occupied_by: List[str] = field(default_factory=list)  # train ids currently on this segment
    freight_only: bool = False  # dedicated freight corridor; passenger/emergency barred outside an active emergency
    max_load: float = 0    # tonnes of freight this segment may carry at once, summed across occupied freight trains (0 = no tonnage limit)
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16

    def to_dict(self):
        return asdict(self)

    def connects(self, s1: str, s2: str) -> bool:
        return (self.from_id == s1 and self.to_id == s2) or (self.from_id == s2 and self.to_id == s1)

    @property
    def single_track(self) -> bool:
        """Kept for readability at call sites: a capacity-1 segment behaves like a single track."""
        return self.capacity <= 1

    def has_room(self, train_id: str) -> bool:
        return train_id in self.occupied_by or len(self.occupied_by) < self.capacity


@dataclass
class Train:
    id: str
    type: str              # passenger | freight | emergency
    route: List[str]       # ordered station ids
    speed: float           # km per simulated minute
<<<<<<< HEAD
=======
    cargo: str = ""         # freight commodity being carried (freight trains only)
    quantity: float = 0.0   # tonnes of cargo on board; counts against a track's max_load
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    service_id: str = ""    # public/working number for the current service (e.g. P-101, P-101-R1)
    unit_id: str = ""       # stable physical consist identifier
    working_cycle: int = 0  # number of completed/restarted workings for this physical train
    route_idx: int = 0     # current leg: route[route_idx] -> route[route_idx+1]
    progress: float = 0.0  # 0..1 along current leg
    status: str = "scheduled"   # scheduled | running | waiting | dwelling | arrived | returning | available | held
    manual_hold: bool = False
    manual_route: bool = False
    home_terminal: str = ""
    scheduled_arrival: float = 0.0
    actual_arrival: float = 0.0
    turnaround_until_tick: int = 0
    delay: float = 0.0     # accumulated delay minutes (congestion only, not scheduled dwell)
    rerouted: bool = False
    returning_home: bool = False
    base_route: List[str] = field(default_factory=list)  # original working pattern for turnaround reference
    completed_services: int = 0
    completed_arrivals: int = 0
    on_time_arrivals: int = 0
    dep_tick: int = 0      # tick at which this train is scheduled to start
    started: bool = False
    dwell_until_tick: int = 0  # tick before which this train may not depart its current platform
    waiting_since_tick: int = 0  # first tick of the current operational wait
    waiting_reason: str = ""       # platform | congestion | blocked | interlocking | route
    auto_routing_attempts: int = 0
    safety_hold: bool = False  # hard stop on a blocked section; does not accumulate delay
<<<<<<< HEAD
    cargo: str = ""         # freight only: goods type being hauled this working
    quantity: float = 0.0   # freight only: tonnes being hauled this working
=======
>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
    priority: int = field(init=False)

    _PRIORITY = {"emergency": 3, "passenger": 2, "freight": 1}

    def __post_init__(self):
        self.priority = self._PRIORITY.get(self.type, 1)
        if not self.unit_id:
            self.unit_id = self.id
        if not self.service_id:
            self.service_id = self.id
        if not self.base_route:
            self.base_route = list(self.route)

    def current_leg(self):
        if self.route_idx + 1 >= len(self.route):
            return None, None
        return self.route[self.route_idx], self.route[self.route_idx + 1]

    def to_dict(self):
        d = asdict(self)
        d["priority"] = self.priority
        return d

    def clone(self) -> "Train":
        return copy.deepcopy(self)
