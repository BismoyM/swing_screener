import logging
from typing import Any, Dict

from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_entry_report() -> Dict[str, Any]:
    try:
        from opportunity_finder import get_top_opportunities_from_snapshot
        from journal import get_open_trades
        from entry_report import get_entry_confirmation

        trades = get_open_trades()
        opps = get_top_opportunities_from_snapshot() or []
        result = get_entry_confirmation(open_trades=trades, opportunities=opps)
        return result if isinstance(result, dict) else {}
    except Exception as exc:
        logger.error("get_entry_confirmation failed: %s", exc)
        return {}


def get_pretrade_report(symbol: str) -> Dict[str, Any]:
    try:
        from pretrade_check import check_pretrade

        result = check_pretrade(symbol)
        return result if isinstance(result, dict) else {}
    except Exception as exc:
        logger.error("check_pretrade failed for %s: %s", symbol, exc)
        return {}
