from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class Opportunity(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    pattern: Optional[str] = None
    setup_type: Optional[str] = None
    score: Optional[float] = None
    entry: Optional[float] = None
    entry_zone_low: Optional[float] = None
    entry_zone_high: Optional[float] = None
    stop_loss: Optional[float] = None
    stop: Optional[float] = None
    target_1: Optional[float] = None
    target_2: Optional[float] = None
    target_3: Optional[float] = None
    risk_reward: Optional[float] = None
    rr_ratio: Optional[float] = None
    confidence_pct: Optional[float] = None
    sector: Optional[str] = None
    notes: Optional[str] = None


class SnapshotAge(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    scan_time: Optional[str] = None
    age_minutes: Optional[int] = None
    symbol_count: int = 0


class ScreenerResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    opportunities: List[Opportunity] = []
    count: int = 0
    scan_time: Optional[str] = None
