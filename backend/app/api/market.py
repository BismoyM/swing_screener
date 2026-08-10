from fastapi import APIRouter
from app.services.market_status_service import get_market_status
from app.services.market_data_service import get_quote
from app.schemas.market import MarketStatus, MarketQuote

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/status", response_model=MarketStatus)
async def market_status():
    return MarketStatus(**get_market_status())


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
