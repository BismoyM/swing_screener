import logging
from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_market_status() -> dict:
    try:
        from market_status import get_market_status as _get
        return _get() or {}
    except Exception as e:
        logger.error("market_status_service failed: %s", e)
        return {"status": "UNKNOWN", "label": "⚫ Unknown", "is_trading_hours": False}
