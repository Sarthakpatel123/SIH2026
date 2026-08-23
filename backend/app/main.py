import asyncio
import json
import logging
from typing import List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from websockets.exceptions import ConnectionClosed

from .simulation import SimulationEngine
from .optimizer import what_if_compare
from .schemas import (
    RunRequest, SpeedRequest, OptimizerRequest, DisasterRequest,
    FreightOrderRequest, WhatIfRequest, HoldRequest, RouteRequest, TrackControlRequest,
)

app = FastAPI(title="Rail-Twin API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this before deploying beyond a local demo
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = SimulationEngine()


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


@app.on_event("startup")
async def start_tick_loop():
    asyncio.create_task(_tick_loop())


async def _tick_loop():
    """Background task: advances the live simulation and pushes state to every
    connected client. Runs independently of how many browsers are watching."""
    while True:
        if engine.running:
            try:
                engine.step()
            except Exception:
                logging.exception("engine.step() failed; stopping the simulation instead of freezing silently.")
                engine.running = False
                engine._log("Simulation engine error — RUN stopped automatically. Check server logs.", "critical")
            await manager.broadcast(engine.to_dict())
        await asyncio.sleep(0.55)


@app.websocket("/ws/state")
async def ws_state(ws: WebSocket):
    await manager.connect(ws)
    try:
        # Send current state immediately, but treat a browser closing/reloading
        # during the handshake as a normal client disconnect.
        await ws.send_text(json.dumps(engine.to_dict()))
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, ConnectionClosed):
        manager.disconnect(ws)
        return
    finally:
        manager.disconnect(ws)

@app.get("/api/state")
async def get_state():
    return engine.to_dict()


@app.post("/api/run")
async def set_running(req: RunRequest):
    engine.running = req.running
    await manager.broadcast(engine.to_dict())
    return {"ok": True}


@app.post("/api/speed")
async def set_speed(req: SpeedRequest):
    engine.speed_mult = req.mult
    return {"ok": True}


@app.post("/api/optimizer")
async def set_optimizer(req: OptimizerRequest):
    engine.optimization_on = req.on
    return {"ok": True}


@app.post("/api/disaster/trigger")
async def trigger_disaster(req: DisasterRequest):
    engine.trigger_disaster(edge_id=req.edge_id, duration_min=req.duration_min, incident_type=req.incident_type)
    await manager.broadcast(engine.to_dict())
    return {"ok": True}


@app.post("/api/reset")
async def reset():
    engine.reset()
    await manager.broadcast(engine.to_dict())
    return {"ok": True}


@app.post("/api/hold")
async def hold_train(req: HoldRequest):
    ok = engine.set_manual_hold(req.train_id, req.hold)
    await manager.broadcast(engine.to_dict())
    return {"ok": ok}

@app.post("/api/route")
async def change_route(req: RouteRequest):
    result = engine.change_train_route(req.train_id, req.destination, req.via)
    await manager.broadcast(engine.to_dict())
    return result


@app.post("/api/track/control")
async def track_control(req: TrackControlRequest):
    result = engine.control_track(req.edge_id, req.action, req.duration_min)
    await manager.broadcast(engine.to_dict())
    return result


@app.post("/api/freight-order")
async def freight_order(req: FreightOrderRequest):
    try:
        train_ids = engine.add_freight_order(req.origin, req.destination, req.cargo, req.quantity)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    await manager.broadcast(engine.to_dict())
    return {"ok": True, "train_id": train_ids[0], "train_ids": train_ids, "split": len(train_ids) > 1}


@app.post("/api/whatif")
async def whatif(req: WhatIfRequest):
    """Runs the CP-SAT-backed what-if comparison without touching the live sim."""
    result = what_if_compare(engine, req.edge_id, req.duration_min, req.horizon_min)
    return result
