from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class Opportunity(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    pattern: Optional[str] = None
    score: Optional[float] = None
    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target_1: Optional[float] = None
    target_2: Optional[float] = None
    risk_reward: Optional[float] = None
    sector: Optional[str] = None
    notes: Optional[str] = None


class ScreenerResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    opportunities: List[Opportunity] = []
    count: int = 0
    scan_time: Optional[str] = None
