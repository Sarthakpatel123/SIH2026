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
    lat: float = 0.0  # real latitude for geo-rendered servers (0.0 = synthetic/unset)
    lng: float = 0.0  # real longitude for geo-rendered servers
    kind: str = "yard"  # yard | hub | junction | city | depot
    platforms: int = 2  # concurrent trains this station can hold/dwell at once
    ref: str = ""       # Indian Railways station code (e.g. NDLS), when known
    zone: str = ""      # operating zone (e.g. NR, CR), when known
    name_hi: str = ""   # Hindi name (OSM name:hi), when known
    region: str = ""    # simulation region (e.g. mumbai), when the station is in one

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
    incident_type: str = ""  # "flood" | "track_failure" | "" (set when blocked, per-edge so
                              # multiple simultaneous incidents can each show their own kind)
    occupied_by: List[str] = field(default_factory=list)  # train ids currently on this segment
    freight_only: bool = False  # dedicated freight corridor: passenger services are never auto-routed here;
                                 # opens up for emergency relief trains while a disaster is active
    max_load: float = 0.0       # tonnes this corridor is rated for (0 = capacity not tracked/shown)
    freight_load: float = 0.0   # tonnes currently in transit on this corridor
    geometry: List[List[float]] = field(default_factory=list)  # [[lng,lat], ...] real curve points; empty = draw straight line (synthetic servers)
    geometry_source: str = "synthetic"  # "synthetic" | "smoothed" | "osm" -- how real this edge's curve is
    vmax: float = 0.0           # line speed limit, km/h (0 = none: the demo networks)
    caution: float = 0.0        # temporary speed restriction, km/h (0 = none)
    auto_signal: bool = False   # automatic block signalling: trains follow each other a block apart
    closed_toward: str = ""     # one line out of use (not the whole section): the station that line leads to

    def to_dict(self):
        return asdict(self)

    def connects(self, s1: str, s2: str) -> bool:
        return (self.from_id == s1 and self.to_id == s2) or (self.from_id == s2 and self.to_id == s1)

    @property
    def single_track(self) -> bool:
        """Kept for readability at call sites: a capacity-1 segment behaves like a single track."""
        return self.capacity <= 1


@dataclass
class Train:
    id: str
    type: str              # passenger | freight | emergency
    route: List[str]       # ordered station ids
    speed: float           # km per simulated minute (the demo networks; see vmax)
    service_id: str = ""    # public/working number for the current service (e.g. P-101, P-101-R1)
    cls: str = ""           # kind of service shown to people, e.g. "Rajdhani", "Suburban local"
    vmax: float = 0.0       # top speed, km/h; when set, running speed follows each section's limit
    run_factor: float = 0.0  # share of the top or line speed it averages between stops (0 = the default)
    calls: List[str] = field(default_factory=list)  # stations it stops at on the way (unless stops_all)
    stops_all: bool = True  # stops at every station (locals, passenger trains, the demo networks)
    dwell: float = 1.0      # minutes at each stop
    stop_penalty: float = 0.0  # minutes lost braking for a stop and accelerating away
    turnaround: float = 6.0    # minutes at the far end before the next working
    sched: List[list] = field(default_factory=list)  # timetable: [station id, minute] for origin and each stop
    sched_delay: float = 0.0   # delay already counted when the timetable was drawn up
    kmh: float = 0.0        # speed right now, km/h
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
    turnaround_until: float = 0.0  # simulated minute its next working may be formed
    delay: float = 0.0     # minutes lost this working: waiting for platforms, sections and junctions,
                           # stopped by an incident, held by the controller, and the extra running time
                           # of detours (booked station stops are not delay)
    rerouted: bool = False
    returning_home: bool = False
    base_route: List[str] = field(default_factory=list)  # original working pattern for turnaround reference
    completed_services: int = 0
    completed_arrivals: int = 0
    on_time_arrivals: int = 0
    dep_tick: int = 0      # timetable data: minutes after the simulation starts that it departs
    dep_at: float = 0.0    # simulated minute it departs (set from dep_tick, or when a working forms)
    started: bool = False
    dwell_until: float = 0.0     # simulated minute before which it may not leave its stop
    waiting_since: float = 0.0   # simulated minute the current wait began (0 = not waiting)
    waiting_reason: str = ""       # platform | congestion | route (junction) | blocked_ahead | safety_hold | invalid_route
    auto_routing_attempts: int = 0
    safety_hold: bool = False  # stopped where it is on a blocked section until the section reopens
    cargo: str = ""         # freight only: goods type being hauled this working
    quantity: float = 0.0   # freight only: tonnes being hauled this working
    mission_edge: str = ""  # relief trains: the closed section they were sent to
    relief_working: bool = False  # relief trains: at the site, working until the section reopens
    giving_way_to: str = ""  # service a train waits at a station for, to let it pass or cross first
    wrong_line: bool = False  # on the other direction's line of its section (single-line working)
    failed_line: str = ""     # the section whose line failed under it: stopped there until that line is restored
    priority: int = field(init=False)  # 6 relief ... 1 freight; on the national network set by class

    _PRIORITY = {"emergency": 6, "passenger": 3, "freight": 1}  # demo networks, which have no classes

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
