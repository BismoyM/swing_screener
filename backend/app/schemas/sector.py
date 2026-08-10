from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class SectorResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    sector: str
    rank: Optional[int] = None
    score: Optional[float] = None
    quadrant: Optional[str] = None  # Leading / Weakening / Lagging / Improving
    breadth_above: int = 0
    breadth_total: int = 0
    breadth_pct: float = 0.0
    coverage_flag: str = "PARTIAL"  # RELIABLE / PARTIAL / LOW
    return_1d: Optional[float] = None
    return_5d: Optional[float] = None
    return_1m: Optional[float] = None
    rs_ratio: Optional[float] = None
    volume_expansion: Optional[float] = None
    leaders: List[str] = []


class LeaderStock(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    sector: str
    rank: int
    momentum_score: Optional[float] = None
    rs_score: Optional[float] = None
    above_ema20: bool = False
    near_52w_high: bool = False


class SectorBreadth(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    sector: str
    above_ema20_pct: float
    above_ema50_pct: float
    new_highs: int
    new_lows: int
    total_stocks: int
