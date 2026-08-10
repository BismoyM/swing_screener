from fastapi import APIRouter
from app.services.market_data_service import get_market_status_data, get_nifty_data, get_quote
from app.schemas.market import MarketStatus, MarketQuote

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/status", response_model=MarketStatus)
async def market_status():
    data = get_market_status_data()
    nifty = get_nifty_data()
    return MarketStatus(
        status=data.get("status", "UNKNOWN"),
        label=data.get("label", "⚫ Unknown"),
        is_trading_hours=data.get("is_trading_hours", False),
        last_update=data.get("last_update"),
        nifty_price=nifty.get("nifty_price"),
        vix=nifty.get("vix"),
        regime=nifty.get("regime"),
    )


@router.get("/quote/{symbol}", response_model=MarketQuote)
async def market_quote(symbol: str):
    data = get_quote(symbol.upper())
    return MarketQuote(
        symbol=data.get("symbol", symbol.upper()),
        price=data.get("price"),
        change_pct=data.get("change_pct"),
        volume=data.get("volume"),
        timestamp=data.get("timestamp"),
        source=data.get("source", "unavailable"),
        is_live=data.get("is_live", False),
        confidence=data.get("confidence", "UNAVAILABLE"),
    )
