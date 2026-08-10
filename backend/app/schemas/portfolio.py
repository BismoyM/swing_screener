from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, ConfigDict


class OpenTrade(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    symbol: str
    entry_price: float
    stop_loss: float
    target_1: Optional[float] = None
    target_2: Optional[float] = None
    shares: int
    current_price: Optional[float] = None
    mtm: Optional[float] = None
    mtm_pct: Optional[float] = None
    verdict: Optional[str] = None


class HoldingAction(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    action: str
    reason: Optional[str] = None
    urgency: Optional[str] = None


class CapitalAllocation(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    total_capital: float
    cash_available: float
    deployed: float
    deployed_pct: float
    max_risk_per_trade: float
    max_new_trades: int
    open_risk_pct: float
