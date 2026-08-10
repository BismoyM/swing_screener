import logging
from typing import List, Dict, Any
from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_open_trades() -> List[Dict[str, Any]]:
    try:
        from portfolio import get_open_trades as _get
        trades = _get()
        return trades if isinstance(trades, list) else []
    except Exception as e:
        logger.error("get_open_trades failed: %s", e)
        return []


def get_capital_allocation() -> Dict[str, Any]:
    try:
        from portfolio import get_capital_allocation as _get
        return _get() or {}
    except Exception as e:
        logger.error("get_capital_allocation failed: %s", e)
        return {
            "total_capital": 0.0,
            "cash_available": 0.0,
            "deployed": 0.0,
            "deployed_pct": 0.0,
            "max_risk_per_trade": 0.0,
            "max_new_trades": 0,
            "open_risk_pct": 0.0,
        }


def get_holding_actions() -> List[Dict[str, Any]]:
    try:
        from holdings_advisor import get_holding_actions as _get
        actions = _get()
        return actions if isinstance(actions, list) else []
    except Exception as e:
        logger.error("get_holding_actions failed: %s", e)
        return []


def get_paper_trades() -> List[Dict[str, Any]]:
    try:
        from paper_engine import get_paper_trades as _get
        trades = _get()
        return trades if isinstance(trades, list) else []
    except Exception as e:
        logger.error("get_paper_trades failed: %s", e)
        return []
