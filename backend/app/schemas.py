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
    duration_min: float = Field(42, gt=0, le=1440)
    incident_type: Optional[str] = None


class TrackControlRequest(BaseModel):
    edge_id: Optional[str] = None
    edge_ids: Optional[List[str]] = None  # set this (2+ ids) to act on several tracks at once
    action: str  # flood | track_failure | restrict | clear
    duration_min: float = Field(42, gt=0, le=1440)  # how long it is expected to take; it stays until cleared
    limit_kmh: Optional[float] = Field(None, ge=10, le=160)  # for action "restrict"
    # Close only the line leading to this station (one end of the section), not
    # the whole section; double and multiple lines only.
    toward: Optional[str] = Field(None, max_length=64)


class AreaDisruptRequest(BaseModel):
    area_id: str = Field(min_length=1, max_length=40)
    pattern: str = Field("continuous", pattern="^(continuous|scattered)$")
    count: int = Field(3, ge=1, le=12)
    action: str = Field("flood", pattern="^(flood|track_failure)$")
    duration_min: float = Field(60, gt=0, le=1440)
    lines: str = Field("both", pattern="^(both|forward|backward)$")


class AreaClearRequest(BaseModel):
    area_id: str = Field(min_length=1, max_length=40)


class DemoRequest(BaseModel):
    area_type: str = Field(pattern="^(zone|region)$")
    area_id: str = Field(min_length=1, max_length=40)


class FreightOrderRequest(BaseModel):
    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    cargo: str = Field(min_length=1, max_length=40)
    # Tonnes on the simulator's scale (a section carries ~210 t per track);
    # bigger orders are split into several trains, so this caps the split.
    quantity: float = Field(gt=0, le=2000)


class WhatIfRequest(BaseModel):
    edge_id: Optional[str] = None
    duration_min: float = Field(42, gt=0, le=1440)
    horizon_min: float = Field(120, gt=0, le=1440)


class HoldRequest(BaseModel):
    train_id: str
    hold: bool


class RouteRequest(BaseModel):
    train_id: str
    destination: str
    via: List[str] = Field(default_factory=list)
