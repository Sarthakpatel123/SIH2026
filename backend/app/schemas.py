from typing import List, Optional

from pydantic import BaseModel, Field


class ServerSelectRequest(BaseModel):
    server_id: str


class RunRequest(BaseModel):
    running: bool


class SpeedRequest(BaseModel):
    mult: int = Field(ge=1, le=10)


class OptimizerRequest(BaseModel):
    on: bool


class DisasterRequest(BaseModel):
    edge_id: Optional[str] = None
    edge_ids: Optional[List[str]] = None  # set this (2+ ids) to trigger several incidents at once
    duration_min: float = 42
    incident_type: Optional[str] = None


class TrackControlRequest(BaseModel):
    edge_id: Optional[str] = None
    edge_ids: Optional[List[str]] = None  # set this (2+ ids) to act on several tracks at once
    action: str
    duration_min: float = 42


class FreightOrderRequest(BaseModel):
    origin: str
    destination: str
    cargo: str
    quantity: float


class WhatIfRequest(BaseModel):
    edge_id: Optional[str] = None
    duration_min: float = 42
    horizon_min: float = 120


class HoldRequest(BaseModel):
    train_id: str
    hold: bool


class RouteRequest(BaseModel):
    train_id: str
    destination: str
    via: List[str] = Field(default_factory=list)
