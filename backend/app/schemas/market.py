from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, ConfigDict


class MarketStatus(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    status: str  # LIVE / PRE-MARKET / AFTER-MARKET / CLOSED / HOLIDAY / WEEKEND
    label: str
    exchange: str = "NSE"
    is_trading_hours: bool
    last_update: Optional[str] = None
    nifty_price: Optional[float] = None
    vix: Optional[float] = None
    regime: Optional[str] = None


class MarketQuote(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    symbol: str
    exchange: str = "NSE"
    price: Optional[float] = None
    change_pct: Optional[float] = None
    volume: Optional[int] = None
    timestamp: Optional[str] = None
    source: str
    is_live: bool
    confidence: str


class NiftyData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    nifty_price: Optional[float] = None
    vix: Optional[float] = None
    regime: Optional[str] = None
    advance_decline: Optional[str] = None
