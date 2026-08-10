import logging
from typing import Any, Dict, Optional

from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_market_status() -> dict:
    try:
        from market_status import get_market_status as _get
        base = _get() or {}
        nifty_ltp = None
        nifty_change_pct = None
        try:
            import yfinance as yf
            fast_info = yf.Ticker("^NSEI").fast_info
            price = getattr(fast_info, "last_price", None)
            previous_close = getattr(fast_info, "previous_close", None)
            if isinstance(fast_info, dict):
                price = price if price is not None else fast_info.get("lastPrice") or fast_info.get("last_price")
                previous_close = previous_close if previous_close is not None else fast_info.get("previousClose") or fast_info.get("previous_close")
            if price is not None:
                nifty_ltp = round(float(price), 2)
            if price is not None and previous_close:
                nifty_change_pct = round(((float(price) - float(previous_close)) / float(previous_close)) * 100.0, 2)
        except Exception as e:
            logger.warning("nifty fetch failed: %s", e)
        return {
            "status": base.get("status", "UNKNOWN"),
            "label": base.get("label", "⚫ Unknown"),
            "is_live": bool(base.get("is_live", False)),
            "nifty_ltp": nifty_ltp,
            "nifty_change_pct": nifty_change_pct,
        }
    except Exception as e:
        logger.error("market_status_service failed: %s", e)
        return {"status": "UNKNOWN", "label": "⚫ Unknown", "is_live": False, "nifty_ltp": None, "nifty_change_pct": None}
