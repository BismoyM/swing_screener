import logging
import os
import sqlite3
from typing import List, Dict, Any, Optional

from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)
V1_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LIVE_DB_PATH = os.path.expanduser("~/swing_screener_journal.db")
PAPER_DB_PATH = os.path.expanduser("~/swing_paper_trading.db")


def _safe_import_config():
    try:
        from config import CAPITAL, MAX_POSITIONS
        return float(CAPITAL), int(MAX_POSITIONS)
    except Exception as e:
        logger.error("config import failed: %s", e)
        return 0.0, 0


def _get_holdings_meta() -> Dict[str, Dict[str, Any]]:
    try:
        from notify import HOLDINGS_META
        return HOLDINGS_META if isinstance(HOLDINGS_META, dict) else {}
    except Exception as e:
        logger.error("holdings import failed: %s", e)
        return {}


def _get_holdings_value() -> float:
    return round(sum(float(item.get("allocated", 0.0)) for item in _get_holdings_meta().values()), 2)


def _get_quote_price(symbol: str, fallback: float) -> float:
    try:
        import yfinance as yf
        fast_info = yf.Ticker("{0}.NS".format(symbol)).fast_info
        price = getattr(fast_info, "last_price", None)
        if price is None and isinstance(fast_info, dict):
            price = fast_info.get("lastPrice") or fast_info.get("last_price")
        return float(price) if price is not None else float(fallback)
    except Exception as e:
        logger.warning("price fetch failed for %s: %s", symbol, e)
        return float(fallback)


def _connect_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def get_open_trades() -> List[Dict[str, Any]]:
    try:
        conn = _connect_db(LIVE_DB_PATH)
        rows = conn.execute(
            "SELECT * FROM trades WHERE status='OPEN' ORDER BY entry_date DESC"
        ).fetchall()
        conn.close()
        trades = []
        for row in rows:
            item = dict(row)
            entry_price = float(item.get("entry_price") or 0.0)
            shares = int(item.get("shares") or 0)
            current_price = _get_quote_price(item.get("symbol", ""), entry_price)
            pnl = round((current_price - entry_price) * shares, 2)
            pnl_pct = round((pnl / (entry_price * shares) * 100.0), 2) if entry_price and shares else 0.0
            trades.append({
                "symbol": item.get("symbol", ""),
                "entry_date": item.get("entry_date", ""),
                "entry_price": entry_price,
                "stop_loss": float(item.get("stop_loss") or 0.0),
                "target_1": float(item.get("target_1")) if item.get("target_1") is not None else None,
                "shares": shares,
                "current_price": round(current_price, 2),
                "pnl": pnl,
                "pnl_pct": pnl_pct,
                "status": item.get("status", "OPEN"),
            })
        return trades
    except Exception as e:
        logger.error("get_open_trades failed: %s", e)
        return []


def get_capital_allocation() -> Dict[str, Any]:
    capital, max_positions = _safe_import_config()
    trades = get_open_trades()
    holdings_value = _get_holdings_value()
    deployed = round(
        holdings_value + sum(float(t.get("entry_price", 0.0)) * int(t.get("shares", 0)) for t in trades),
        2,
    )
    cash = round(max(0.0, capital - deployed), 2)
    return {
        "capital": round(capital, 2),
        "deployed": deployed,
        "cash": cash,
        "open_positions": len(trades),
        "max_positions": max_positions,
    }


def get_holdings() -> List[Dict[str, Any]]:
    holdings = []
    for symbol, item in _get_holdings_meta().items():
        try:
            entry_price = float(item.get("entry_price") or 0.0)
            shares = int(item.get("shares") or 0)
            allocated = float(item.get("allocated") or round(entry_price * shares, 2))
            current_price = _get_quote_price(symbol, entry_price)
            current_value = current_price * shares
            pnl = round(current_value - allocated, 2)
            pnl_pct = round((pnl / allocated) * 100.0, 2) if allocated else 0.0
            holdings.append({
                "symbol": symbol,
                "entry_price": entry_price,
                "shares": shares,
                "allocated": round(allocated, 2),
                "current_price": round(current_price, 2),
                "pnl": pnl,
                "pnl_pct": pnl_pct,
            })
        except Exception as e:
            logger.error("holding parse failed for %s: %s", symbol, e)
    return holdings


def get_drawdown_stats() -> Dict[str, Any]:
    try:
        from drawdown import get_drawdown_stats as _get_drawdown_stats
        raw = _get_drawdown_stats()
        if not isinstance(raw, dict):
            raise ValueError("drawdown stats must be dict")
        return {
            "drawdown_pct": float(raw.get("drawdown_pct") or 0.0),
            "alert_level": str(raw.get("alert_level") or "NORMAL"),
            "consecutive_losses": int(raw.get("consecutive_losses") or 0),
            "size_multiplier": float(raw.get("size_multiplier") or 1.0),
            "effective_risk": float(raw.get("effective_risk") or 0.0),
        }
    except Exception as e:
        logger.error("get_drawdown_stats failed: %s", e)
        return {
            "drawdown_pct": 0.0,
            "alert_level": "NORMAL",
            "consecutive_losses": 0,
            "size_multiplier": 1.0,
            "effective_risk": 0.0,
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
        conn = _connect_db(PAPER_DB_PATH)
        rows = conn.execute(
            "SELECT * FROM positions WHERE status='OPEN' ORDER BY entry_date DESC"
        ).fetchall()
        conn.close()
        return [dict(row) for row in rows]
    except Exception as e:
        logger.error("get_paper_trades failed: %s", e)
        return []


def get_portfolio_summary() -> Dict[str, Any]:
    trades = get_open_trades()
    live_cost = sum(float(t.get("entry_price", 0.0)) * int(t.get("shares", 0)) for t in trades)
    live_pnl = round(sum(float(t.get("pnl", 0.0)) for t in trades), 2)
    live_pnl_pct = round((live_pnl / live_cost) * 100.0, 2) if live_cost else 0.0

    paper_positions = get_paper_trades()
    paper_cost = 0.0
    paper_value = 0.0
    for item in paper_positions:
        entry_price = float(item.get("entry_price") or item.get("avg_cost") or 0.0)
        shares = int(item.get("shares_open") or item.get("shares") or 0)
        last_price = item.get("last_price")
        current_price = float(last_price) if last_price is not None else _get_quote_price(item.get("symbol", ""), entry_price)
        paper_cost += entry_price * shares
        paper_value += current_price * shares
    paper_pnl = round(paper_value - paper_cost, 2)
    paper_pnl_pct = round((paper_pnl / paper_cost) * 100.0, 2) if paper_cost else 0.0

    holdings_value = _get_holdings_value()
    total_deployed = round(holdings_value + live_cost, 2)
    return {
        "live_pnl": live_pnl,
        "live_pnl_pct": live_pnl_pct,
        "paper_pnl": paper_pnl,
        "paper_pnl_pct": paper_pnl_pct,
        "holdings_value": holdings_value,
        "total_deployed": total_deployed,
    }
