import asyncio
import gzip
import hashlib
import json
import logging
from typing import Dict, List, Optional

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from websockets.exceptions import ConnectionClosed

from .simulation import SimulationEngine
from .network import fmt_clock
from .optimizer import what_if_compare, what_if_forks
from .demos import DEMOS
from .network_catalog import SERVERS_REGISTRY, DEFAULT_SERVER_ID, GEO_SERVER_IDS, list_servers_info
from .network_india_full import INDIA_FULL_REGIONS, TIMETABLE_ZONES
from .zones import zone_summaries
from .schemas import (
    RunRequest, SpeedRequest, OptimizerRequest, DisasterRequest, FreightOrderRequest, WhatIfRequest, HoldRequest, RouteRequest, TrackControlRequest, ServerSelectRequest, DemoRequest,
    AreaDisruptRequest, AreaClearRequest,
)

app = FastAPI(title="Rail-Twin API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this before deploying beyond a local demo
    allow_methods=["*"],
    allow_headers=["*"],
)

# One real geographic engine + two lightweight synthetic demo engines.
# Nothing is auto-started: this prevents the 10k-station national model from
# consuming CPU merely because the map is open. The demo engines can be run
# interactively for presentations.
engines_pool: Dict[str, SimulationEngine] = {
    sid: SimulationEngine(server_id=sid) for sid in SERVERS_REGISTRY
}
active_server_id: str = DEFAULT_SERVER_ID


def get_active_engine() -> SimulationEngine:
    global active_server_id
    if active_server_id not in engines_pool:
        engines_pool[active_server_id] = SimulationEngine(active_server_id)
    return engines_pool[active_server_id]


class ConnectionManager:
    def __init__(self):
        self.active: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)

    async def accept_only(self, ws: WebSocket):
        """Accept the handshake WITHOUT joining the broadcast list yet.

        The background tick loop broadcasts to every socket in `self.active`
        independently of request handling. If a socket is added to `active`
        before its handler has sent the initial state_static snapshot, a
        tick can race in between and deliver a state_delta (which omits
        `edges`/`stations`) as the client's first message ever -- crashing
        the frontend, which assumes its first message is always the static
        topology. Callers using this must call `register()` themselves once
        the initial snapshot has actually been sent.
        """
        await ws.accept()

    def register(self, ws: WebSocket):
        self.active.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, payload: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_text(json.dumps(payload))
            except (WebSocketDisconnect, ConnectionClosed):
                dead.append(ws)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()
world_manager = ConnectionManager()  # separate socket: broadcasts ALL real geo-zones at once (the India map)


@app.on_event("startup")
async def start_tick_loop():
    asyncio.create_task(_tick_loop())


async def _tick_loop():
    """Background task: advances active live simulation and pushes state to every
    connected client. Runs independently of how many browsers are watching."""
    while True:
        # Advance any running server engine in the background
        for sid, eng in list(engines_pool.items()):
            if eng.running:
                try:
                    eng.step()
                except Exception:
                    logging.exception(f"engine.step() failed for server {sid}; stopping its simulation.")
                    eng.running = False
                    eng._log("Simulation engine error — RUN stopped automatically. Check server logs.", "critical")

        engine = get_active_engine()
        if engine.running or manager.active:
            await manager.broadcast(_state_dynamic_payload(engine, full=False, broadcast=True))

        if world_manager.active:
            # Large topology/geometry is immutable for the session; only send
            # compact live deltas after the initial snapshot.
            await world_manager.broadcast(_build_world_dynamic_payload())
        await asyncio.sleep(0.55)


# The national map is a visualization of the real topology plus a small live
# train/incident stream.  Do NOT serialize the full SimulationEngine state on
# every 550 ms tick: that includes every station, curved edge geometry, route,
# event log, and operational counter.  Sending that repeatedly caused browser
# JSON parsing + React reconciliation to dominate the UI thread.
_WORLD_STATIC_CACHE = None

def _world_static_for_engine(eng) -> dict:
    return {
        "server_id": eng.server_id,
        "server_name": eng.server_name,
        "server_code": eng.server_code,
        "server_region": eng.server_region,
        "server_icon": eng.server_icon,
        "server_description": eng.server_description,
        "server_ping": eng.server_ping,
        "default_disaster_edge": eng.default_disaster_edge,
        "default_disaster_type": eng.default_disaster_type,
        "stations": [s.to_dict() for s in eng.stations],
        "edges": [e.to_dict() for e in eng.edges],
    }

def _world_dynamic_for_engine(eng) -> dict:
    return {
        "server_id": eng.server_id,
        "running": eng.running,
        "sim_time": eng.sim_time,
        "clock": fmt_clock(eng.sim_time),
        "optimization_on": eng.optimization_on,
        "trains": [
            {
                "id": t.id, "type": t.type, "started": t.started,
                "status": t.status, "route": t.route,
                "route_idx": t.route_idx, "progress": t.progress,
                "service_id": t.service_id, "rerouted": t.rerouted,
            }
            for t in eng.trains if t.status != "completed"
        ],
        "edges": [
            {
                "id": e.id, "blocked": e.blocked,
                "incident_type": e.incident_type,
                "occupied_by": e.occupied_by,
            }
            for e in eng.edges if e.blocked or e.occupied_by
        ],
        "disasters": eng.disasters,
    }

def _build_world_static_payload() -> dict:
    global _WORLD_STATIC_CACHE
    if _WORLD_STATIC_CACHE is None:
        _WORLD_STATIC_CACHE = {
            "type": "world_static",
            "active_server_id": active_server_id,
            "zones": [_world_static_for_engine(engines_pool[DEFAULT_SERVER_ID])],
        }
    return _WORLD_STATIC_CACHE

def _build_world_dynamic_payload() -> dict:
    return {
        "type": "world_delta",
        "active_server_id": active_server_id,
        "zones": [_world_dynamic_for_engine(engines_pool[DEFAULT_SERVER_ID])],
    }

def _build_world_payload() -> dict:
    """Compatibility snapshot for GET /api/world.  The WebSocket uses the
    static+delta protocol below so large geometry is sent only once."""
    static = _build_world_static_payload()
    dynamic = _build_world_dynamic_payload()
    by_id = {z["server_id"]: z for z in dynamic["zones"]}
    zones = []
    for z in static["zones"]:
        d = by_id.get(z["server_id"], {})
        zones.append({**z, **d})
    return {"type": "world", "active_server_id": active_server_id, "zones": zones}


# Topology (stations + full-resolution track geometry) is immutable for the
# life of the process, and for India it is ~7.5 MB of JSON. It is served once
# over HTTP, pre-gzipped (~1.9 MB) with an ETag, instead of being pushed
# through the WebSocket on every server switch and control action.
_TOPOLOGY_CACHE: Dict[str, Dict] = {}


def _topology_for(server_id: str) -> Dict:
    if server_id not in _TOPOLOGY_CACHE:
        eng = engines_pool[server_id]
        body = json.dumps({
            "server_id": eng.server_id,
            # Zone and region facts for their pages (empty for the synthetic demo networks).
            "zones": zone_summaries(eng.stations, eng.edges, TIMETABLE_ZONES),
            "regions": INDIA_FULL_REGIONS if eng.server_id == DEFAULT_SERVER_ID else [],
            # Ready-made demos for the zone and region pages, by "zone:NCR" / "region:mumbai".
            "demos": ({key: {"title": d["title"], "text": d["text"], "incident": d["incident"]["label"]}
                       for key, d in DEMOS.items()} if eng.server_id == DEFAULT_SERVER_ID else {}),
            # Disruption areas: stretches where several sections can fail at once.
            "areas": [{k: a[k] for k in ("id", "name", "region", "stations", "edges", "km")}
                      for a in eng.areas],
            "stations": [s.to_dict() for s in eng.stations],
            "edges": [
                {
                    "id": e.id, "from_id": e.from_id, "to_id": e.to_id, "length": e.length,
                    "capacity": e.capacity, "freight_only": e.freight_only, "max_load": e.max_load,
                    "vmax": e.vmax, "auto_signal": e.auto_signal,
                    "geometry": e.geometry or [], "geometry_source": e.geometry_source,
                }
                for e in eng.edges
            ],
        }, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        _TOPOLOGY_CACHE[server_id] = {
            "raw": body,
            "gz": gzip.compress(body, compresslevel=6),
            "etag": '"' + hashlib.sha1(body).hexdigest()[:16] + '"',
        }
    return _TOPOLOGY_CACHE[server_id]


def _state_static_payload(eng) -> dict:
    """Server metadata, sent on connect and whenever the active server changes.

    Stations and edges are NOT included: the client fetches them once from
    GET /api/topology (see topology_version) and applies the live per-edge
    state from each state_delta's `edges_live`.
    """
    return {
        "type": "state_static",
        "server_id": eng.server_id,
        "server_name": eng.server_name,
        "server_code": eng.server_code,
        "server_region": eng.server_region,
        "server_icon": eng.server_icon,
        "server_description": eng.server_description,
        "server_ping": eng.server_ping,
        "recommended_cargo": eng.recommended_cargo,
        "default_disaster_edge": eng.default_disaster_edge,
        "default_disaster_type": eng.default_disaster_type,
        "emergency_depot_id": eng.emergency_depot_id,
        "station_count": len(eng.stations),
        "edge_count": len(eng.edges),
        "topology_version": _topology_for(eng.server_id)["etag"].strip('"'),
    }

def _train_live_dict(t, with_route: bool = True) -> dict:
    d = t.to_dict()
    d.pop("base_route", None)  # static working pattern; route already carries the live path
    if not with_route:
        # Stops and timetable change only with the route, so they travel with it.
        for key in ("route", "calls", "sched"):
            d.pop(key, None)
    return d


# Routes are most of a tick's size (173 trains x ~80 stations), yet change
# only on a reroute or turnaround. Each broadcast carries a train's route only
# when it differs from the previous broadcast; a client that connects (or a
# server switch) gets every route once. Routes are always replaced, never
# edited in place, so identity plus length and ends identifies one.
_ROUTE_SENT: Dict[str, Dict[str, tuple]] = {}


def _route_sig(route) -> tuple:
    return (id(route), len(route), route[0] if route else None, route[-1] if route else None)


def _state_dynamic_payload(eng, full: bool = True, broadcast: bool = False) -> dict:
    """Compact live state for /ws/state after topology has been sent.

    full=False omits routes unchanged since the previous broadcast. Only a
    payload that goes to every client (broadcast=True) updates that record;
    a snapshot for one newly connected client must not, or the others would
    miss a route that changed in between."""
    sent = _ROUTE_SENT.setdefault(eng.server_id, {})
    live_trains = []
    for t in eng.trains:
        if t.status == "completed":
            continue
        sig = _route_sig(t.route)
        with_route = full or sent.get(t.id) != sig
        if broadcast:
            sent[t.id] = sig
        live_trains.append(_train_live_dict(t, with_route))
    eng._recompute_freight_loads()
    total_delay = sum(t.delay for t in eng.trains)
    counts = {"running": 0, "waiting": 0, "dwelling": 0, "arrived": 0, "held": 0, "scheduled": 0, "returning": 0, "available": 0, "completed": 0}
    for t in eng.trains:
        key = t.status if t.started else "scheduled"
        counts[key] = counts.get(key, 0) + 1
    # Relief trains run to no timetable, so they do not count for punctuality.
    completed_count = sum(t.completed_arrivals for t in eng.trains if t.type != "emergency")
    on_time_count = sum(t.on_time_arrivals for t in eng.trains if t.type != "emergency")
    punctuality = round((on_time_count / completed_count) * 100, 1) if completed_count else None
    own_closures = {d["edge_id"] for d in eng.disasters if d.get("active") and not d.get("shadow_of")}
    routing = dict(eng.routing_stats)
    routing["blocked_tracks"] = len(eng.disasters)
    routing["affected_trains"] = eng._affected_train_ids()
    routing["success_pct"] = round(routing["safe_routes"] * 100 / routing["route_requests"], 1) if routing["route_requests"] else None
    routing["efficiency_pct"] = routing["success_pct"]
    routing["long_waits"] = [
        {"train_id": t.id, "service_id": t.service_id, "wait_min": round(eng._waiting_minutes(t), 1), "reason": t.waiting_reason}
        for t in eng.trains if t.status == "waiting" and not t.safety_hold and eng._waiting_minutes(t) >= eng.WAIT_ALERT_THRESHOLD_MIN
    ]
    routing["critical_waits"] = [x for x in routing["long_waits"] if x["wait_min"] >= eng.WAIT_REROUTE_THRESHOLD_MIN]
    return {
        "type": "state_delta",
        "server_id": eng.server_id,
        "sim_time": eng.sim_time, "clock": fmt_clock(eng.sim_time),
        "running": eng.running, "speed_mult": eng.speed_mult, "optimization_on": eng.optimization_on,
        "disaster": (eng.disasters[0] if eng.disasters else {"active": False, "clear_at": None, "edge_id": None, "incident_type": None}),
        "disasters": eng.disasters,
        "total_delay": round(total_delay, 1), "on_time_pct": punctuality,
        "routing": routing, "counts": counts, "junction_locks": eng.junction_locks,
        # Only locked junctions / occupied platforms are sent (absent = clear);
        # listing every one of India's 9k stations made each tick ~400 KB.
        "junction_signal": {sid: True for sid in getattr(eng, "junction_station_ids", [])
                            if eng.junction_locks.get(sid, 0) > eng.sim_time},
        "trains": live_trains,
        "service_stats": {
            "completed_workings": sum(t.completed_services for t in eng.trains),
            "passenger_workings": sum(t.completed_services for t in eng.trains if t.type == "passenger"),
            "freight_workings": sum(t.completed_services for t in eng.trains if t.type == "freight"),
            "emergency_missions": sum(t.completed_services for t in eng.trains if t.type == "emergency"),
        },
        "platform_occupancy": {sid: sorted(ids) for sid, ids in eng.platform_occupancy.items() if ids},
        "events": eng.events[-40:],
        # "shared": closed only because it runs on the same track as a closed
        # section (that section is the one drawn closed).
        "edges_live": [{"id": e.id, "blocked": e.blocked, "incident_type": e.incident_type, "caution": e.caution,
                        "occupied_by": e.occupied_by, "freight_load": e.freight_load,
                        **({"shared": True} if e.blocked and e.id not in own_closures else {})}
                       for e in eng.edges if e.blocked or e.caution or e.occupied_by or e.freight_load],
        # Demo running, if any, and its incident still to come.
        "demo": eng.demo,
        "scheduled": [{"at": x["at"], "label": x["label"]} for x in eng.scheduled_incidents],
        # Last hour's arrivals, on-time share and delay saved, per zone and region.
        "area_stats": eng.area_stats(),
    }

async def _broadcast_state_snapshot(eng):
    """Tell every /ws/state client the selected server's topology, then live data."""
    await manager.broadcast(_state_static_payload(eng))
    await manager.broadcast(_state_dynamic_payload(eng, full=True, broadcast=True))


@app.websocket("/ws/state")
async def ws_state(ws: WebSocket):
    await manager.accept_only(ws)
    try:
        # Send current active server state immediately, BEFORE this socket is
        # visible to the background tick loop's broadcast -- otherwise a tick
        # can race in and deliver a state_delta first, which the frontend
        # doesn't expect (see accept_only's docstring).
        engine = get_active_engine()
        await ws.send_text(json.dumps(_state_static_payload(engine), separators=(",", ":")))
        await ws.send_text(json.dumps(_state_dynamic_payload(engine), separators=(",", ":")))
        manager.register(ws)
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, ConnectionClosed):
        manager.disconnect(ws)
        return
    finally:
        manager.disconnect(ws)


@app.get("/api/world")
async def get_world():
    """One-shot snapshot of every real geo-zone (Mumbai/Chennai/Delhi today),
    for the initial paint of the unified India map before the live socket
    connects."""
    return _build_world_payload()


@app.websocket("/ws/world")
async def ws_world(ws: WebSocket):
    await world_manager.accept_only(ws)
    try:
        await ws.send_text(json.dumps(_build_world_static_payload(), separators=(",", ":")))
        await ws.send_text(json.dumps(_build_world_dynamic_payload(), separators=(",", ":")))
        world_manager.register(ws)
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, ConnectionClosed):
        world_manager.disconnect(ws)
        return
    finally:
        world_manager.disconnect(ws)


@app.get("/api/topology")
async def get_topology(request: Request, server_id: Optional[str] = None):
    """Stations + full track geometry for one server (default: the active one)."""
    sid = server_id or active_server_id
    if sid not in engines_pool:
        return Response(status_code=404, content=b'{"error":"Unknown server."}', media_type="application/json")
    topo = _topology_for(sid)
    headers = {"ETag": topo["etag"], "Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
    if request.headers.get("if-none-match") == topo["etag"]:
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers["Content-Encoding"] = "gzip"
        return Response(content=topo["gz"], media_type="application/json", headers=headers)
    return Response(content=topo["raw"], media_type="application/json", headers=headers)


@app.get("/api/servers")
async def get_servers():
    """List all available game-style simulation servers with real-time stats."""
    servers_list = []
    for s in list_servers_info():
        eng = engines_pool.get(s["id"])
        train_count = len(eng.trains) if eng else 0
        active_trains = len([t for t in eng.trains if t.started and t.status != "available"]) if eng else 0
        is_active = (s["id"] == active_server_id)
        is_running = eng.running if eng else False
        servers_list.append({
            **s,
            "active": is_active,
            "running": is_running,
            "total_trains": train_count,
            "active_trains": active_trains,
        })
    return {"servers": servers_list, "active_server_id": active_server_id}


@app.post("/api/server/select")
async def select_server(req: ServerSelectRequest):
    """Switch between the real unified India network and the two fake demo servers."""
    global active_server_id
    if req.server_id not in SERVERS_REGISTRY:
        return {"ok": False, "error": "Unknown server."}
    # Only the selected simulation is allowed to run. This keeps switching
    # between demo servers cheap and, critically, prevents a hidden national
    # simulation from continuing to consume CPU in the background.
    for sid, eng in engines_pool.items():
        if sid != req.server_id:
            eng.running = False

    active_server_id = req.server_id
    engine = get_active_engine()
    # Demo servers are presentation environments, so make them immediately
    # playable. Keep the huge national network paused unless the operator
    # explicitly presses START.
    engine.running = req.server_id != DEFAULT_SERVER_ID
    await _broadcast_state_snapshot(engine)
    return {"ok": True, "active_server_id": active_server_id, "server_name": engine.server_name}


@app.get("/api/state")
async def get_state():
    return get_active_engine().to_dict()


@app.post("/api/run")
async def set_running(req: RunRequest):
    engine = get_active_engine()
    engine.running = req.running
    await _broadcast_state_snapshot(engine)
    return {"ok": True}


@app.post("/api/speed")
async def set_speed(req: SpeedRequest):
    engine = get_active_engine()
    engine.speed_mult = req.mult
    return {"ok": True}


@app.post("/api/optimizer")
async def set_optimizer(req: OptimizerRequest):
    engine = get_active_engine()
    engine.optimization_on = req.on
    return {"ok": True}


@app.post("/api/disaster/trigger")
async def trigger_disaster(req: DisasterRequest):
    engine = get_active_engine()
    incident_type = req.incident_type or engine.default_disaster_type
    # Multiple track failures at once: pass edge_ids: ["BC", "CD"] etc.
    edge_ids = req.edge_ids or ([req.edge_id] if req.edge_id else [engine.default_disaster_edge])
    if len(edge_ids) > 1:
        results = engine.trigger_disasters(edge_ids=edge_ids, duration_min=req.duration_min, incident_type=incident_type)
        await _broadcast_state_snapshot(engine)
        return {"ok": True, "results": results}
    engine.trigger_disaster(edge_id=edge_ids[0], duration_min=req.duration_min, incident_type=incident_type)
    await _broadcast_state_snapshot(engine)
    return {"ok": True}


@app.post("/api/reset")
async def reset():
    engine = get_active_engine()
    engine.reset()
    await _broadcast_state_snapshot(engine)
    return {"ok": True}


@app.post("/api/hold")
async def hold_train(req: HoldRequest):
    engine = get_active_engine()
    ok = engine.set_manual_hold(req.train_id, req.hold)
    await _broadcast_state_snapshot(engine)
    return {"ok": ok}


@app.post("/api/route")
async def change_route(req: RouteRequest):
    engine = get_active_engine()
    result = engine.change_train_route(req.train_id, req.destination, req.via)
    await _broadcast_state_snapshot(engine)
    return result


@app.post("/api/track/control")
async def track_control(req: TrackControlRequest):
    engine = get_active_engine()
    # Multiple tracks at once: pass edge_ids: ["BC", "CD"] to fail/block/clear together.
    edge_ids = req.edge_ids or ([req.edge_id] if req.edge_id else [])
    if not edge_ids:
        return {"ok": False, "error": "No edge_id(s) provided"}
    if len(edge_ids) > 1:
        result = engine.control_track_multi(edge_ids, req.action, req.duration_min, req.limit_kmh)
    else:
        result = engine.control_track(edge_ids[0], req.action, req.duration_min, req.limit_kmh)
    await _broadcast_state_snapshot(engine)
    return result


@app.post("/api/area/disrupt")
async def area_disrupt(req: AreaDisruptRequest):
    """Close several sections of a disruption area together, in a row or
    here and there, each in both directions."""
    engine = get_active_engine()
    result = engine.disrupt_area(req.area_id, req.pattern, req.count, req.action, req.duration_min)
    if result.get("ok"):
        await _broadcast_state_snapshot(engine)
    return result


@app.post("/api/area/clear")
async def area_clear(req: AreaClearRequest):
    """Reopen every section of a disruption area that has an incident."""
    engine = get_active_engine()
    result = engine.clear_area(req.area_id)
    if result.get("ok"):
        await _broadcast_state_snapshot(engine)
    return result


@app.post("/api/demo")
async def start_demo(req: DemoRequest):
    """Reset and run up to a busy moment, then play the area's scripted
    incident (demos.py). Takes a couple of seconds of simulated warm-up."""
    engine = get_active_engine()
    result = engine.start_demo(req.area_type, req.area_id)
    if result.get("ok"):
        await _broadcast_state_snapshot(engine)
    return result


@app.post("/api/freight-order")
async def freight_order(req: FreightOrderRequest):
    engine = get_active_engine()
    if req.origin not in engine._station_by_id or req.destination not in engine._station_by_id:
        return {"ok": False, "error": "Unknown station."}
    if req.origin == req.destination:
        return {"ok": False, "error": "Origin and destination are the same station."}
    try:
        result = engine.add_freight_order(req.origin, req.destination, req.cargo, req.quantity)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    await _broadcast_state_snapshot(engine)
    if isinstance(result, list):
        return {"ok": True, "split": True, "train_ids": result}
    return {"ok": True, "train_id": result}


@app.post("/api/whatif")
async def whatif(req: WhatIfRequest):
    """Runs the what-if comparison on the active server. The live state is
    copied here, between ticks; the forecast then runs in a worker thread so
    the live simulation and every client's feed keep going meanwhile."""
    engine = get_active_engine()
    edge_id = req.edge_id or engine.default_disaster_edge
    if edge_id not in engine._edge_by_id:
        return {"ok": False, "error": f"Section {edge_id} not found."}
    forks = what_if_forks(engine)
    return await asyncio.to_thread(what_if_compare, engine, edge_id, req.duration_min, req.horizon_min, forks)

