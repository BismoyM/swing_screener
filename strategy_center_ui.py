"""
strategy_center_ui.py — Dashboard Phase 1 Strategy Center rendering.

Presentation/observability only.  Reads phase9.db in READ-ONLY mode.
Never creates, modifies, or cancels any position.
No independent yfinance calls — uses existing market_data/cache layer.
No broker order logic.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import streamlit as st

from ui_components import (
    empty_state,
    inr,
    metric_card,
    section_header,
    warn_card,
)

logger = logging.getLogger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
_DB_PATH = "phase9.db"


# ── helpers ───────────────────────────────────────────────────────────────────

def _ist_today() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


# ── cached data loaders ───────────────────────────────────────────────────────

@st.cache_data(ttl=30)
def _load_market_status() -> dict:
    """Load market status + cache file metadata."""
    from market_status import get_market_status
    from ohlcv_cache import _CACHE_DIR  # stable module-level var
    import config

    ms = dict(get_market_status() or {})
    today = _ist_today()
    cache_file = os.path.join(_CACHE_DIR, f"ohlcv_90d_1d_{today}.pkl")
    cache_exists = os.path.exists(cache_file)

    cache_mtime_ist = None
    if cache_exists:
        mtime = os.path.getmtime(cache_file)
        cache_mtime_ist = datetime.fromtimestamp(mtime, tz=_IST)

    ms["_cache_exists"] = cache_exists
    ms["_cache_date"] = today
    ms["_universe_size"] = len(config.WATCHLIST)
    ms["_cache_mtime_ist"] = cache_mtime_ist
    return ms


def _is_data_fresh(ms: dict, run_log: Optional[dict]) -> bool:
    """
    LIVE · NSE requires all three:
      1. NSE is currently open (is_live=True)
      2. Data confirmed from today's session — Phase 9 run_log data_fresh=True,
         OR cache file written after today's 09:15 IST open
    A cache hit with pre-session or previous-session data is NOT live-fresh.
    """
    if not ms.get("is_live"):
        return False
    today = _ist_today()
    # Phase 9 engine already validated freshness for today's run
    if run_log and run_log.get("run_id") == today and run_log.get("data_fresh"):
        return True
    # Fallback: cache file was written after today's market open
    mtime_ist: Optional[datetime] = ms.get("_cache_mtime_ist")
    if mtime_ist:
        market_open = mtime_ist.replace(hour=9, minute=15, second=0, microsecond=0)
        return mtime_ist >= market_open
    return False


@st.cache_data(ttl=60)
def _load_phase9_data(db_path: str = _DB_PATH) -> dict:
    """
    Read phase9.db in read-only mode (sqlite3 URI mode=ro).
    Returns empty skeleton if DB does not exist — no crash, no write.
    """
    empty: dict = {
        "open_positions": [],
        "pending_positions": [],
        "closed_positions": [],
        "our_shadow_signals": [],
        "realized_pnl": 0.0,
        "run_log": None,
        "total_vivek_trades": 0,
        "total_our_signals": 0,
    }
    if not os.path.exists(db_path):
        return empty
    try:
        uri = f"file:{os.path.abspath(db_path)}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row

        def rows(sql: str, params: tuple = ()) -> List[dict]:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

        open_pos = rows("SELECT * FROM p9_vivek_positions WHERE status='OPEN'")
        pending_pos = rows("SELECT * FROM p9_vivek_positions WHERE status='PENDING'")
        closed_pos = rows(
            "SELECT symbol, exit_date, exit_reason, net_pnl, holding_days, "
            "entry_price, exit_price "
            "FROM p9_vivek_positions WHERE status='CLOSED' ORDER BY exit_date DESC LIMIT 20"
        )
        realized_row = conn.execute(
            "SELECT COALESCE(SUM(net_pnl), 0.0) FROM p9_vivek_positions WHERE status='CLOSED'"
        ).fetchone()
        realized_pnl = float(realized_row[0]) if realized_row else 0.0

        total_trades = conn.execute(
            "SELECT COUNT(*) FROM p9_vivek_positions"
        ).fetchone()[0]

        shadow = rows(
            "SELECT symbol, signal_date, our_score, vivek_state "
            "FROM p9_our_shadow ORDER BY signal_date DESC LIMIT 50"
        )
        total_shadow = conn.execute(
            "SELECT COUNT(*) FROM p9_our_shadow"
        ).fetchone()[0]

        run_log_rows = rows("SELECT * FROM p9_run_log ORDER BY id DESC LIMIT 1")
        run_log = run_log_rows[0] if run_log_rows else None

        conn.close()
        return {
            "open_positions": open_pos,
            "pending_positions": pending_pos,
            "closed_positions": closed_pos,
            "our_shadow_signals": shadow,
            "realized_pnl": realized_pnl,
            "run_log": run_log,
            "total_vivek_trades": total_trades,
            "total_our_signals": total_shadow,
        }
    except Exception as exc:
        logger.warning("strategy_center: phase9.db read error: %s", exc)
        return empty


# ── rendering panels ──────────────────────────────────────────────────────────

def render_data_health() -> None:
    """Data health panel — NSE status, provider, freshness, cache."""
    ms = _load_market_status()
    phase9 = _load_phase9_data()
    run_log = phase9.get("run_log")

    is_live = ms.get("is_live", False)
    is_trading_day = ms.get("is_trading_day", False)
    status = ms.get("status", "CLOSED")
    fresh = _is_data_fresh(ms, run_log)

    if is_live and fresh:
        nse_label = "🟢 LIVE · NSE"
    elif is_live and not fresh:
        nse_label = "🔴 STALE DATA"
    elif not is_live and is_trading_day:
        nse_label = "🟠 After-Market · Last Session"
    elif status == "HOLIDAY":
        nse_label = "🔴 Holiday"
    else:
        nse_label = "⚪ MARKET CLOSED · Last Session"

    cache_exists = ms.get("_cache_exists", False)
    cache_date = ms.get("_cache_date", "—")
    universe_size = ms.get("_universe_size", 0)
    cache_str = (
        f"{universe_size:,} symbols · {cache_date}"
        if cache_exists
        else "None (will fetch on next scan)"
    )

    st.markdown(section_header("DATA HEALTH"), unsafe_allow_html=True)
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.markdown(metric_card("NSE Status", nse_label), unsafe_allow_html=True)
    with c2:
        st.markdown(metric_card("Provider", ms.get("source", "—")), unsafe_allow_html=True)
    with c3:
        st.markdown(metric_card("Last Update", ms.get("last_update", "—")), unsafe_allow_html=True)
    with c4:
        st.markdown(metric_card("Freshness", ms.get("data_age_str", "—")), unsafe_allow_html=True)
    with c5:
        st.markdown(metric_card("Cache", cache_str), unsafe_allow_html=True)


def render_strategy_status() -> None:
    """VIVEK PAPER / OUR SHADOW status badges."""
    st.markdown(section_header("STRATEGY STATUS"), unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            metric_card(
                "VIVEK V1",
                "🟢 PAPER",
                sub="Forward paper trading — positions created",
                variant="gain",
            ),
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            metric_card(
                "OUR V1",
                "🔵 SHADOW",
                sub="Signal recording only — no positions",
                variant="neutral",
            ),
            unsafe_allow_html=True,
        )


def render_signal_comparison(phase9: dict) -> None:
    """Cross-reference today's VIVEK and OUR signals from DB."""
    st.markdown(section_header("TODAY'S SIGNALS"), unsafe_allow_html=True)

    run_log = phase9.get("run_log") or {}
    today = run_log.get("run_id") or _ist_today()

    vivek_syms: Dict[str, str] = {}
    for p in phase9["pending_positions"]:
        sym = p.get("symbol", "")
        vivek_syms[sym] = p.get("vivek_signal_state") or "PENDING"
    for p in phase9["open_positions"]:
        sym = p.get("symbol", "")
        if sym not in vivek_syms:
            vivek_syms[sym] = p.get("vivek_signal_state") or "OPEN"

    our_syms: Dict[str, float] = {}
    for s in phase9["our_shadow_signals"]:
        if s.get("signal_date") == today:
            our_syms[s["symbol"]] = float(s.get("our_score") or 0)

    all_syms = sorted(set(vivek_syms) | set(our_syms))
    if not all_syms:
        st.markdown(
            empty_state(
                "📭",
                "No signals today",
                "Signals appear after the morning scan runs.",
            ),
            unsafe_allow_html=True,
        )
        return

    import pandas as pd

    table_rows = []
    for sym in all_syms:
        v = vivek_syms.get(sym, "—")
        o_score = our_syms.get(sym)
        o_str = f"BUY ({o_score:.0f})" if o_score is not None else "—"
        conf = "AGREE" if (sym in vivek_syms and sym in our_syms) else "PARTIAL"
        table_rows.append(
            {"Symbol": sym, "VIVEK": v, "OUR Score": o_str, "Confluence": conf}
        )
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)


def render_vivek_portfolio(phase9: dict) -> None:
    """Open / Pending / Closed positions + P&L summary."""
    st.markdown(section_header("VIVEK V1 — PAPER PORTFOLIO"), unsafe_allow_html=True)

    pending = phase9["pending_positions"]
    open_pos = phase9["open_positions"]
    closed = phase9["closed_positions"]
    realized = phase9["realized_pnl"]
    total_trades = phase9["total_vivek_trades"]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(metric_card("Open", str(len(open_pos))), unsafe_allow_html=True)
    with c2:
        st.markdown(
            metric_card("Pending", str(len(pending)), sub="entry tomorrow open"),
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(metric_card("Closed", str(len(closed))), unsafe_allow_html=True)
    with c4:
        pnl_variant = "gain" if realized > 0 else "loss" if realized < 0 else "neutral"
        st.markdown(
            metric_card("Realized P&L", inr(realized), variant=pnl_variant),
            unsafe_allow_html=True,
        )

    if not pending and not open_pos and not closed:
        st.markdown(
            empty_state(
                "📋",
                "No positions yet",
                "VIVEK paper positions appear after the morning scan detects a buy signal.",
            ),
            unsafe_allow_html=True,
        )
        st.caption(f"Total paper trades all-time: {total_trades}")
        return

    import pandas as pd

    if pending:
        st.markdown("**Pending Entry** _(fills at next session open)_")
        pdf = pd.DataFrame(
            [
                {
                    "Symbol": p["symbol"],
                    "Signal Date": p.get("signal_date", "—"),
                    "Stop": inr(p.get("stop")),
                    "Target": inr(p.get("target_1")),
                }
                for p in pending
            ]
        )
        st.dataframe(pdf, use_container_width=True, hide_index=True)

    if open_pos:
        st.markdown("**Open Positions**")
        odf = pd.DataFrame(
            [
                {
                    "Symbol": p["symbol"],
                    "Entry": inr(p.get("entry_price")),
                    "Market": inr(p.get("actual_market_price")),
                    "Stop": inr(p.get("stop")),
                    "Target": inr(p.get("target_1")),
                }
                for p in open_pos
            ]
        )
        st.dataframe(odf, use_container_width=True, hide_index=True)

    if closed:
        with st.expander(f"Closed positions ({len(closed)} shown, latest 20)"):
            cdf = pd.DataFrame(
                [
                    {
                        "Symbol": p["symbol"],
                        "Exit Date": p.get("exit_date", "—"),
                        "Exit Reason": p.get("exit_reason", "—"),
                        "Net P&L": inr(p.get("net_pnl")),
                        "Hold (days)": p.get("holding_days", "—"),
                    }
                    for p in closed
                ]
            )
            st.dataframe(cdf, use_container_width=True, hide_index=True)

    st.caption(f"Total paper trades all-time: {total_trades}")


def render_our_shadow(phase9: dict) -> None:
    """OUR V1 shadow signals — clearly labeled, no positions."""
    st.markdown(section_header("OUR V1 — SHADOW"), unsafe_allow_html=True)

    st.markdown(
        warn_card(
            "SHADOW ONLY — NO POSITIONS CREATED. "
            "OUR V1 signals are recorded for forward-validation only. "
            "Do not treat these as trade recommendations.",
            style="border-left: 4px solid #3b82f6;",
        ),
        unsafe_allow_html=True,
    )

    shadow = phase9["our_shadow_signals"]
    total = phase9["total_our_signals"]

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            metric_card("Total Shadow Signals", str(total)), unsafe_allow_html=True
        )
    with c2:
        avg_score = (
            sum(float(s.get("our_score") or 0) for s in shadow) / len(shadow)
            if shadow
            else 0.0
        )
        st.markdown(
            metric_card("Avg OUR Score (recent 50)", f"{avg_score:.1f}"),
            unsafe_allow_html=True,
        )

    if shadow:
        import pandas as pd

        st.markdown("**Recent Shadow Signals**")
        sdf = pd.DataFrame(
            [
                {
                    "Symbol": s["symbol"],
                    "Date": s.get("signal_date", "—"),
                    "OUR Score": f"{float(s.get('our_score') or 0):.0f}",
                    "VIVEK State": s.get("vivek_state", "—"),
                }
                for s in shadow
            ]
        )
        st.dataframe(sdf, use_container_width=True, hide_index=True)
    else:
        st.markdown(
            empty_state(
                "🔵",
                "No shadow signals yet",
                "OUR crossup signals appear after the morning scan runs.",
            ),
            unsafe_allow_html=True,
        )

    st.caption(
        "Win rate and profit factor not computed — forward validation data accumulating."
    )


# ── main entry point ──────────────────────────────────────────────────────────

def render_strategy_center() -> None:
    """Called by dashboard.py's tab_strategy block. Orchestrates all panels."""
    st.markdown(
        "<h2 style='margin-bottom:4px'>Strategy Center</h2>"
        "<p style='color:#888;margin-top:0'>"
        "Observability dashboard · Paper / Shadow · Read-only"
        "</p>",
        unsafe_allow_html=True,
    )

    render_data_health()
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)
    render_strategy_status()
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    phase9 = _load_phase9_data()
    render_signal_comparison(phase9)
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)
    render_vivek_portfolio(phase9)
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)
    render_our_shadow(phase9)
