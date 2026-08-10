from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, ConfigDict


class OpenTrade(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    entry_date: str
    entry_price: float
    stop_loss: float
    target_1: Optional[float] = None
    shares: int
    current_price: float
    pnl: float
    pnl_pct: float
    status: str


class Holding(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    entry_price: float
    shares: int
    allocated: float
    current_price: float
    pnl: float
    pnl_pct: float


class DrawdownStats(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    drawdown_pct: float
    alert_level: str
    consecutive_losses: int
    size_multiplier: float
    effective_risk: float


class HoldingAction(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    action: str
    reason: Optional[str] = None
    urgency: Optional[str] = None


class CapitalAllocation(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    capital: float
    deployed: float
    cash: float
    open_positions: int
    max_positions: int


class PortfolioSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    live_pnl: float
    live_pnl_pct: float
    paper_pnl: float
    paper_pnl_pct: float
    holdings_value: float
    total_deployed: float
