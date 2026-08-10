import logging
from app.core import path_helper  # noqa: F401 — ensures sys.path is set

logger = logging.getLogger(__name__)


def get_market_status_data() -> dict:
    try:
        from market_status import get_market_status
        return get_market_status() or {}
    except Exception as e:
        logger.error("market_status failed: %s", e)
        return {"status": "UNKNOWN", "label": "⚫ Unknown", "is_trading_hours": False}


def get_nifty_data() -> dict:
    try:
        from decision_engine import get_market_decision
        from drawdown import get_drawdown_stats
        dd = get_drawdown_stats()
        md = get_market_decision(drawdown_stats=dd)
        return md or {}
    except Exception as e:
        logger.error("get_nifty_data failed: %s", e)
        return {}


def get_quote(symbol: str) -> dict:
    try:
        from market_data import get_ltp
        price = get_ltp(symbol)
        return {
            "symbol": symbol,
            "price": price,
            "source": "market_data",
            "is_live": price is not None,
            "confidence": "HIGH" if price is not None else "UNAVAILABLE",
        }
    except Exception as e:
        logger.error("get_quote(%s) failed: %s", symbol, e)
        return {
            "symbol": symbol,
            "price": None,
            "source": "unavailable",
            "is_live": False,
            "confidence": "UNAVAILABLE",
        }
