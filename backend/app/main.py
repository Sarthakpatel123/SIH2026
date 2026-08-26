import asyncio
import json
import logging
from typing import Dict, List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from websockets.exceptions import ConnectionClosed

from .simulation import SimulationEngine
from .optimizer import what_if_compare
from .network_catalog import SERVERS_REGISTRY, DEFAULT_SERVER_ID, GEO_SERVER_IDS, list_servers_info
from .schemas import (
    RunRequest, SpeedRequest, OptimizerRequest, DisasterRequest,
    FreightOrderRequest, WhatIfRequest, HoldRequest, RouteRequest, TrackControlRequest,
    ServerSelectRequest,
)

app = FastAPI(title="Rail-Twin API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this before deploying beyond a local demo
    allow_methods=["*"],
    allow_headers=["*"],
)

# Multi-server engine registry: all servers maintain their state independently
engines_pool: Dict[str, SimulationEngine] = {
    sid: SimulationEngine(server_id=sid) for sid in SERVERS_REGISTRY
}
# Real geo zones feed the national map (branded "LIVE FEED"), so they should
# actually be moving trains from boot rather than sitting paused until
# someone happens to open each one and press Run individually.
for _sid in GEO_SERVER_IDS:
    engines_pool[_sid].running = True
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
            await manager.broadcast(engine.to_dict())

        if world_manager.active:
            await world_manager.broadcast(_build_world_payload())
        await asyncio.sleep(0.55)


def _build_world_payload() -> dict:
    """All real (lat/lng) geo-zones' full state in one payload, so the India
    map can render every zone's live stations/tracks/trains at once instead
    of only whichever single server is 'active' for control purposes."""
    return {
        "type": "world",
        "active_server_id": active_server_id,
        "zones": [engines_pool[sid].to_dict() for sid in GEO_SERVER_IDS if sid in engines_pool],
    }


@app.websocket("/ws/state")
async def ws_state(ws: WebSocket):
    await manager.connect(ws)
    try:
        # Send current active server state immediately
        await ws.send_text(json.dumps(get_active_engine().to_dict()))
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
    await world_manager.connect(ws)
    try:
        await ws.send_text(json.dumps(_build_world_payload()))
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, ConnectionClosed):
        world_manager.disconnect(ws)
        return
    finally:
        world_manager.disconnect(ws)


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
    """Switch active game server / track network instantly."""
    global active_server_id
    if req.server_id not in SERVERS_REGISTRY:
        return {"ok": False, "error": f"Unknown server {req.server_id}"}
    active_server_id = req.server_id
    engine = get_active_engine()
    await manager.broadcast(engine.to_dict())
    return {"ok": True, "active_server_id": active_server_id, "server_name": engine.server_name}


@app.get("/api/state")
async def get_state():
    return get_active_engine().to_dict()


@app.post("/api/run")
async def set_running(req: RunRequest):
    engine = get_active_engine()
    engine.running = req.running
    await manager.broadcast(engine.to_dict())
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
        await manager.broadcast(engine.to_dict())
        return {"ok": True, "results": results}
    engine.trigger_disaster(edge_id=edge_ids[0], duration_min=req.duration_min, incident_type=incident_type)
    await manager.broadcast(engine.to_dict())
    return {"ok": True}


@app.post("/api/reset")
async def reset():
    engine = get_active_engine()
    engine.reset()
    await manager.broadcast(engine.to_dict())
    return {"ok": True}


@app.post("/api/hold")
async def hold_train(req: HoldRequest):
    engine = get_active_engine()
    ok = engine.set_manual_hold(req.train_id, req.hold)
    await manager.broadcast(engine.to_dict())
    return {"ok": ok}


@app.post("/api/route")
async def change_route(req: RouteRequest):
    engine = get_active_engine()
    result = engine.change_train_route(req.train_id, req.destination, req.via)
    await manager.broadcast(engine.to_dict())
    return result


@app.post("/api/track/control")
async def track_control(req: TrackControlRequest):
    engine = get_active_engine()
    # Multiple tracks at once: pass edge_ids: ["BC", "CD"] to fail/block/clear together.
    edge_ids = req.edge_ids or ([req.edge_id] if req.edge_id else [])
    if not edge_ids:
        return {"ok": False, "error": "No edge_id(s) provided"}
    if len(edge_ids) > 1:
        result = engine.control_track_multi(edge_ids, req.action, req.duration_min)
    else:
        result = engine.control_track(edge_ids[0], req.action, req.duration_min)
    await manager.broadcast(engine.to_dict())
    return result


@app.post("/api/freight-order")
async def freight_order(req: FreightOrderRequest):
    engine = get_active_engine()
    try:
        result = engine.add_freight_order(req.origin, req.destination, req.cargo, req.quantity)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    await manager.broadcast(engine.to_dict())
    if isinstance(result, list):
        return {"ok": True, "split": True, "train_ids": result}
    return {"ok": True, "train_id": result}


@app.post("/api/whatif")
async def whatif(req: WhatIfRequest):
    """Runs the CP-SAT-backed what-if comparison on the active server."""
    engine = get_active_engine()
    edge_id = req.edge_id or engine.default_disaster_edge
    result = what_if_compare(engine, edge_id, req.duration_min, req.horizon_min)
    return result

