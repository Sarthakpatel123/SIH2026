from typing import List

from pydantic import BaseModel, Field


class RunRequest(BaseModel):
    running: bool


class SpeedRequest(BaseModel):
    mult: int = Field(ge=1, le=10)


class OptimizerRequest(BaseModel):
    on: bool


class DisasterRequest(BaseModel):
    edge_id: str = "BC"
    duration_min: float = 42
    incident_type: str = "flood"


class TrackControlRequest(BaseModel):
    edge_id: str
    action: str
    duration_min: float = 42


class FreightOrderRequest(BaseModel):
    origin: str
    destination: str
    cargo: str
    quantity: float


class WhatIfRequest(BaseModel):
    edge_id: str = "BC"
    duration_min: float = 42
    horizon_min: float = 120


class HoldRequest(BaseModel):
    train_id: str
    hold: bool


class RouteRequest(BaseModel):
    train_id: str
    destination: str
    via: List[str] = Field(default_factory=list)
