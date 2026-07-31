#!/usr/bin/env python3
"""
dashboard.py — NSE Swing Screener · Streamlit Dashboard

8 tabs:  Home · Market · Screener · Entry · Portfolio · Journal · IPO · System

Run:  python3 -m streamlit run dashboard.py --browser.gatherUsageStats false
"""

import os
import sys
import datetime

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd

# ── Path setup ─────────────────────────────────────────────────────────────────
_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

# ── Config constants ───────────────────────────────────────────────────────────
try:
    from config import CAPITAL, MAX_POSITIONS
except Exception as _cfg_err:
    CAPITAL       = 300_000
    MAX_POSITIONS = 5
    # Surface on dashboard after page config is set (deferred warning below)

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="NSE Swing Screener",
    page_icon="▲",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── gstack Design System CSS ───────────────────────────────────────────────────
st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">

<style>
/* ── Design tokens ────────────────────────────────────────────────────── */
:root {
  --base:       #0C0C0C;
  --surface:    #141414;
  --surface-2:  #1A1A1A;
  --border:     #262626;
  --border-2:   #333333;
  --amber:      #F59E0B;
  --amber-dim:  #FBBF24;
  --amber-muted:#78350F;
  --green:      #22C55E;
  --red:        #EF4444;
  --orange:     #F97316;
  --blue:       #3B82F6;
  --zinc-400:   #A1A1AA;
  --zinc-500:   #71717A;
  --zinc-600:   #52525B;
  --text:       #E4E4E7;
  --text-dim:   #A1A1AA;
  --text-muted: #52525B;
  --radius-card: 12px;
  --radius-btn:  8px;
  --radius-pill: 9999px;
  --mono:       'JetBrains Mono', 'Courier New', monospace;
  --sans:       'DM Sans', system-ui, sans-serif;
}

/* ── Base ─────────────────────────────────────────────────────────────── */
html, body, [data-testid="stApp"] {
  background-color: var(--base) !important;
  font-family: var(--sans);
  color: var(--text);
}

/* Grain texture */
[data-testid="stApp"]::after {
  content: '';
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 9999;
  opacity: 0.03;
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noise'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noise)'/%3E%3C/svg%3E");
  background-size: 128px 128px;
}

/* ── Hide Streamlit chrome ────────────────────────────────────────────── */
#MainMenu, footer, [data-testid="stToolbar"],
[data-testid="stDecoration"], header { display: none !important; }

/* ── Sidebar background ───────────────────────────────────────────────── */
[data-testid="stSidebar"] { background: var(--surface) !important; }

/* ── Scrollbars ───────────────────────────────────────────────────────── */
::-webkit-scrollbar { width: 4px; height: 4px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--border-2); border-radius: 2px; }

/* ── Main content padding ─────────────────────────────────────────────── */
[data-testid="stAppViewContainer"] > .main > .block-container {
  padding: 1.5rem 2rem 4rem;
  max-width: 1400px;
}

/* ── Tabs ─────────────────────────────────────────────────────────────── */
[data-testid="stTabs"] [role="tablist"] {
  gap: 0;
  border-bottom: 1px solid var(--border);
}
[data-testid="stTabs"] [role="tab"] {
  font-family: var(--sans);
  font-size: 13px;
  font-weight: 500;
  color: var(--zinc-500) !important;
  padding: 8px 16px;
  border-radius: 0;
  border-bottom: 2px solid transparent;
  transition: color 150ms, border-color 150ms;
  letter-spacing: 0.02em;
  text-transform: uppercase;
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  color: var(--amber) !important;
  border-bottom-color: var(--amber);
  background: transparent;
}
[data-testid="stTabs"] [role="tab"]:hover {
  color: var(--text) !important;
}

/* ── Buttons ──────────────────────────────────────────────────────────── */
.stButton > button {
  font-family: var(--sans) !important;
  font-size: 13px !important;
  font-weight: 600 !important;
  border-radius: var(--radius-btn) !important;
  border: 1px solid var(--border) !important;
  background: var(--surface) !important;
  color: var(--text-dim) !important;
  transition: all 150ms !important;
  letter-spacing: 0.03em;
  text-transform: uppercase;
}
.stButton > button:hover {
  border-color: var(--amber) !important;
  color: var(--amber) !important;
}
.stButton > button[kind="primary"],
.stButton > button[data-testid*="primary"] {
  background: var(--amber) !important;
  color: #0C0C0C !important;
  border-color: var(--amber) !important;
  font-weight: 700 !important;
}
.stButton > button[kind="primary"]:hover {
  background: var(--amber-dim) !important;
  border-color: var(--amber-dim) !important;
  color: #0C0C0C !important;
}

/* ── Metric cards ─────────────────────────────────────────────────────── */
[data-testid="metric-container"],
[data-testid="stMetric"] {
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  padding: 14px 18px !important;
}
[data-testid="stMetricLabel"] > div {
  font-family: var(--sans) !important;
  font-size: 11px !important;
  font-weight: 500 !important;
  text-transform: uppercase !important;
  letter-spacing: 0.08em !important;
  color: var(--zinc-500) !important;
}
[data-testid="stMetricValue"] > div {
  font-family: var(--mono) !important;
  font-size: 1.4rem !important;
  font-weight: 500 !important;
  color: var(--text) !important;
  font-variant-numeric: tabular-nums;
}
[data-testid="stMetricDelta"] {
  font-family: var(--mono) !important;
  font-size: 12px !important;
}

/* ── Expanders ────────────────────────────────────────────────────────── */
[data-testid="stExpander"] {
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  background: var(--surface) !important;
}
[data-testid="stExpander"] summary {
  font-family: var(--mono) !important;
  font-size: 13px !important;
  font-weight: 500 !important;
  color: var(--text) !important;
  padding: 12px 16px !important;
}
[data-testid="stExpander"] summary:hover {
  color: var(--amber) !important;
}
[data-testid="stExpander"] .streamlit-expanderContent {
  border-top: 1px solid var(--border) !important;
  padding: 16px !important;
}

/* ── DataFrames ───────────────────────────────────────────────────────── */
[data-testid="stDataFrame"] {
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  overflow: hidden;
}
[data-testid="stDataFrame"] * {
  font-family: var(--mono) !important;
  font-size: 12px !important;
}

/* ── Inputs & sliders ─────────────────────────────────────────────────── */
[data-testid="stSlider"] [role="slider"] {
  background: var(--amber) !important;
}
[data-testid="stTextInput"] input,
[data-testid="stSelectbox"] select {
  background: var(--surface) !important;
  border-color: var(--border) !important;
  color: var(--text) !important;
  font-family: var(--sans) !important;
}

/* ── Progress bar ─────────────────────────────────────────────────────── */
[data-testid="stProgress"] > div > div {
  background: var(--amber) !important;
}
[data-testid="stProgress"] > div {
  background: var(--border) !important;
  border-radius: 4px !important;
}

/* ── Alerts ───────────────────────────────────────────────────────────── */
[data-testid="stAlert"] {
  border-radius: var(--radius-card) !important;
  border: 1px solid !important;
}
[data-testid="stAlert"][data-baseweb="notification"][kind="info"] {
  background: rgba(59,130,246,0.08) !important;
  border-color: rgba(59,130,246,0.25) !important;
}
[data-testid="stAlert"][data-baseweb="notification"][kind="warning"] {
  background: rgba(245,158,11,0.08) !important;
  border-color: rgba(245,158,11,0.25) !important;
}
[data-testid="stAlert"][data-baseweb="notification"][kind="error"] {
  background: rgba(239,68,68,0.08) !important;
  border-color: rgba(239,68,68,0.25) !important;
}
[data-testid="stAlert"][data-baseweb="notification"][kind="success"] {
  background: rgba(34,197,94,0.08) !important;
  border-color: rgba(34,197,94,0.25) !important;
}

/* ── Code blocks ──────────────────────────────────────────────────────── */
[data-testid="stCode"] pre,
.stCode pre {
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  font-family: var(--mono) !important;
  font-size: 12px !important;
  color: var(--text-dim) !important;
}

/* ── Divider ──────────────────────────────────────────────────────────── */
hr { border-color: var(--border) !important; }

/* ── Custom component classes ─────────────────────────────────────────── */

/* KPI bar */
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  padding: 14px 20px;
}
.kpi-label {
  font-family: var(--sans);
  font-size: 11px;
  font-weight: 500;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--zinc-500);
  margin-bottom: 4px;
}
.kpi-value {
  font-family: var(--mono);
  font-size: 1.5rem;
  font-weight: 500;
  color: var(--text);
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

/* Section header */
.section-header {
  font-family: var(--sans);
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--zinc-400);
  margin: 0 0 12px 0;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
}

/* Color helpers */
.c-amber  { color: var(--amber) !important; }
.c-green  { color: var(--green) !important; }
.c-red    { color: var(--red) !important; }
.c-orange { color: var(--orange) !important; }
.c-dim    { color: var(--zinc-500) !important; }
.c-text   { color: var(--text) !important; }
.c-blue   { color: var(--blue) !important; }

/* Pill badges */
.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: var(--radius-pill);
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.04em;
  line-height: 1.6;
}
.badge-buy    { background: rgba(34,197,94,0.12);  color: #4ade80; border: 1px solid rgba(34,197,94,0.25); }
.badge-watch  { background: rgba(245,158,11,0.12); color: #fbbf24; border: 1px solid rgba(245,158,11,0.25); }
.badge-skip   { background: rgba(239,68,68,0.12);  color: #f87171; border: 1px solid rgba(239,68,68,0.25); }
.badge-zone   { background: rgba(59,130,246,0.12); color: #93c5fd; border: 1px solid rgba(59,130,246,0.25); }
.badge-ok     { background: rgba(34,197,94,0.12);  color: #4ade80; border: 1px solid rgba(34,197,94,0.25); }
.badge-warn   { background: rgba(245,158,11,0.12); color: #fbbf24; border: 1px solid rgba(245,158,11,0.25); }
.badge-bad    { background: rgba(239,68,68,0.12);  color: #f87171; border: 1px solid rgba(239,68,68,0.25); }
.badge-neutral{ background: rgba(113,113,122,0.12); color: #a1a1aa; border: 1px solid rgba(113,113,122,0.25); }

/* Stat row (for signal bullets) */
.signal-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px solid var(--border);
  font-family: var(--mono);
  font-size: 12px;
}
.signal-row:last-child { border-bottom: none; }
.signal-name { color: var(--text-dim); flex: 1; }
.signal-val  { font-weight: 500; }

/* Styled table header row */
.tbl-header {
  padding: 6px 14px;
  border-bottom: 1px solid #303030;
  font-family: var(--mono);
  font-size: 10px;
  color: #52525b;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

/* Mono table value */
.mono { font-family: var(--mono) !important; font-variant-numeric: tabular-nums; }

/* Warning card */
.warn-card {
  background: rgba(245,158,11,0.06);
  border: 1px solid rgba(245,158,11,0.2);
  border-radius: var(--radius-card);
  padding: 12px 16px;
  margin-bottom: 8px;
  font-family: var(--mono);
  font-size: 12px;
  color: var(--text-dim);
}

/* Plan card */
.plan-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--amber);
  border-radius: var(--radius-card);
  padding: 14px 18px;
  margin-bottom: 10px;
  font-family: var(--sans);
  font-size: 13px;
  line-height: 1.7;
}

/* AI summary card — distinct accent + subtle gradient wash */
.ai-card {
  background: linear-gradient(90deg, rgba(245,158,11,0.06) 0%, var(--surface) 45%);
  border: 1px solid var(--border);
  border-left: 4px solid var(--amber);
  border-radius: var(--radius-card);
  padding: 16px 20px;
  margin-bottom: 10px;
  font-family: var(--sans);
  font-size: 13px;
  line-height: 1.75;
  color: var(--text);
}
.ai-card .ai-card-label {
  display: block;
  font-family: var(--mono);
  font-size: 10px;
  letter-spacing: 0.08em;
  color: var(--amber);
  margin-bottom: 8px;
  text-transform: uppercase;
}

/* Verdict pill */
.verdict-go     { color:#4ade80; background:rgba(34,197,94,0.12); border:1px solid rgba(34,197,94,0.25); }
.verdict-caution{ color:#fbbf24; background:rgba(245,158,11,0.12); border:1px solid rgba(245,158,11,0.25); }
.verdict-nogo   { color:#f87171; background:rgba(239,68,68,0.12); border:1px solid rgba(239,68,68,0.25); }
</style>
""", unsafe_allow_html=True)

# ── Cached data loaders ────────────────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)   # 5 min — intraday market data
def _load_market():
    from decision_engine import get_market_decision, get_capital_allocation
    from drawdown import get_drawdown_stats
    from journal import get_open_trades
    dd = get_drawdown_stats()
    md = get_market_decision(drawdown_stats=dd)
    trades = get_open_trades()
    hd = 0
    try:
        from notify import HOLDINGS_META
        hd = sum(m.get('allocated', 0) for m in HOLDINGS_META.values())
    except Exception as _e:
        import streamlit as _st
        # Don't silently return zero — log so operator knows allocation is wrong
        import logging
        logging.getLogger(__name__).warning("HOLDINGS_META unavailable: %s", _e)
    try:
        cap = get_capital_allocation(md, dd, trades, holdings_deployed=hd)
    except Exception as _e:
        cap = {}
        import logging
        logging.getLogger(__name__).warning("get_capital_allocation failed: %s", _e)
    return md, dd, cap

@st.cache_data(ttl=300, show_spinner=False)   # 5 min — matches _load_market TTL
def _load_breadth():
    from breadth import get_breadth_data
    return get_breadth_data()

@st.cache_data(ttl=3600, show_spinner=False)
def _load_opportunities():
    # Phase 3: pure snapshot consumer — never triggers a live scan.
    # The 9:20 AM cron (morning scan) owns snapshot freshness.
    # Returns [] if no snapshot exists; callers show a "run morning scan" message.
    from opportunity_finder import get_top_opportunities_from_snapshot
    return get_top_opportunities_from_snapshot()

@st.cache_data(ttl=300, show_spinner=False)
def _load_snapshot_meta():
    """Return latest scan metadata (freshness, age, symbol count) for UI warnings."""
    try:
        import snapshot as _snap
        return _snap.get_latest_scan()
    except Exception:
        return {}

@st.cache_data(ttl=60, show_spinner=False)
def _load_portfolio():
    from journal import get_open_trades
    return get_open_trades()

@st.cache_data(ttl=60, show_spinner=False)
def _load_stats():
    from journal import get_stats, get_all_trades
    return get_stats(), get_all_trades(limit=100)

@st.cache_data(ttl=1800, show_spinner=False)  # 30 min — IPO data is slow-moving
def _load_ipo():
    from ipo import get_ipo_data
    return get_ipo_data()

@st.cache_data(ttl=300, show_spinner=False)
def _load_health():
    from health_report import get_health_data
    return get_health_data()

@st.cache_data(ttl=3600, show_spinner=False)
def _load_mf():
    from mf_tracker import get_mf_portfolio
    return get_mf_portfolio()

@st.cache_data(ttl=300, show_spinner=False)
def _load_holdings():
    from holdings_advisor import get_all_holdings_actions
    return get_all_holdings_actions(skip_fundamentals=True)

@st.cache_data(ttl=600, show_spinner=False)
def _load_eod():
    from eod_report import get_eod_data
    return get_eod_data()


@st.cache_data(ttl=60, show_spinner=False)
def _load_crontab():
    import subprocess
    try:
        result = subprocess.run(
            ["crontab", "-l"], capture_output=True, text=True, timeout=5
        )
        return [line for line in result.stdout.splitlines() if "swing-screener-auto" in line]
    except Exception:
        return []


@st.cache_data(ttl=30, show_spinner=False)
def _load_log_tail(path, n=20):
    try:
        with open(path) as f:
            return f.readlines()[-n:]
    except Exception:
        return []

@st.cache_data(ttl=120, show_spinner=False)   # 2 min — entry is time-sensitive
def _load_entry():
    from journal import get_open_trades
    from entry_report import get_entry_confirmation
    trades = get_open_trades()
    # Reuse screener cache so entry tab only fetches live prices (fast)
    # Falls back to full scan if screener cache is empty
    cached_opps = _load_opportunities() or None
    return get_entry_confirmation(open_trades=trades, opportunities=cached_opps)

@st.cache_data(ttl=3600, show_spinner=False)
def _load_weekly():
    from weekly_review import get_weekly_stats
    return get_weekly_stats()


# ── Paper Trading Loaders ──────────────────────────────────────────────────────

@st.cache_data(ttl=30, show_spinner=False)
def _load_paper_portfolio():
    """Live paper portfolio state — positions + P&L (30s TTL)."""
    from paper_engine import get_portfolio_state, get_open_positions, get_recent_exits
    return {
        "state":     get_portfolio_state(),
        "positions": get_open_positions(),
        "exits":     get_recent_exits(limit=30),
    }

@st.cache_data(ttl=60, show_spinner=False)
def _load_paper_signals():
    """Today's signals (60s TTL)."""
    from paper_engine import get_signals_today
    return get_signals_today()

@st.cache_data(ttl=120, show_spinner=False)
def _load_rotation_advice():
    """
    Rotation advisor — scored recommendations for portfolio rotation (2 min TTL).
    Returns (ranked_positions, recommendations) or ([], []) on failure.
    """
    try:
        from paper_engine import get_open_positions
        from opportunity_finder import get_top_opportunities_from_snapshot
        from rotation_advisor import rank_portfolio, get_rotation_recommendations
        positions     = get_open_positions()
        opportunities = get_top_opportunities_from_snapshot()
        if not positions:
            return [], []
        ranked = rank_portfolio(positions)
        recs   = get_rotation_recommendations(positions, opportunities, top_n=5)
        return ranked, recs
    except Exception:
        return [], []

@st.cache_data(ttl=300, show_spinner=False)
def _load_paper_analytics():
    """Performance analytics (5 min TTL)."""
    from paper_analytics import (
        get_performance_stats, get_equity_curve, get_monthly_returns,
        get_sector_performance, get_setup_performance,
        get_learning_insights, get_exit_reason_stats, get_signal_accuracy,
    )
    from paper_risk import get_portfolio_risk_summary
    return {
        "stats":       get_performance_stats(),
        "equity":      get_equity_curve(),
        "monthly":     get_monthly_returns(),
        "sectors":     get_sector_performance(),
        "setups":      get_setup_performance(),
        "learning":    get_learning_insights(),
        "exits_by_reason": get_exit_reason_stats(),
        "signal_acc":  get_signal_accuracy(),
        "risk":        get_portfolio_risk_summary(),
    }


@st.cache_data(ttl=300, show_spinner=False)   # 5 min — aligned with market TTL
def _load_home():
    from concurrent.futures import ThreadPoolExecutor
    from decision_engine import (
        get_market_decision, get_capital_allocation,
        get_portfolio_health, build_ai_summary,
    )
    from holdings_advisor import get_all_holdings_actions
    from breadth import get_breadth_data
    from journal import get_open_trades
    from learning import get_todays_lesson
    from exit_signals import run_exit_signals
    from drawdown import get_drawdown_stats
    from plan_engine import get_todays_plan, get_risk_warnings
    from journal import get_stats

    # Fast synchronous calls first (SQLite / no network)
    dd          = get_drawdown_stats()
    stats       = get_stats()
    open_trades = get_open_trades()

    # Parallelise the three slow network calls
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_md     = ex.submit(get_market_decision, drawdown_stats=dd)
        f_hold   = ex.submit(get_all_holdings_actions, skip_fundamentals=True)
        f_breath = ex.submit(get_breadth_data)
        f_exit   = ex.submit(run_exit_signals, verbose=False)
        f_lesson = ex.submit(get_todays_lesson)

        md           = f_md.result()
        holdings     = f_hold.result()
        breadth_data = f_breath.result()
        exit_results = f_exit.result()
        lesson       = f_lesson.result()

    try:
        from notify import HOLDINGS_META as _HM
        _hd = sum(m.get('allocated', 0) for m in _HM.values())
    except Exception:
        _hd = 0

    portfolio_health = get_portfolio_health(holdings, open_trades, dd, holdings_deployed=_hd)
    capital_alloc    = get_capital_allocation(md, dd, open_trades, holdings_deployed=_hd)
    ai_summary_text  = build_ai_summary(md, holdings, exit_results, capital_alloc, breadth_data)

    # Opportunities excluded here — loaded separately via _load_opportunities() (TTL 1h)
    # to avoid re-running the 40s full-universe scan on every home tab load.
    opportunities = []

    plan     = get_todays_plan(md, capital_alloc, open_trades, exit_results,
                               opportunities, dd, stats, breadth_data)
    warnings = get_risk_warnings(md, open_trades, opportunities,
                                 portfolio_health, breadth_data)

    return {
        'plan':             plan,
        'warnings':         warnings,
        'ai_summary':       ai_summary_text,
        'lesson':           lesson,
        'capital_alloc':    capital_alloc,
        'portfolio_health': portfolio_health,
        'holdings':         holdings,
        'exit_results':     exit_results,
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def _inr(val):
    if val is None:
        return "—"
    if abs(val) >= 100_000:
        return f"₹{val/100_000:.2f}L"
    return f"₹{val:,.0f}"

def _pct(val, decimals=1):
    if val is None:
        return "—"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.{decimals}f}%"

def _age(ts_str):
    if not ts_str:
        return "—"
    try:
        dt   = datetime.datetime.fromisoformat(ts_str)
        diff = datetime.datetime.now() - dt
        mins = int(diff.total_seconds() / 60)
        if mins < 60:
            return f"{mins}m ago"
        return f"{mins//60}h {mins%60}m ago"
    except Exception:
        return "—"

def _regime_css_class(regime):
    r = (regime or "").upper()
    if "BULL" in r:
        return "c-green"
    if "BEAR" in r:
        return "c-red"
    if "SIDE" in r:
        return "c-amber"
    return "c-dim"

def _badge(text, kind="neutral"):
    return f'<span class="badge badge-{kind}">{text}</span>'

def _plotly_layout():
    return dict(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="JetBrains Mono, monospace", color="#A1A1AA", size=11),
        margin=dict(l=0, r=0, t=20, b=0),
        xaxis=dict(gridcolor="#262626", showgrid=True, zeroline=False),
        yaxis=dict(gridcolor="#262626", showgrid=True, zeroline=False),
        showlegend=False,
    )

def _signal_color(sig):
    s = (sig or "").upper()
    if s == "GO":
        return "c-green"
    if s == "CAUTIOUS":
        return "c-amber"
    return "c-red"

def _section(label):
    st.markdown(f'<div class="section-header">{label}</div>', unsafe_allow_html=True)

def _spacer(px=16):
    st.markdown(f'<div style="height:{px}px"></div>', unsafe_allow_html=True)


# ── Title bar ──────────────────────────────────────────────────────────────────

st.markdown(
    '<h1 style="font-family:\'JetBrains Mono\',monospace;font-size:1.1rem;'
    'font-weight:500;color:#F59E0B;letter-spacing:0.06em;margin:0 0 4px 0;">'
    '▲ NSE SWING SCREENER</h1>'
    f'<p style="font-family:\'DM Sans\',sans-serif;font-size:12px;color:#52525B;'
    f'margin:0 0 20px 0;letter-spacing:0.02em;">'
    f'{datetime.datetime.now().strftime("%A, %d %b %Y · %H:%M")}</p>',
    unsafe_allow_html=True,
)

# ── Load market data for KPI bar ───────────────────────────────────────────────

with st.spinner("Loading market data…"):
    try:
        market, dd, cap_alloc = _load_market()
    except Exception as e:
        market, dd, cap_alloc = {}, {}, {}
        st.warning(f"Market data unavailable: {e}")

try:
    open_trades = _load_portfolio()
except Exception:
    open_trades = []

regime     = market.get("regime", "—")
deploy_pct = market.get("capital_deploy_pct", 0) or 0
alert      = dd.get("alert_level", "NORMAL") or "NORMAL"
# Use capital allocation's authoritative cash figure (accounts for holdings + journal trades)
cash       = cap_alloc.get("cash_available")

rc  = _regime_css_class(regime)
ac  = "c-green" if alert == "NORMAL" else ("c-amber" if alert == "CAUTION" else "c-red")

k1, k2, k3, k4, k5 = st.columns(5)

def _kpi(col, label, value, css_class="c-text"):
    with col:
        st.markdown(
            f'<div class="kpi-card">'
            f'<div class="kpi-label">{label}</div>'
            f'<div class="kpi-value {css_class}">{value}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

_kpi(k1, "Market Regime",  regime,                rc)
_kpi(k2, "Deploy Size",    f"{deploy_pct:.0f}%",   "c-text")
_kpi(k3, "Open Trades",    f"{len(open_trades)} / {MAX_POSITIONS}", "c-text")
_kpi(k4, "Drawdown Alert", alert,                  ac)
_kpi(k5, "Cash",           _inr(cash),             "c-text")

_spacer(20)

# ── Tabs ───────────────────────────────────────────────────────────────────────

(tab_home, tab_market, tab_screener, tab_entry,
 tab_portfolio, tab_journal, tab_ipo, tab_paper, tab_system) = st.tabs(
    ["Home", "Market", "Screener", "Entry",
     "Portfolio", "Journal", "IPO", "📄 Paper", "System"]
)

# ════════════════════════════════════════════════════════════════════════════════
# TAB 1 — HOME (Today's plan, capital, AI summary, lesson)
# ════════════════════════════════════════════════════════════════════════════════
with tab_home:
    h_l, h_r = st.columns([2, 1], gap="large")

    with h_l:
        with st.spinner("Loading today's brief…"):
            try:
                home = _load_home()
            except Exception as e:
                home = {}
                st.error(f"Home data error: {e}")

        # ── AI Summary ───────────────────────────────────────
        ai_txt = home.get("ai_summary", "")
        if ai_txt:
            _section("AI Summary")
            st.markdown(
                f'<div class="ai-card">{ai_txt}</div>',
                unsafe_allow_html=True,
            )
            _spacer()

        # ── Today's Plan ─────────────────────────────────────
        plan = home.get("plan") or {}
        overall_action = plan.get("overall_action") or ""
        avoid_rules    = plan.get("avoid_rules") or []
        regime_lbl     = plan.get("regime") or ""
        top_sym        = plan.get("top_sym") or ""
        deploy_amt     = plan.get("deploy_amt")
        if overall_action or avoid_rules or regime_lbl:
            _section("Today's Plan")
            if overall_action:
                st.markdown(
                    f'<p style="font-family:var(--mono);font-size:13px;'
                    f'color:var(--amber);margin:0 0 10px;">{overall_action}</p>',
                    unsafe_allow_html=True,
                )
            if regime_lbl:
                deploy_txt = f" · Deploy up to ₹{deploy_amt:,.0f}" if deploy_amt is not None else ""
                st.markdown(
                    f'<div class="plan-card">Regime: <strong>{regime_lbl}</strong>{deploy_txt}'
                    + (f'<br>Watch: <strong>{top_sym}</strong>' if top_sym else '') + '</div>',
                    unsafe_allow_html=True,
                )
            if avoid_rules:
                st.markdown(
                    '<p style="font-family:var(--mono);font-size:11px;color:var(--zinc-500);'
                    'margin:8px 0 4px;">Avoid:</p>',
                    unsafe_allow_html=True,
                )
            for item in avoid_rules:
                st.markdown(
                    f'<div class="signal-row">'
                    f'<span class="signal-name">✗ {item}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            _spacer()

        # ── Risk Warnings ─────────────────────────────────────
        warnings = home.get("warnings") or []
        if warnings:
            _section("Risk Warnings")
            for w in warnings:
                if isinstance(w, str):
                    txt = w
                elif isinstance(w, tuple):
                    txt = w[1] if len(w) > 1 else str(w[0])
                else:
                    txt = w.get("message", str(w))
                st.markdown(
                    f'<div class="warn-card">⚠ {txt}</div>',
                    unsafe_allow_html=True,
                )
            _spacer()

        # ── Exit Signals ──────────────────────────────────────
        exits = home.get("exit_results") or []
        def _exit_sym(e):
            return (e.get("symbol") or
                    (e.get("trade") or {}).get("symbol") or "—")

        def _exit_rsn(e):
            rsn = e.get("exit_signals") or e.get("watch_signals") or e.get("reason") or e.get("reasons") or []
            return " | ".join(rsn) if isinstance(rsn, list) else str(rsn)

        urgent_exits = [
            e for e in exits
            if (e.get("verdict") or "").upper() in ("EXIT NOW", "EXIT")
        ]
        if urgent_exits:
            _section("Exit Signals — Action Required")
            for e in urgent_exits:
                st.error(f"**{_exit_sym(e)}** → {e.get('verdict','—')}  ·  {_exit_rsn(e)}")
            _spacer()
        elif exits:
            with st.expander(f"Exit Signals ({len(exits)} open trades)", expanded=False):
                for e in exits:
                    verd  = e.get("verdict", "—")
                    color = "c-red" if "EXIT" in (verd or "").upper() else "c-amber" if "WATCH" in (verd or "").upper() else "c-green"
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="signal-name">{_exit_sym(e)}</span>'
                        f'<span class="signal-val {color}">{verd}</span>'
                        f'<span class="signal-name">{_exit_rsn(e)}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

        # ── Today's Lesson ────────────────────────────────────
        lesson = home.get("lesson") or {}
        lesson_txt = lesson.get("body") or lesson.get("lesson") or lesson.get("text") or ""
        lesson_src = lesson.get("title") or lesson.get("source") or lesson.get("category") or ""
        if lesson_txt:
            _spacer()
            _section("Today's Lesson")
            st.markdown(
                f'<div class="plan-card" style="border-left-color:var(--blue);">'
                f'<span style="color:var(--zinc-500);font-size:11px;text-transform:uppercase;'
                f'letter-spacing:0.06em;">{lesson_src}</span><br>'
                f'{lesson_txt}'
                f'</div>',
                unsafe_allow_html=True,
            )

    with h_r:
        # ── Capital Allocation ────────────────────────────────
        cap = home.get("capital_alloc") or {}
        if cap:
            _section("Capital Allocation")
            st.metric("Max Risk / Trade",   _inr(cap.get("max_risk_per_trade")))
            st.metric("New Trade Slots",    cap.get("slots_available", "—"))
            st.metric("Max Capital Deploy", _inr(cap.get("max_capital_to_deploy")))
            st.metric("Cash Available",     _inr(cap.get("cash_available")))
            open_risk_pct = cap.get("open_risk_pct", 0) or 0
            rcolor = "c-red" if open_risk_pct > 4 else ("c-amber" if open_risk_pct > 2 else "c-green")
            st.markdown(
                f'<p class="mono" style="font-size:12px;margin-top:8px;">Open Risk: '
                f'<span class="{rcolor}">{open_risk_pct:.1f}%</span></p>',
                unsafe_allow_html=True,
            )
            for note in (cap.get("notes") or []):
                st.markdown(
                    f'<div class="warn-card">{note}</div>',
                    unsafe_allow_html=True,
                )
            _spacer()

        # ── Portfolio Health ──────────────────────────────────
        ph = home.get("portfolio_health") or {}
        if ph:
            heat = ph.get("portfolio_heat", "COOL")
            if heat == "HOT":
                _section("Portfolio Health")
                st.markdown(
                    '<span style="display:inline-block;background:rgba(239,68,68,0.12);'
                    'border:1px solid rgba(239,68,68,0.4);color:#f87171;border-radius:4px;'
                    'padding:1px 8px;font-family:var(--mono);font-size:10px;margin:-6px 0 8px;">'
                    '🔴 HOT</span>',
                    unsafe_allow_html=True,
                )
            else:
                _section("Portfolio Health")
            heat_color = "c-red" if heat == "HOT" else ("c-amber" if heat == "WARM" else "c-green")
            st.markdown(
                f'<p class="mono" style="font-size:12px;margin:0 0 10px;">'
                f'Heat: <span class="{heat_color}">{heat}</span> &nbsp;·&nbsp; '
                f'Div Score: {ph.get("diversification_score", "—")}/100</p>',
                unsafe_allow_html=True,
            )
            st.metric("Cash %",         f'{ph.get("cash_pct", 0):.1f}%')
            st.metric("Open Risk %",    f'{ph.get("open_risk_pct", 0):.2f}%')
            st.metric("Concentration",  ph.get("sector_concentration", "—"))
            corr_warn = ph.get("correlation_warning")
            if corr_warn:
                st.warning(corr_warn)
            _spacer()

        # ── Holdings Review (summary) ─────────────────────────
        try:
            holdings = home.get("holdings") or _load_holdings() or []
            if holdings:
                _section("Holdings Actions")
                action_counts = {}
                for h in holdings:
                    a = h.get("action", "HOLD")
                    action_counts[a] = action_counts.get(a, 0) + 1
                for action, cnt in sorted(action_counts.items()):
                    color = "c-red" if action in ("EXIT", "REDUCE") else ("c-amber" if action in ("WATCH", "ADD") else "c-green")
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="signal-name">{action}</span>'
                        f'<span class="signal-val {color}">{cnt} stock{"s" if cnt > 1 else ""}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
        except Exception as _he:
            st.caption(f"Holdings summary unavailable: {_he}")
# ════════════════════════════════════════════════════════════════════════════════
with tab_market:
    col_main, col_side = st.columns([2, 1], gap="large")

    with col_main:
        _section("Market Regime")
        nifty_price  = market.get("nifty_price")
        vix          = market.get("vix")

        r1, r2, r3 = st.columns(3)
        with r1:
            st.metric("Nifty 50", f"{nifty_price:,.0f}" if nifty_price else "—")
        with r2:
            st.metric("India VIX", f"{vix:.1f}" if vix else "—",
                      "HIGH" if (vix or 0) > 20 else ("LOW" if (vix or 0) < 12 else None))
        with r3:
            rs = market.get("regime_score")
            st.metric("Regime Score", f"{rs:.0f}" if isinstance(rs, (int, float)) else (rs or "—"))

        deploy_reasons = market.get("deploy_reasons") or []
        if deploy_reasons:
            _spacer()
            _section("Deployment Reasoning")
            for reason in deploy_reasons:
                st.markdown(
                    f'<div class="signal-row"><span class="signal-name">→ {reason}</span></div>',
                    unsafe_allow_html=True,
                )

        signals = market.get("regime_signals") or market.get("signals") or []
        if signals:
            _spacer()
            _section("Regime Signals")
            for s in signals:
                if isinstance(s, dict):
                    label = s.get("label") or s.get("name", "Signal")
                    score = s.get("score", 0)
                    sc    = "c-green" if score > 0 else ("c-red" if score < 0 else "c-dim")
                    sign  = "+" if score > 0 else ""
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="signal-name">{label}</span>'
                        f'<span class="signal-val {sc}">{sign}{score}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        f'<div class="signal-row"><span class="signal-name">{s}</span></div>',
                        unsafe_allow_html=True,
                    )

        # ── Holdings Review ───────────────────────────────────
        _spacer()
        try:
            holdings = _load_holdings() or []
            if holdings:
                _section("Long-Term Holdings")
                h_rows = []
                for h in holdings:
                    h_rows.append({
                        "Symbol":  h.get("symbol", "—"),
                        "Action":  h.get("action", "—"),
                        "Score":   str(h.get("score", "—")),
                        "Reason":  str(h.get("reason") or h.get("why") or "—"),
                    })
                try:
                    st.dataframe(pd.DataFrame(h_rows), use_container_width=True, hide_index=True)
                except Exception as df_err:
                    st.warning(f"Table render error: {df_err}")
                    st.json(h_rows[:5])
            else:
                st.info("No holdings loaded. Add `HOLDINGS` to config.py to enable.")
        except Exception as e:
            st.warning(f"Holdings unavailable: {e}")

    with col_side:
        _section("Market Breadth")
        try:
            breadth = _load_breadth()
            bscore  = breadth.get("breadth_score", 0)
            bgrade  = breadth.get("breadth_label") or breadth.get("grade", "—")
            pos_sec = breadth.get("positive_sectors", 0)
            tot_sec = breadth.get("total_sectors", 0)

            st.metric("Breadth Score", f"{bscore:.0f} / 100")
            st.metric("Grade", bgrade)
            st.metric("Positive Sectors", f"{pos_sec} / {tot_sec}")

            sec_ret = breadth.get("sector_returns") or {}
            if sec_ret:
                sec_df = pd.DataFrame(
                    [{"Sector": k, "Return %": round(v, 2)} for k, v in sec_ret.items()]
                ).sort_values("Return %", ascending=True)
                fig = px.bar(
                    sec_df, x="Return %", y="Sector", orientation="h",
                    color="Return %",
                    color_continuous_scale=["#EF4444", "#262626", "#22C55E"],
                    height=300,
                )
                fig.update_layout(**_plotly_layout(), coloraxis_showscale=False)
                fig.update_traces(marker_line_width=0)
                st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.warning(f"Breadth data unavailable: {e}")

        _spacer()
        _section("Drawdown")
        ddpct    = dd.get("drawdown_pct", 0) or 0
        max_dd   = dd.get("max_drawdown_pct")
        size_mul = dd.get("size_multiplier", 1.0) or 1.0

        d1, d2 = st.columns(2)
        with d1:
            st.metric("Current DD", _pct(ddpct))
        with d2:
            st.metric("Max DD", _pct(max_dd) if max_dd is not None else "—")
        st.metric("Size Multiplier", f"{size_mul:.2f}×")

        consec = dd.get("consecutive_losses", 0) or 0
        if consec >= 2:
            st.markdown(
                f'<div class="warn-card">⚠ {consec} consecutive losses — reduce size.</div>',
                unsafe_allow_html=True,
            )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 3 — SCREENER
# ════════════════════════════════════════════════════════════════════════════════
with tab_screener:
    hdr_l, hdr_r = st.columns([3, 1])

    with hdr_l:
        _section("Top Opportunities")

    with hdr_r:
        if st.button("Refresh", key="btn_run_scan", use_container_width=True, type="secondary"):
            _load_opportunities.clear()
            _load_snapshot_meta.clear()

    # ── Snapshot age banner ──────────────────────────────────────────────────
    _meta = _load_snapshot_meta()
    if _meta.get("scan_time"):
        _age_label = _meta.get("freshness", "unknown")
        _sym_count = _meta.get("symbol_count", "—")
        _scan_ts   = _meta["scan_time"][:16].replace("T", " ")
        if _age_label == "stale":
            st.warning(
                f"⚠️ Snapshot is **stale** (last scan: {_scan_ts}, {_sym_count} symbols). "
                "Run the morning scan or wait for the 9:20 AM cron job.",
                icon=None,
            )
        elif _age_label == "warning":
            st.info(
                f"🕐 Snapshot is **{_age_label}** — last scan: {_scan_ts} ({_sym_count} symbols).",
                icon=None,
            )
        else:
            st.caption(f"📸 Snapshot: {_scan_ts} · {_sym_count} symbols · {_age_label}")
    else:
        st.warning(
            "⚠️ No snapshot found. Run the morning scan first (or wait for the 9:20 AM cron).",
            icon=None,
        )

    try:
        opps = _load_opportunities() or []
    except Exception as e:
        opps = []
        st.error(f"Screener error: {e}")

    if opps:
        f1, f2, f3, f4 = st.columns([1, 1, 1, 2])
        with f1:
            min_score = st.slider("Min Score", 40, 100, 40, key="scr_min_score")
        with f2:
            setup_types = sorted({o.get("setup_type", "—") for o in opps if o.get("setup_type")})
            sel_setup   = st.selectbox("Setup Type", ["All"] + setup_types, key="scr_setup_type")
        with f3:
            sort_by = st.selectbox("Sort By", ["Score ↓", "R:R ↓", "Confidence ↓"], key="scr_sort_by")
        with f4:
            search = st.text_input("Search symbol or name", value="", key="screener_sym_search",
                                   placeholder="e.g. RELIANCE or Amara Raja").strip().upper()

        flt2_c1, flt2_c2, flt2_c3, flt2_c4, flt2_c5, flt2_c6 = st.columns(6)

        with flt2_c1:
            from config import SECTOR_MAP as _SM
            all_sectors = ["All"] + sorted(_SM.keys())
            sector_filter = st.selectbox("Sector", all_sectors, key="scr_sector")

        with flt2_c2:
            risk_filter = st.selectbox("Risk Level", ["All", "Low", "Medium", "High"], key="scr_risk")

        with flt2_c3:
            min_conf = st.slider("Min Confidence", 0, 90, 0, 5, key="scr_conf")

        with flt2_c4:
            min_vol = st.selectbox("Min Volume", ["Any", ">1.3×", ">2.0×", ">3.0×"], key="scr_vol")

        with flt2_c5:
            ipo_age_filter = st.selectbox(
                "IPO Age",
                ["All", ">90d (established)", "30–90d", "<30d (new listing)"],
                key="scr_ipo_age",
                help="Filter by approximate listing age. Based on first available candle in 80-day window.",
            )

        with flt2_c6:
            pattern_filter = st.selectbox(
                "Pattern",
                [
                    "All", "🔺 Ascending Triangle", "📈 Stoch Crossover",
                    "🔨 Hammer", "🌅 Morning Star",
                    "🪖 Three White Soldiers", "🕯 Bullish Engulfing",
                ],
                key="scr_pattern",
            )

        filtered = [
            o for o in opps
            if (o.get("score", 0) or 0) >= min_score
            and (sel_setup == "All" or o.get("setup_type") == sel_setup)
            and (not search or search in (o.get("symbol") or "").upper()
                 or search in (o.get("company_name") or "").upper())
        ]
        if sector_filter != "All":
            filtered = [o for o in filtered if o.get("sector") == sector_filter]
        if risk_filter != "All":
            filtered = [o for o in filtered if o.get("risk_level") == risk_filter]
        if min_conf > 0:
            filtered = [o for o in filtered if (o.get("confidence_pct") or 0) >= min_conf]
        vol_thresholds = {"Any": 0.0, ">1.3×": 1.3, ">2.0×": 2.0, ">3.0×": 3.0}
        min_vol_val = vol_thresholds.get(min_vol, 0.0)
        if min_vol_val > 0:
            filtered = [o for o in filtered if (o.get("vol_ratio") or 0) >= min_vol_val]
        if ipo_age_filter != "All":
            if ipo_age_filter == ">90d (established)":
                filtered = [o for o in filtered if (o.get("ipo_age_days") or 0) >= 90]
            elif ipo_age_filter == "30–90d":
                filtered = [o for o in filtered if 30 <= (o.get("ipo_age_days") or 0) < 90]
            elif ipo_age_filter == "<30d (new listing)":
                filtered = [o for o in filtered if (o.get("ipo_age_days") or 0) < 30]
        _pattern_map = {"🔺 Ascending Triangle": "Ascending Triangle", "📈 Stoch Crossover": "Stoch Crossover"}
        _candle_map  = {
            "🔨 Hammer": "hammer",
            "🌅 Morning Star": "morning_star",
            "🪖 Three White Soldiers": "three_white_soldiers",
            "🕯 Bullish Engulfing": "bullish_engulfing",
        }
        if pattern_filter != "All":
            if pattern_filter in _candle_map:
                _cp = _candle_map[pattern_filter]
                filtered = [o for o in filtered if _cp in (o.get("candlestick_patterns") or [])]
            else:
                _pat = _pattern_map.get(pattern_filter, "")
                filtered = [o for o in filtered if _pat in (o.get("patterns") or [])]

        def _score_grade_label(score_val):
            if score_val >= 90:
                return "A+"
            if score_val >= 85:
                return "A"
            if score_val >= 75:
                return "B+"
            if score_val >= 70:
                return "B"
            return "C"

        sort_key = {
            "Score ↓":      lambda x: -(x.get("score", 0) or 0),
            "R:R ↓":        lambda x: -(x.get("rr_ratio", 0) or 0),
            "Confidence ↓": lambda x: -(x.get("confidence_pct", 0) or 0),
        }.get(sort_by, lambda x: -(x.get("score", 0) or 0))
        filtered = sorted(filtered, key=sort_key)

        _count_suffix = (
            f' &nbsp;·&nbsp; {pattern_filter}' if pattern_filter != "All"
            else f' &nbsp;·&nbsp; Score ≥ {min_score}'
        )
        st.markdown(
            f'<p class="mono" style="font-size:11px;color:#52525b;margin:4px 0 4px;">'
            f'Showing {len(filtered)} of {len(opps)} stocks{_count_suffix}</p>'
            f'<p style="font-size:10px;color:#3f3f46;margin:0 0 14px;font-style:italic;line-height:1.6;">'
            f'<span style="color:#52525b;">ps —</span> '
            f'Hold days: &nbsp;'
            f'<span style="color:#71717a;">3–7d</span> = very strong trend (ADX &gt; 45) &nbsp;·&nbsp; '
            f'<span style="color:#71717a;">5–12d</span> = strong trend (ADX &gt; 35) &nbsp;·&nbsp; '
            f'<span style="color:#71717a;">10–18d</span> = moderate trend (ADX &gt; 25) &nbsp;·&nbsp; '
            f'<span style="color:#71717a;">15–25d</span> = early / developing trend (ADX ≤ 25)'
            f'</p>',
            unsafe_allow_html=True,
        )

        for opp in filtered:
            sym      = opp.get("symbol", "—")
            score    = opp.get("score", 0) or 0
            setup    = opp.get("setup_type") or "—"
            conf     = opp.get("confidence_pct") or 0
            ezone_lo = opp.get("entry_zone_low")
            ezone_hi = opp.get("entry_zone_high")
            adx      = opp.get("adx") or 0
            vol_ratio = opp.get("vol_ratio") or 0
            ret_1m   = opp.get("ret_1m") or 0
            stop_p   = opp.get("stop")
            rr       = opp.get("rr_ratio")
            hold_str = opp.get("expected_holding_days") or ""
            hold_days_short = hold_str.split(" ")[0] if hold_str else "—"
            ipo_age  = opp.get("ipo_age_days")

            # IPO age bucket label and warning flag
            if ipo_age is not None and ipo_age < 30:
                ipo_tag = "🆕 New"
                ipo_warn = True
            elif ipo_age is not None and ipo_age < 90:
                ipo_tag = "📅 30–90d"
                ipo_warn = False
            else:
                ipo_tag  = None
                ipo_warn = False

            score_color = (
                "var(--green)" if score >= 85
                else "var(--amber)" if score >= 70
                else "var(--red)"
            )
            grade_label = _score_grade_label(score)
            grade_emoji = "🟢" if score >= 85 else ("🟡" if score >= 70 else "🔴")
            risk_lv = opp.get("risk_level", "Medium")
            risk_emoji = "🟢" if risk_lv == "Low" else ("🟡" if risk_lv == "Medium" else "🔴")
            sector_str = opp.get("sector") or "Other"
            co_name    = opp.get("company_name") or ""
            co_str     = f"  ·  {co_name}" if co_name else ""
            ipo_tag_str = f"  ·  {ipo_tag}" if ipo_tag else ""
            expander_title = f"{grade_emoji} {sym}{co_str}  ·  {grade_label} ({score})  ·  {setup}  ·  {risk_emoji} {risk_lv} Risk  ·  {sector_str}{ipo_tag_str}"

            with st.expander(expander_title, expanded=False):
                if ipo_warn:
                    st.warning(
                        f"⚠️ **New listing** (~{ipo_age}d old) — limited price history. "
                        "Treat indicators with caution; confirm on NSEIndia before entry.",
                        icon=None,
                    )
                st.markdown(
                    f'<div style="height:3px;background:var(--border);border-radius:2px;margin-bottom:14px;">'
                    f'<div style="height:3px;width:{min(score,100)}%;background:{score_color};border-radius:2px;"></div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                score_ema = opp.get('score_ema', 0)
                score_rsi = opp.get('score_rsi', 0)
                score_vol = opp.get('score_vol', 0)
                score_adx = opp.get('score_adx', 0)
                score_rs = opp.get('score_rs', 0)

                def _bar(label, val, max_val, color="#F59E0B"):
                    pct = int(val / max_val * 100) if max_val > 0 else 0
                    filled = int(pct / 5)
                    empty = 20 - filled
                    icon = "✅" if val >= max_val * 0.8 else ("⚠️" if val >= max_val * 0.5 else "❌")
                    return (
                        f'<div style="display:flex;align-items:center;gap:8px;margin:3px 0;font-family:JetBrains Mono,monospace;font-size:11px;">'
                        f'<span style="color:#a1a1aa;width:52px;text-align:right;">{label}</span>'
                        f'<span style="color:{color};">{"█" * filled}<span style="color:#3f3f46;">{"░" * empty}</span></span>'
                        f'<span style="color:#71717a;">{val}/{max_val}</span>'
                        f'<span>{icon}</span>'
                        f'</div>'
                    )

                days_bo = opp.get('days_since_breakout')
                days_str = f"{days_bo}d ago" if days_bo else "—"

                _bd_candles = opp.get("candlestick_patterns") or []
                _bd_candle_meta = {
                    'hammer': ('🔨', 'Hammer'), 'bullish_engulfing': ('🕯', 'Bullish Engulfing'),
                    'inside_bar': ('📦', 'Inside Bar'), 'nr7': ('📊', 'NR7'),
                    'breakout_52w': ('🚀', '52W Breakout'), 'breakout_20d': ('⚡', '20D Break'),
                    'shooting_star': ('⭐', 'Shooting Star'), 'doji': ('〰', 'Doji'),
                    'dragonfly_doji': ('🐉', 'Dragonfly Doji'), 'morning_star': ('🌅', 'Morning Star'),
                    'three_white_soldiers': ('🪖', 'Three White Soldiers'),
                    'bullish_harami': ('🤰', 'Bullish Harami'), 'piercing_line': ('🗡', 'Piercing Line'),
                }
                _bd_candle_html = ""
                if _bd_candles:
                    _bd_candle_html = (
                        '<span style="float:right;color:#06b6d4;font-size:10px;">'
                        + ' &nbsp;'.join(
                            f'{_bd_candle_meta.get(p, ("🕯", p))[0]} {_bd_candle_meta.get(p, ("", p))[1]}'
                            for p in _bd_candles
                        )
                        + '</span>'
                    )

                st.markdown(
                    f'<div style="background:#0f0f0f;border:1px solid #262626;border-radius:8px;padding:10px 14px;margin:10px 0 12px;">'
                    f'<p style="color:#52525b;font-size:10px;margin:0 0 6px;letter-spacing:0.06em;">COMPONENT BREAKDOWN{_bd_candle_html}</p>'
                    + _bar("EMA", score_ema, 25)
                    + _bar("RSI", score_rsi, 20)
                    + _bar("Volume", score_vol, 20)
                    + _bar("ADX", score_adx, 20)
                    + _bar("RS", score_rs, 15)
                    + f'<p style="color:#52525b;font-size:10px;margin:6px 0 0;">Uptrend streak: <span style="color:#a1a1aa;">{days_str}</span></p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                hdr1, hdr2, hdr3, hdr4, hdr5 = st.columns([1, 1, 1, 1, 2])
                with hdr1:
                    grade = grade_label
                    st.metric("Score", f"{score} ({grade})")
                with hdr2:
                    st.metric("Confidence", f"{conf}%")
                with hdr3:
                    st.metric("Setup", setup)
                with hdr4:
                    st.metric("Hold", hold_days_short)
                with hdr5:
                    vol_label = f"{vol_ratio:.1f}×" if vol_ratio else "—"
                    vol_badge = (
                        "🔥 Exceptional" if vol_ratio >= 3.0
                        else ("🔵 High" if vol_ratio >= 2.0
                        else ("✅ Above Avg" if vol_ratio >= 1.3
                        else "⚪ Normal"))
                    )
                    trend_badge = (
                        "⚡ Very Strong" if adx >= 40
                        else ("💪 Strong" if adx >= 30
                        else ("📈 Moderate" if adx >= 20
                        else "〰 Weak"))
                    )
                    st.markdown(
                        f'<p class="mono" style="font-size:11px;color:#71717a;margin:16px 0 0;">'
                        f'ADX {adx:.0f} {trend_badge} &nbsp;|&nbsp; '
                        f'Vol {vol_label} {vol_badge} &nbsp;|&nbsp; '
                        f'RS {ret_1m:+.1f}% vs Nifty</p>',
                        unsafe_allow_html=True,
                    )
                    st.markdown(
                        f'<p style="font-size:10px;color:#52525b;margin:2px 0 0;">'
                        f'📂 {sector_str} &nbsp;·&nbsp; ⏱ Breakout {days_str} ago</p>',
                        unsafe_allow_html=True,
                    )
                    # Pattern badges (chart patterns — amber)
                    _opp_patterns = opp.get("patterns") or []
                    if _opp_patterns:
                        _pat_icons = {"Ascending Triangle": "🔺", "Stoch Crossover": "📈"}
                        _pat_html = " &nbsp;".join(
                            f'<span style="background:#1c1c1c;border:1px solid #F59E0B;color:#F59E0B;'
                            f'border-radius:4px;padding:1px 7px;font-size:10px;">'
                            f'{_pat_icons.get(p,"📊")} {p}</span>'
                            for p in _opp_patterns
                        )
                        st.markdown(f'<p style="margin:4px 0 0;">{_pat_html}</p>', unsafe_allow_html=True)

                    # Candlestick badges (teal — distinct from chart patterns)
                    _opp_candles = opp.get("candlestick_patterns") or []
                    if _opp_candles:
                        _candle_meta = {
                            'hammer':               ('🔨', 'Hammer'),
                            'bullish_engulfing':    ('🕯', 'Bullish Engulfing'),
                            'inside_bar':           ('📦', 'Inside Bar'),
                            'nr7':                  ('📊', 'NR7'),
                            'breakout_52w':         ('🚀', '52W Breakout'),
                            'breakout_20d':         ('⚡', '20D Break'),
                            'shooting_star':        ('⭐', 'Shooting Star'),
                            'doji':                 ('〰', 'Doji'),
                            'dragonfly_doji':       ('🐉', 'Dragonfly Doji'),
                            'morning_star':         ('🌅', 'Morning Star'),
                            'three_white_soldiers': ('🪖', 'Three White Soldiers'),
                            'bullish_harami':       ('🤰', 'Bullish Harami'),
                            'piercing_line':        ('🗡', 'Piercing Line'),
                        }
                        _cndl_html = " &nbsp;".join(
                            f'<span style="background:#0c1c1f;border:1px solid #06b6d4;color:#06b6d4;'
                            f'border-radius:4px;padding:1px 7px;font-size:10px;">'
                            f'{_candle_meta.get(p, ("🕯", p))[0]} {_candle_meta.get(p, ("", p))[1]}</span>'
                            for p in _opp_candles
                        )
                        st.markdown(f'<p style="margin:4px 0 0;">{_cndl_html}</p>', unsafe_allow_html=True)

                st.markdown('<hr style="border:none;border-top:1px solid #262626;margin:10px 0;">', unsafe_allow_html=True)

                r2c1, r2c2, r2c3 = st.columns(3)
                with r2c1:
                    zone_str = f"₹{ezone_lo:,.0f} – ₹{ezone_hi:,.0f}" if ezone_lo and ezone_hi else "—"
                    st.metric("Entry Zone", zone_str)
                with r2c2:
                    live_p = opp.get("current_price") or opp.get("live_price")
                    st.metric("Live Price", f"₹{live_p:,.2f}" if live_p else "—")
                with r2c3:
                    stop_pct = -((stop_p - ezone_lo) / ezone_lo * 100) if (stop_p and ezone_lo) else None
                    st.metric("Stop", f"₹{stop_p:,.0f} ({stop_pct:.1f}%)" if stop_pct is not None else (f"₹{stop_p:,.0f}" if stop_p else "—"))

                st.markdown('<hr style="border:none;border-top:1px solid #262626;margin:10px 0;">', unsafe_allow_html=True)

                t1_p  = opp.get("target_1")
                t2_p  = opp.get("target_2")
                t3_p  = opp.get("target_3")
                rr_t1 = opp.get("rr_t1") or rr
                rr_t2 = opp.get("rr_t2") or rr
                rr_t3 = opp.get("rr_t3")
                risk_u = opp.get("risk_per_unit")

                tc1, tc2, tc3, tc4 = st.columns(4)
                with tc1:
                    risk_str = f"₹{risk_u:,.0f}" if risk_u else "—"
                    st.metric("Risk / Unit", risk_str)
                with tc2:
                    t1_pct = ((t1_p / ezone_lo) - 1) * 100 if (t1_p and ezone_lo) else None
                    t1_str = f"₹{t1_p:,.0f} (+{t1_pct:.1f}%)" if t1_pct else (f"₹{t1_p:,.0f}" if t1_p else "—")
                    st.metric(f"Target 1  [R:R 1:{rr_t1:.1f}]", t1_str)
                with tc3:
                    t2_pct = ((t2_p / ezone_lo) - 1) * 100 if (t2_p and ezone_lo) else None
                    t2_str = f"₹{t2_p:,.0f} (+{t2_pct:.1f}%)" if t2_pct else (f"₹{t2_p:,.0f}" if t2_p else "—")
                    st.metric(f"Target 2  [R:R 1:{rr_t2:.1f}]", t2_str)
                with tc4:
                    t3_pct = ((t3_p / ezone_lo) - 1) * 100 if (t3_p and ezone_lo) else None
                    t3_str = f"₹{t3_p:,.0f} (+{t3_pct:.1f}%)" if t3_pct else "—"
                    rr_t3_label = f"[R:R 1:{rr_t3:.1f}]" if rr_t3 else ""
                    st.metric(f"Target 3  {rr_t3_label}".strip(), t3_str)

                why = opp.get("why_narrative") or []
                if why:
                    bullets = why if isinstance(why, list) else [why]
                    narrative = "  ".join(str(b) for b in bullets)
                    st.markdown(
                        f'<p style="font-size:12px;color:#a1a1aa;margin:10px 0 4px;line-height:1.7;">{narrative}</p>',
                        unsafe_allow_html=True,
                    )

                fail = opp.get("why_fail") or []
                if fail:
                    risk_bullets = "  ·  ".join(str(b) for b in fail)
                    st.markdown(
                        f'<p style="font-size:11px;color:#f87171;margin:4px 0;line-height:1.6;">⚠ {risk_bullets}</p>',
                        unsafe_allow_html=True,
                    )

                close_30d = opp.get('close_30d', [])
                close_30d_dates = opp.get('close_30d_dates', [])
                if len(close_30d) >= 5:
                    spark_color = '#22c55e' if close_30d[-1] >= close_30d[0] else '#ef4444'
                    x_vals = close_30d_dates if len(close_30d_dates) == len(close_30d) else list(range(len(close_30d)))
                    fig_spark = go.Figure(go.Scatter(
                        x=x_vals,
                        y=close_30d, mode='lines',
                        line=dict(color=spark_color, width=1.5),
                        fill='tozeroy',
                        fillcolor=f'rgba({"34,197,94" if spark_color == "#22c55e" else "239,68,68"},0.07)',
                        hovertemplate='%{x}<br>₹%{y:,.2f}<extra></extra>',
                    ))
                    fig_spark.update_layout(
                        height=80, margin=dict(l=0, r=0, t=4, b=0),
                        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                        xaxis=dict(visible=False), yaxis=dict(visible=False),
                        showlegend=False,
                        hoverlabel=dict(bgcolor='#1c1c1c', font_size=11, font_color='#e4e4e7'),
                    )
                    st.markdown('<p style="font-size:10px;color:#52525b;margin:8px 0 2px;">30-DAY PRICE</p>', unsafe_allow_html=True)
                    st.plotly_chart(fig_spark, use_container_width=True, config={"displayModeBar": False})
    else:
        st.info("No opportunities loaded. Click **Run Full Scan** to fetch today's candidates.")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 4 — ENTRY CONFIRMATION
# ════════════════════════════════════════════════════════════════════════════════
@st.fragment
def _render_entry_tab():
    e_hdr_l, e_hdr_r = st.columns([3, 1])
    with e_hdr_l:
        _section("Entry Confirmation — 9:50 AM Zone Check")
    with e_hdr_r:
        if st.button("🔄 Refresh Entry", key="btn_refresh_entry", use_container_width=True):
            _load_entry.clear()
            st.session_state["entry_last_refreshed"] = datetime.datetime.now()
            st.rerun()  # inside @st.fragment → only reruns this fragment, no gray screen
        _last_ref = st.session_state.get("entry_last_refreshed")
        if _last_ref:
            _mins = int((datetime.datetime.now() - _last_ref).total_seconds() // 60)
            _ago = "just now" if _mins <= 0 else f"{_mins} min ago"
            st.markdown(
                f'<p class="mono" style="font-size:10px;color:#52525b;'
                f'margin:4px 0 0;text-align:center;">⏱ Last refreshed: {_ago}</p>',
                unsafe_allow_html=True,
            )

    try:
        with st.spinner("Loading entry data…"):
            entry_data = _load_entry() or {}
        if entry_data and not st.session_state.get("entry_last_refreshed"):
            st.session_state["entry_last_refreshed"] = datetime.datetime.now()
    except Exception as e:
        entry_data = {}
        st.error(f"Entry confirmation error: {e}")

    if entry_data:
        # Overall signal bar
        sig        = entry_data.get("overall_signal", "—")
        sizing_pct = entry_data.get("sizing_pct", 0)
        reasons    = entry_data.get("reasons") or []
        nifty_now  = entry_data.get("nifty_now") or {}
        gen_at     = entry_data.get("generated_at", "—")

        sig_color = _signal_color(sig)
        st.markdown(
            f'<p style="font-family:var(--mono);font-size:13px;margin:0 0 12px;">'
            f'Generated: {gen_at} &nbsp;|&nbsp; '
            f'<span class="{sig_color}">SIGNAL: {sig}</span>'
            f' &nbsp;|&nbsp; Sizing: {sizing_pct:.0f}%</p>',
            unsafe_allow_html=True,
        )

        if nifty_now.get("price"):
            nchg = nifty_now.get("chg_from_prev_close", 0) or 0
            st.markdown(
                f'<p style="font-family:var(--mono);font-size:12px;color:var(--zinc-500);margin:0 0 12px;">'
                f'Nifty: {nifty_now["price"]:,.2f} '
                f'({("+" if nchg >= 0 else "")}{nchg:.2f}%)</p>',
                unsafe_allow_html=True,
            )

        if reasons:
            for r in reasons:
                st.markdown(
                    f'<div class="signal-row"><span class="signal-name">→ {r}</span></div>',
                    unsafe_allow_html=True,
                )
            _spacer()

        # Open position alerts
        open_alerts = entry_data.get("open_alerts") or []
        if open_alerts:
            _section("Open Position Alerts")
            for a in open_alerts:
                sym     = a.get("symbol", "—")
                chg_pct = a.get("chg_pct", 0) or 0
                flag    = a.get("flag", "—")
                st.warning(f"**{sym}**: {flag}  ({chg_pct:+.1f}% from entry)")
            _spacer()

        # Group: Entry Ready
        groups     = entry_data.get("groups") or {}
        en_ready   = groups.get("entry_ready") or []
        expired    = groups.get("expired") or []
        wait_grp   = groups.get("wait") or []
        watch_grp  = groups.get("watch") or []

        # Stats row
        stats_e = entry_data.get("stats") or {}
        if stats_e:
            sc1, sc2, sc3, sc4, sc5 = st.columns(5)
            with sc1: st.metric("Scanned",     stats_e.get("universe_scanned", "—"))
            with sc2: st.metric("Qualified",   stats_e.get("qualified", 0))
            with sc3: st.metric("Entry Ready", stats_e.get("entry_ready", 0))
            with sc4: st.metric("Wait",        stats_e.get("wait", 0))
            with sc5: st.metric("Watch",       stats_e.get("watch", 0))
            _spacer()

        def _opp_card(o, group_label):
            sym      = o.get("symbol", "—")
            score    = o.get("score", 0) or 0
            verdict  = o.get("action_group") or o.get("verdict", "—")
            price    = o.get("current_price")
            zone_lo  = o.get("zone_low")
            zone_hi  = o.get("zone_high")
            adx      = o.get("adx") or 0
            vol_ratio = o.get("vol_ratio") or 0
            ret_1m   = o.get("ret_1m") or 0
            stop_p   = o.get("stop")
            rr       = o.get("rr_ratio")
            conf     = o.get("confidence_pct") or 0
            setup    = o.get("setup_type", "—")
            hold_str = o.get("expected_holding_days") or ""
            hold_days_short = hold_str.split(" ")[0] if hold_str else "—"

            badge_map = {
                "ENTRY_READY": "zone", "EXPIRED": "bad",
                "WAIT": "watch", "WATCH": "neutral", "SKIP": "skip",
            }
            badge_kind = badge_map.get(verdict, "neutral")

            with st.expander(
                f"{sym}  [{score}/100]  {setup}  — {verdict}",
                expanded=False,
            ):
                hdr1, hdr2, hdr3, hdr4, hdr5 = st.columns([1, 1, 1, 1, 2])
                with hdr1:
                    grade = "A+" if score >= 90 else ("A" if score >= 80 else ("B+" if score >= 70 else "B"))
                    st.metric("Score", f"{score} ({grade})")
                with hdr2:
                    st.metric("Confidence", f"{conf}%")
                with hdr3:
                    st.metric("Setup", setup)
                with hdr4:
                    st.metric("Hold", hold_days_short)
                with hdr5:
                    trend_label = (
                        "Very Strong" if adx >= 40 else
                        "Strong" if adx >= 30 else
                        "Moderate" if adx >= 20 else "Weak"
                    )
                    vol_label = f"{vol_ratio:.1f}×" if vol_ratio else "—"
                    st.markdown(
                        f'<p class="mono" style="font-size:11px;color:#71717a;margin:16px 0 0;">'
                        f'ADX {adx:.0f} · {trend_label} Trend &nbsp;|&nbsp; '
                        f'Vol {vol_label} Avg &nbsp;|&nbsp; '
                        f'RS {ret_1m:+.1f}% vs Nifty</p>',
                        unsafe_allow_html=True,
                    )

                st.markdown('<hr style="border:none;border-top:1px solid #262626;margin:10px 0;">', unsafe_allow_html=True)

                r2c1, r2c2, r2c3 = st.columns(3)
                with r2c1:
                    zone_str = f"₹{zone_lo:,.0f} – ₹{zone_hi:,.0f}" if zone_lo and zone_hi else "—"
                    st.metric("Entry Zone", zone_str)
                with r2c2:
                    live_p = o.get("current_price") or o.get("live_price")
                    st.metric("Live Price", f"₹{live_p:,.2f}" if live_p else "—")
                with r2c3:
                    stop_pct = -((stop_p - zone_lo) / zone_lo * 100) if (stop_p and zone_lo) else None
                    st.metric("Stop", f"₹{stop_p:,.0f} ({stop_pct:.1f}%)" if stop_pct is not None else (f"₹{stop_p:,.0f}" if stop_p else "—"))

                st.markdown('<hr style="border:none;border-top:1px solid #262626;margin:10px 0;">', unsafe_allow_html=True)

                t1_p  = o.get("target_1")
                t2_p  = o.get("target_2")
                t3_p  = o.get("target_3")
                rr_t1 = o.get("rr_t1") or rr
                rr_t2 = o.get("rr_t2") or rr
                rr_t3 = o.get("rr_t3")
                risk_u = o.get("risk_per_unit")

                tc1, tc2, tc3, tc4 = st.columns(4)
                with tc1:
                    risk_str = f"₹{risk_u:,.0f}" if risk_u else "—"
                    st.metric("Risk / Unit", risk_str)
                with tc2:
                    t1_pct = ((t1_p / zone_lo) - 1) * 100 if (t1_p and zone_lo) else None
                    t1_str = f"₹{t1_p:,.0f} (+{t1_pct:.1f}%)" if t1_pct else (f"₹{t1_p:,.0f}" if t1_p else "—")
                    st.metric(f"Target 1  [R:R 1:{rr_t1:.1f}]", t1_str)
                with tc3:
                    t2_pct = ((t2_p / zone_lo) - 1) * 100 if (t2_p and zone_lo) else None
                    t2_str = f"₹{t2_p:,.0f} (+{t2_pct:.1f}%)" if t2_pct else (f"₹{t2_p:,.0f}" if t2_p else "—")
                    st.metric(f"Target 2  [R:R 1:{rr_t2:.1f}]", t2_str)
                with tc4:
                    t3_pct = ((t3_p / zone_lo) - 1) * 100 if (t3_p and zone_lo) else None
                    t3_str = f"₹{t3_p:,.0f} (+{t3_pct:.1f}%)" if t3_pct else "—"
                    rr_t3_label = f"[R:R 1:{rr_t3:.1f}]" if rr_t3 else ""
                    st.metric(f"Target 3  {rr_t3_label}".strip(), t3_str)

                why = o.get("why_narrative") or []
                if why:
                    bullets = why if isinstance(why, list) else [why]
                    st.markdown(
                        f'<p style="font-size:12px;color:#a1a1aa;margin:10px 0 4px;line-height:1.7;">'
                        + "  ".join(str(b) for b in bullets) + "</p>",
                        unsafe_allow_html=True,
                    )

                fail = o.get("why_fail") or []
                if fail:
                    risk_bullets = "  ·  ".join(str(b) for b in fail)
                    st.markdown(
                        f'<p style="font-size:11px;color:#f87171;margin:4px 0;line-height:1.6;">⚠ {risk_bullets}</p>',
                        unsafe_allow_html=True,
                    )

        if en_ready:
            with st.expander(f"✅ Entry Ready ({len(en_ready)})  — IN ZONE right now. Run pretrade check before entering.", expanded=False):
                for o in en_ready:
                    _opp_card(o, "ENTRY_READY")
            _spacer()

        if expired:
            with st.expander(f"⏰ Expired — Price Past T1 ({len(expired)})", expanded=False):
                for o in expired:
                    _opp_card(o, "EXPIRED")
            _spacer()

        if wait_grp:
            with st.expander(f"⏳ Wait — Above Zone ({len(wait_grp)})", expanded=False):
                for o in wait_grp:
                    _opp_card(o, "WAIT")
            _spacer()

        if watch_grp:
            with st.expander(f"👁 Watch — Not Yet In Zone ({len(watch_grp)})", expanded=False):
                for o in watch_grp:
                    _opp_card(o, "WATCH")

        # Sector leaders
        sector_leaders = entry_data.get("sector_leaders") or []
        if sector_leaders:
            _spacer()
            _section("Sector Leaders")
            for item in sector_leaders:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    sector, count = item[0], item[1]
                    syms  = item[2] if len(item) > 2 else []
                    syms_str = ", ".join(syms[:4]) if syms else ""
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="signal-name">{sector}</span>'
                        f'<span class="signal-val">{count} setup{"s" if count > 1 else ""}</span>'
                        f'<span class="signal-name c-dim">{syms_str}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

    else:
        st.info(
            "Entry confirmation not yet loaded. Click **Refresh Entry** or wait for the "
            "9:50 AM automated report."
        )

with tab_entry:
    _render_entry_tab()


# ════════════════════════════════════════════════════════════════════════════════
# TAB 5 — PORTFOLIO (Open positions + EOD live MTM)
# ════════════════════════════════════════════════════════════════════════════════
with tab_portfolio:
    p_l, p_r = st.columns([2, 1], gap="large")

    with p_l:
        _section("Open Positions")
        try:
            trades = _load_portfolio()
        except Exception as e:
            trades = []
            st.error(f"Portfolio load error: {e}")

        if not trades:
            st.info("No open trades. Use `python3 journal_cli.py add` to log a trade.")
        else:
            risk_total = 0.0
            alerts_list = []

            # Header
            st.markdown(
                '<div style="display:grid;grid-template-columns:1.2fr 1fr 1fr 1fr 0.6fr 0.8fr 1.4fr 1fr;"'
                ' class="tbl-header">'
                '<span>Symbol</span><span>Entry</span><span>Stop</span><span>T1</span>'
                '<span>Qty</span><span>Risk</span><span>Setup</span><span>Date</span>'
                '</div>',
                unsafe_allow_html=True,
            )
            for idx, t in enumerate(trades):
                entry  = t.get("entry_price") or 0
                stop_l = t.get("stop_loss") or 0
                shares = t.get("shares") or 0
                t1     = t.get("target_1")
                sym    = t.get("symbol", "—")
                risk   = t.get("risk_taken") or 0
                setup  = t.get("setup_type") or t.get("pattern_name") or "—"
                ed     = t.get("entry_date", "—")
                risk_total += risk

                pct_to_stop = ((entry - stop_l) / entry * 100) if entry and stop_l else None
                pct_to_t1   = ((t1 - entry)    / entry * 100) if t1 and entry else None

                flags = []
                if pct_to_stop is not None and pct_to_stop < 5:
                    flags.append("⚠ Tight Stop")
                if pct_to_t1 is not None and pct_to_t1 < 3:
                    flags.append("★ Near T1")
                if flags:
                    alerts_list.append((sym, flags))

                row_bg = "#141414" if idx % 2 == 0 else "#0f0f0f"
                st.markdown(
                    f'<div style="display:grid;grid-template-columns:1.2fr 1fr 1fr 1fr 0.6fr 0.8fr 1.4fr 1fr;'
                    f'padding:11px 14px;border-bottom:1px solid #1a1a1a;background:{row_bg};align-items:center;">'
                    f'<span style="font-weight:600;font-size:13px;">{sym}</span>'
                    f'<span class="mono" style="font-size:12px;">₹{entry:,.2f}</span>'
                    f'<span class="mono" style="font-size:12px;color:#f87171;">₹{stop_l:,.2f}</span>'
                    f'<span class="mono" style="font-size:12px;color:#4ade80;">{"₹"+f"{t1:,.2f}" if t1 else "—"}</span>'
                    f'<span class="mono" style="font-size:12px;">{shares}</span>'
                    f'<span class="mono" style="font-size:12px;color:#fbbf24;">{_inr(risk)}</span>'
                    f'<span style="font-size:11px;color:#a1a1aa;">{setup}</span>'
                    f'<span class="mono" style="font-size:11px;color:#52525b;">{ed}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            for sym, flags in alerts_list:
                st.warning(f"**{sym}**: {' | '.join(flags)}")

            st.markdown(
                f'<p class="mono" style="font-size:12px;color:var(--zinc-500);margin-top:8px;">'
                f'Positions: {len(trades)} / {MAX_POSITIONS} &nbsp;·&nbsp; Risk deployed: {_inr(risk_total)}'
                f'</p>',
                unsafe_allow_html=True,
            )

        # ── Long-term Holdings ───────────────────────────────
        _spacer(20)
        _section("Long-term Holdings")
        try:
            from notify import HOLDINGS_META
            holdings_data = _load_holdings()
            # Build lookup: symbol → holdings_advisor result (price, unrealised_pct, action)
            ha_lookup = {h.get("symbol", ""): h for h in (holdings_data or [])}

            h_rows = []
            h_total_invested   = 0.0
            h_total_curr_val   = 0.0
            h_total_unrealised = 0.0
            for sym, meta in HOLDINGS_META.items():
                allocated   = meta.get("allocated", 0)
                shares      = meta.get("shares", 0)
                entry_price = meta.get("entry_price", 0)
                ha          = ha_lookup.get(sym, {})
                live_price  = ha.get("price")
                unr_pct     = ha.get("unrealised_pct")
                action      = ha.get("action", "—")
                invested    = entry_price * shares
                curr_val    = live_price * shares if live_price else None
                pnl         = (live_price - entry_price) * shares if live_price else None
                h_total_invested += invested
                if curr_val is not None:
                    h_total_curr_val   += curr_val
                    h_total_unrealised += (pnl or 0)
                h_rows.append({
                    "Symbol":     sym,
                    "Qty":        shares,
                    "Avg Cost":   f"₹{entry_price:,.2f}",
                    "CMP":        f"₹{live_price:,.2f}" if live_price else "—",
                    "Invested":   _inr(invested),
                    "Curr Value": _inr(curr_val) if curr_val is not None else "—",
                    "P&L":        (f"{'+'if pnl>=0 else ''}₹{pnl:,.0f}" if pnl is not None else "—"),
                    "Action":     action,
                    # raw values for color logic
                    "_pnl_raw":   pnl,
                    "_pct_raw":   ((live_price - entry_price) / entry_price * 100)
                                  if (live_price and entry_price) else None,
                })
            if h_rows:
                # Custom styled table (no st.dataframe)
                st.markdown(
                    '<div style="display:grid;grid-template-columns:1.2fr 0.5fr 1fr 1fr 1fr 1fr 1fr 0.7fr 1fr;"'
                    ' class="tbl-header">'
                    '<span>Symbol</span><span>Qty</span><span>Avg Cost</span><span>CMP</span>'
                    '<span>Invested</span><span>Curr Value</span><span>P&L</span><span>%</span><span>Action</span>'
                    '</div>',
                    unsafe_allow_html=True,
                )
                for idx2, row in enumerate(h_rows):
                    sym_r    = row["Symbol"]
                    pnl_v    = row["_pnl_raw"]
                    pct_v    = row["_pct_raw"]
                    action_v = row["Action"]
                    pnl_col  = "#4ade80" if (pnl_v or 0) >= 0 else "#f87171"
                    pct_str  = (f'{"+" if pct_v >= 0 else ""}{pct_v:.1f}%' if pct_v is not None else "—")
                    pct_col  = "#4ade80" if (pct_v or 0) >= 0 else "#f87171"
                    pnl_str  = row["P&L"]
                    act_col  = (
                        "#4ade80" if action_v in ("ADD", "BUY") else
                        "#f87171" if "EXIT" in (action_v or "") else
                        "#fbbf24" if action_v in ("WATCH", "REDUCE") else
                        "#a1a1aa"
                    )
                    row_bg = "#141414" if idx2 % 2 == 0 else "#0f0f0f"
                    st.markdown(
                        f'<div style="display:grid;grid-template-columns:1.2fr 0.5fr 1fr 1fr 1fr 1fr 1fr 0.7fr 1fr;'
                        f'padding:11px 14px;border-bottom:1px solid #1a1a1a;background:{row_bg};align-items:center;">'
                        f'<span style="font-weight:600;font-size:13px;">{sym_r}</span>'
                        f'<span class="mono" style="font-size:12px;">{row["Qty"]}</span>'
                        f'<span class="mono" style="font-size:12px;color:#a1a1aa;">{row["Avg Cost"]}</span>'
                        f'<span class="mono" style="font-size:12px;">{row["CMP"]}</span>'
                        f'<span class="mono" style="font-size:12px;color:#71717a;">{row["Invested"]}</span>'
                        f'<span class="mono" style="font-size:12px;">{row["Curr Value"]}</span>'
                        f'<span class="mono" style="font-size:12px;color:{pnl_col};">{pnl_str}</span>'
                        f'<span class="mono" style="font-size:12px;color:{pct_col};">{pct_str}</span>'
                        f'<span style="font-size:11px;font-weight:500;color:{act_col};">{action_v}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                unr_color = "c-green" if h_total_unrealised >= 0 else "c-red"
                st.markdown(
                    f'<p class="mono" style="font-size:12px;color:var(--zinc-500);margin-top:6px;">'
                    f'Holdings: {len(h_rows)} stocks &nbsp;·&nbsp; Invested: {_inr(h_total_invested)}'
                    f' &nbsp;·&nbsp; Curr Value: {_inr(h_total_curr_val)}'
                    f' &nbsp;·&nbsp; P&L: <span class="{unr_color}">'
                    f'{"+" if h_total_unrealised >= 0 else ""}₹{h_total_unrealised:,.0f}</span>'
                    f'</p>',
                    unsafe_allow_html=True,
                )
        except Exception as he:
            st.warning(f"Holdings load error: {he}")

        # ── Mutual Funds ──────────────────────────────────────
        _spacer(20)
        _section("Mutual Funds")
        if st.button("Refresh NAV", key="btn_mf_refresh", use_container_width=False):
            _load_mf.clear()
            st.rerun()
        try:
            with st.spinner("Loading NAV data…"):
                mf_data = _load_mf() or {}
            mf_funds = mf_data.get("funds") or []
            if mf_funds:
                mf_rows = []
                for f in mf_funds:
                    pnl     = f.get("pnl")
                    pnl_pct = f.get("pnl_pct")
                    curr    = f.get("current_value")
                    nav     = f.get("nav")
                    mf_rows.append({
                        "Fund":        f["name"],
                        "Avg NAV":     f"₹{f['avg_nav']:,.2f}",
                        "Latest NAV":  f"₹{nav:,.2f}" if nav else "—",
                        "Units":       f"{f['units']:,.3f}",
                        "Invested":    _inr(f["invested"]),
                        "Curr Value":  _inr(curr) if curr is not None else "—",
                        "P&L":         (f"{'+'if pnl>=0 else ''}₹{pnl:,.0f}" if pnl is not None else "—"),
                        "%":           _pct(pnl_pct) if pnl_pct is not None else "—",
                        "SIP/mo":      _inr(f["sip_amount"]) if f.get("sip_amount") else "—",
                    })
                st.dataframe(pd.DataFrame(mf_rows), use_container_width=True, hide_index=True)

                t_inv  = mf_data.get("total_invested", 0)
                t_curr = mf_data.get("total_current",  0)
                t_pnl  = mf_data.get("total_pnl",      0)
                t_pct  = mf_data.get("total_pnl_pct",  0)
                sip    = mf_data.get("monthly_sip",     0)
                nd     = mf_data.get("nav_date", "")
                pnl_color = "c-green" if t_pnl >= 0 else "c-red"
                st.markdown(
                    f'<p class="mono" style="font-size:12px;color:var(--zinc-500);margin-top:6px;">'
                    f'{len(mf_funds)} funds &nbsp;·&nbsp; Invested: {_inr(t_inv)}'
                    f' &nbsp;·&nbsp; Curr Value: {_inr(t_curr)}'
                    f' &nbsp;·&nbsp; P&L: <span class="{pnl_color}">{"+" if t_pnl>=0 else ""}₹{t_pnl:,.0f}'
                    f' ({t_pct:+.2f}%)</span>'
                    f' &nbsp;·&nbsp; SIP/mo: {_inr(sip)}'
                    f'{"  &nbsp;·&nbsp; NAV date: " + nd if nd else ""}'
                    f'</p>',
                    unsafe_allow_html=True,
                )
                if mf_data.get("error"):
                    st.caption(f"⚠ NAV unavailable for: {mf_data['error']}")
            else:
                st.info("No MF data loaded. Click **Refresh NAV** to fetch.")
        except Exception as mfe:
            st.warning(f"MF load error: {mfe}")

        # ── Live MTM (EOD data) ───────────────────────────────
        _spacer(20)
        _section("Live MTM P&L (End-of-Day)")
        if st.button("🔄 Refresh EOD Data", key="btn_eod_refresh", use_container_width=False):
            _load_eod.clear()
            st.session_state["eod_loaded"] = True

        eod: dict = {}
        if st.session_state.get("eod_loaded"):
            with st.spinner("Fetching closing prices…"):
                try:
                    eod = _load_eod() or {}
                except Exception as e:
                    eod = {}
                    st.session_state["eod_loaded"] = False   # reset so button works again
                    st.error(f"EOD data error: {e}")
        else:
            st.caption("Click **🔄 Refresh EOD Data** to load today's closing prices and MTM P&L.")

        eod_positions = eod.get("positions") or []
        if eod_positions:
            total_mtm = eod.get("total_mtm", 0) or 0
            mtm_color = "c-green" if total_mtm >= 0 else "c-red"

            st.markdown(
                f'<p class="mono" style="font-size:14px;margin:0 0 12px;">'
                f'Total MTM: <span class="{mtm_color}">{_inr(total_mtm)}</span>'
                f' ({("+" if total_mtm >= 0 else "")}{total_mtm/CAPITAL*100:.2f}%)'
                f'</p>',
                unsafe_allow_html=True,
            )

            mtm_rows = []
            for pos in eod_positions:
                sym       = pos.get("symbol", "—")
                day_chg   = pos.get("day_chg", 0) or 0
                mtm_pnl   = pos.get("mtm_pnl", 0) or 0
                mtm_pct   = pos.get("mtm_pct", 0) or 0
                pct_stop  = pos.get("pct_to_stop")
                pct_t1    = pos.get("pct_to_t1") or pos.get("pct_to_target1")
                near_stop = pos.get("near_stop", False)
                near_t1   = pos.get("near_target", False)
                close     = pos.get("close")
                flags_mtm = []
                if near_stop:
                    flags_mtm.append("⚠ STOP WATCH")
                if near_t1:
                    flags_mtm.append("★ T1 WATCH")
                mtm_rows.append({
                    "Symbol":     sym,
                    "Close":      f"₹{close:,.2f}" if close else "—",
                    "Day %":      f"{day_chg:+.2f}%",
                    "MTM P&L":    f"₹{mtm_pnl:+,.0f}",
                    "MTM %":      f"{mtm_pct:+.2f}%",
                    "→ Stop %":   f"{pct_stop:.1f}%" if pct_stop is not None else "—",
                    "→ T1 %":     f"{pct_t1:.1f}%"  if pct_t1  is not None else "—",
                    "Flags":      " ".join(flags_mtm),
                })
            try:
                st.dataframe(pd.DataFrame(mtm_rows), use_container_width=True, hide_index=True)
            except Exception as df_err:
                st.warning(f"Table render error: {df_err}")
                st.json(mtm_rows[:5])
        elif trades:
            # Show per-trade status — price may be unavailable for IPOs pending listing
            for t in trades:
                sym    = t.get("symbol", "—")
                entry  = t.get("entry_price", 0)
                shares = t.get("shares", 0)
                setup  = t.get("setup_type") or "—"
                st.markdown(
                    f'<div class="signal-row">'
                    f'<span class="signal-name">{sym}</span>'
                    f'<span class="signal-val c-dim">{setup} · ₹{entry:,.2f} × {shares} sh · Price not yet available</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            st.caption("Live prices unavailable — yfinance may not have data for IPO/unlisted stocks yet.")

    with p_r:
        # ── Nifty + VIX from EOD ─────────────────────────────
        if eod:
            nifty_eod = eod.get("nifty") or {}
            vix_eod   = eod.get("vix")
            if nifty_eod:
                _section("Market Close")
                nc = nifty_eod.get("day_chg", 0) or 0
                st.metric("Nifty Close",
                          f"{nifty_eod['close']:,.2f}" if nifty_eod.get("close") else "—",
                          f"{nc:+.2f}%")
                if vix_eod:
                    st.metric("VIX", f"{vix_eod:.1f}")
                _spacer()

        # ── Watchlist Movers ──────────────────────────────────
        top_gainers = eod.get("top_gainers") or []
        top_losers  = eod.get("top_losers")  or []
        if top_gainers or top_losers:
            _section("Watchlist Movers")
            if top_gainers:
                st.markdown(
                    '<p class="mono" style="font-size:11px;color:var(--green);'
                    'text-transform:uppercase;letter-spacing:0.05em;margin:0 0 4px;">Top Gainers</p>',
                    unsafe_allow_html=True,
                )
                for g in top_gainers[:5]:
                    chg = g.get("day_chg", 0) or 0
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="signal-name">{g.get("symbol","—")}</span>'
                        f'<span class="signal-val c-green">{chg:+.2f}%</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            if top_losers:
                _spacer(8)
                st.markdown(
                    '<p class="mono" style="font-size:11px;color:var(--red);'
                    'text-transform:uppercase;letter-spacing:0.05em;margin:0 0 4px;">Top Losers</p>',
                    unsafe_allow_html=True,
                )
                for lo in top_losers[:5]:
                    chg = lo.get("day_chg", 0) or 0
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="signal-name">{lo.get("symbol","—")}</span>'
                        f'<span class="signal-val c-red">{chg:+.2f}%</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            _spacer()

        # ── Tomorrow's Actions ────────────────────────────────
        if eod_positions:
            _section("Tomorrow's Action Plan")
            for pos in eod_positions:
                sym       = pos.get("symbol", "—")
                near_stop = pos.get("near_stop", False)
                near_t1   = pos.get("near_target", False)
                if near_stop:
                    st.markdown(
                        f'<div class="warn-card">⚠ <strong>{sym}</strong>: Watch for stop hit</div>',
                        unsafe_allow_html=True,
                    )
                elif near_t1:
                    st.markdown(
                        f'<div class="warn-card" style="border-color:rgba(34,197,94,0.3);">'
                        f'★ <strong>{sym}</strong>: Consider partial exit at T1</div>',
                        unsafe_allow_html=True,
                    )
            if not any(p.get("near_stop") or p.get("near_target") for p in eod_positions):
                st.markdown(
                    '<p style="font-size:12px;color:var(--zinc-500);">No urgent actions — hold current positions.</p>',
                    unsafe_allow_html=True,
                )
        elif trades:
            st.markdown(
                '<p style="font-size:12px;color:var(--zinc-500);">Load EOD data to see tomorrow\'s action plan.</p>',
                unsafe_allow_html=True,
            )

        # ── All-time stats ────────────────────────────────────
        all_time = eod.get("all_time") or {}
        if all_time:
            _spacer()
            _section("All-Time Performance")
            st.metric("Total Trades", all_time.get("total_trades", 0))
            wr  = all_time.get("win_rate_pct") or all_time.get("win_rate", 0)
            pnl = all_time.get("total_pnl", 0)
            avg_r = all_time.get("avg_r")
            st.metric("Win Rate",    f"{wr:.1f}%")
            st.metric("Total P&L",   _inr(pnl))
            if avg_r is not None:
                st.metric("Avg R",   f"{avg_r:.2f}R")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 6 — JOURNAL
# ════════════════════════════════════════════════════════════════════════════════
with tab_journal:
    try:
        stats, all_trades = _load_stats()
    except Exception as e:
        stats, all_trades = {}, []
        st.error(f"Journal load error: {e}")

    _section("Performance Stats")

    s1, s2, s3, s4, s5 = st.columns(5)
    with s1:
        wr = stats.get("win_rate_pct", 0) or 0
        st.metric("Win Rate", f"{wr:.1f}%")
    with s2:
        ar = stats.get("avg_r")
        st.metric("Avg R", f"{ar:.2f}R" if ar is not None else "—")
    with s3:
        pf = stats.get("profit_factor")
        if pf is None:
            pf_str = "—"
        elif pf == float("inf"):
            pf_str = "✨ No losses"
        else:
            pf_str = f"{pf:.2f}"
        st.metric("Profit Factor", pf_str,
                  help="Gross profit ÷ gross loss. 'No losses' means every closed trade was a winner so far.")
    with s4:
        st.metric("Total Trades", stats.get("total_trades", 0))
    with s5:
        dd_pct = stats.get("max_drawdown_pct", 0) or 0
        st.metric("Max Drawdown", _pct(-dd_pct))

    # ── Equity curve ─────────────────────────────────────────
    _spacer(20)
    closed = [t for t in all_trades if t.get("status") == "CLOSED" and t.get("pnl") is not None]
    if closed:
        closed_sorted = sorted(closed, key=lambda t: t.get("exit_date") or "")
        cum_pnl  = 0.0
        curve_rows = []
        for t in closed_sorted:
            cum_pnl += t.get("pnl") or 0
            curve_rows.append({
                "Date":    t.get("exit_date", "—"),
                "Cum PnL": round(cum_pnl, 2),
                "Symbol":  t.get("symbol", ""),
                "PnL":     t.get("pnl", 0),
            })

        eq_df = pd.DataFrame(curve_rows)
        _section("Equity Curve")

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=eq_df["Date"], y=eq_df["Cum PnL"],
            fill="tozeroy",
            fillcolor="rgba(245,158,11,0.06)",
            mode="none",
            hoverinfo="skip",
        ))
        fig.add_trace(go.Scatter(
            x=eq_df["Date"], y=eq_df["Cum PnL"],
            mode="lines+markers",
            line=dict(color="#F59E0B", width=2),
            marker=dict(
                size=6,
                color=["#22C55E" if p >= 0 else "#EF4444" for p in eq_df["PnL"]],
                line=dict(width=1.5, color="#0C0C0C"),
            ),
            hovertemplate="%{x}<br><b>₹%{y:,.0f}</b><extra></extra>",
        ))
        fig.add_hline(y=0, line_dash="dot", line_color="#262626", line_width=1)
        layout = _plotly_layout()
        layout.update(height=280, yaxis=dict(gridcolor="#262626", tickprefix="₹"))
        fig.update_layout(**layout)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No closed trades yet — equity curve will appear once you close your first trade.")

    # ── Trade log ─────────────────────────────────────────────
    _spacer(8)
    _section("Trade Log")
    if all_trades:
        log_rows = []
        for t in all_trades[:30]:
            pnl   = t.get("pnl")
            r_mul = t.get("r_multiple")
            log_rows.append({
                "Symbol": t.get("symbol", "—"),
                "Setup":  t.get("setup_type") or t.get("pattern_name") or "—",
                "Entry":  f"₹{t.get('entry_price', 0):,.2f}",
                "Exit":   f"₹{t.get('exit_price', 0):,.2f}" if t.get("exit_price") else "—",
                "P&L":    f"₹{pnl:+,.0f}"  if pnl   is not None else "—",
                "R":      f"{r_mul:+.2f}R"  if r_mul is not None else "—",
                "Status": t.get("status", "—"),
                "Date":   t.get("exit_date") or t.get("entry_date", "—"),
            })
        try:
            st.dataframe(pd.DataFrame(log_rows), use_container_width=True, hide_index=True)
        except Exception as df_err:
            st.warning(f"Table render error: {df_err}")
            st.json(log_rows[:5])
    else:
        st.info("No trades in journal yet.")

    # ── Setup breakdown ───────────────────────────────────────
    breakdown = stats.get("setup_breakdown") or {}
    if breakdown:
        _spacer(8)
        _section("By Setup Type")
        bd_rows = []
        for setup_name, data in breakdown.items():
            bd_rows.append({
                "Setup":    setup_name,
                "Trades":   data.get("trades", 0),
                "Wins":     data.get("wins", 0),
                "Win Rate": f"{data.get('win_rate', 0):.0f}%",
                "Avg R":    f"{data.get('expectancy_r', 0):.2f}R" if data.get("expectancy_r") is not None else "—",
            })
        try:
            st.dataframe(pd.DataFrame(bd_rows), use_container_width=True, hide_index=True)
        except Exception as df_err:
            st.warning(f"Table render error: {df_err}")
            st.json(bd_rows[:5])

    # ── Streaks & milestones ──────────────────────────────────
    max_win_streak  = stats.get("max_win_streak", 0) or 0
    max_loss_streak = stats.get("max_loss_streak", 0) or 0
    cur_streak      = stats.get("current_streak", 0) or 0
    if max_win_streak or max_loss_streak:
        _spacer(8)
        _section("Streaks")
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            st.metric("Max Win Streak",   max_win_streak)
        with sc2:
            st.metric("Max Loss Streak",  max_loss_streak)
        with sc3:
            streak_label = f"{abs(cur_streak)} {'wins' if cur_streak > 0 else 'losses'}"
            st.metric("Current Streak",   streak_label)

    # ── Weekly Review ─────────────────────────────────────────
    _spacer(20)
    _section("Weekly Review")
    if st.button("Load Weekly Stats", key="btn_load_weekly", use_container_width=False):
        _load_weekly.clear()
        st.session_state["weekly_loaded"] = True

    if st.session_state.get("weekly_loaded"):
        try:
            wk = _load_weekly() or {}
        except Exception as e:
            wk = {}
            st.session_state["weekly_loaded"] = False   # reset so button works again
            st.warning(f"Weekly stats unavailable: {e}")
    else:
        wk = {}

    if wk:
        # Nifty benchmark
        nifty_bench = wk.get("nifty_benchmark") or {}
        if nifty_bench:
            _spacer()
            _section("Nifty Benchmark")
            nb1, nb2, nb3, nb4 = st.columns(4)
            with nb1:
                st.metric("Nifty Close",    f"{nifty_bench.get('latest_close', '—'):,.2f}" if nifty_bench.get("latest_close") else "—")
            with nb2:
                wp = nifty_bench.get("week_pct")
                st.metric("Week Return",    f"{wp:+.2f}%" if wp is not None else "—")
            with nb3:
                mp = nifty_bench.get("month_pct")
                st.metric("Month Return",   f"{mp:+.2f}%" if mp is not None else "—")
            with nb4:
                fp = nifty_bench.get("fy_pct")
                st.metric("FY Return",      f"{fp:+.2f}%" if fp is not None else "—")

        # STCG tax estimate
        stcg = wk.get("stcg") or {}
        if stcg:
            _spacer()
            _section("Indian Tax Estimate (STCG @ 20%)")
            t1c, t2c, t3c = st.columns(3)
            with t1c:
                gross = stcg.get("gross_profit", 0)
                st.metric("FY Gross Profit", _inr(gross))
            with t2c:
                net_stcg = stcg.get("net_stcg", 0)
                st.metric("Net STCG",        _inr(net_stcg))
            with t3c:
                tax_est = stcg.get("estimated_tax", 0) or 0
                st.metric("Tax Estimate",    _inr(tax_est))
            if (stcg.get("net_stcg") or 0) < 0:
                st.info("Net STCG negative — carry forward applicable.")

        # Weekly P&L
        week_pnl       = wk.get("week_pnl")
        _week_trades   = wk.get("week_trades", 0)
        week_trade_cnt = len(_week_trades) if isinstance(_week_trades, list) else (_week_trades or 0)
        week_wins      = wk.get("week_wins", 0)
        if week_trade_cnt:
            _spacer()
            _section("This Week")
            wc1, wc2, wc3 = st.columns(3)
            with wc1: st.metric("Trades",  week_trade_cnt)
            with wc2: st.metric("Wins",    week_wins)
            with wc3: st.metric("P&L",     _inr(week_pnl) if week_pnl is not None else "—")

        # Monthly breakdown
        monthly = wk.get("monthly_pnl") or {}
        if monthly:
            _spacer()
            _section("Monthly P&L")
            months_sorted = sorted(monthly.items())[-6:]
            mo_df = pd.DataFrame(
                [{"Month": k, "P&L (₹)": v} for k, v in months_sorted]
            )
            fig_m = px.bar(
                mo_df, x="Month", y="P&L (₹)",
                color="P&L (₹)",
                color_continuous_scale=["#EF4444", "#262626", "#22C55E"],
                height=200,
            )
            fig_m.update_layout(**_plotly_layout(), coloraxis_showscale=False)
            fig_m.update_traces(marker_line_width=0)
            st.plotly_chart(fig_m, use_container_width=True)

        # Best/worst trade
        best  = wk.get("best_trade") or {}
        worst = wk.get("worst_trade") or {}
        if best or worst:
            bc, wc_col = st.columns(2)
            with bc:
                if best:
                    st.markdown(
                        f'<p class="mono" style="font-size:12px;color:var(--green);">'
                        f'★ Best: {best.get("symbol","—")} +₹{best.get("pnl",0):,.0f}'
                        f'</p>',
                        unsafe_allow_html=True,
                    )
            with wc_col:
                if worst:
                    st.markdown(
                        f'<p class="mono" style="font-size:12px;color:var(--red);">'
                        f'✗ Worst: {worst.get("symbol","—")} ₹{worst.get("pnl",0):,.0f}'
                        f'</p>',
                        unsafe_allow_html=True,
                    )

        # Lessons from journal
        lessons = wk.get("lessons") or []
        if lessons:
            _spacer()
            _section("Journal Lessons")
            for item in lessons[:5]:
                if isinstance(item, dict):
                    txt = item.get("lesson") or item.get("body") or str(item)
                    src = item.get("symbol") or item.get("source") or ""
                    display = f'<strong>{src}</strong>: {txt}' if src else txt
                else:
                    display = str(item)
                st.markdown(
                    f'<div class="plan-card" style="border-left-color:var(--blue);">{display}</div>',
                    unsafe_allow_html=True,
                )

    else:
        st.info("Click **Load Weekly Stats** to fetch the weekly review (requires closed trades).")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 7 — IPO
# ════════════════════════════════════════════════════════════════════════════════
with tab_ipo:
    _section("IPO Tracker")

    try:
        ipo_data = _load_ipo() or {}
    except Exception as e:
        ipo_data = {}
        st.error(f"IPO data unavailable: {e}")

    mainboard = [i for i in ipo_data.get("mainboard", [])
                 if i.get("status", "").strip().lower() != "closed"]
    sme       = [i for i in ipo_data.get("sme", [])
                 if i.get("status", "").strip().lower() != "closed"]
    recent    = ipo_data.get("recent", [])

    def _action_color(rec):
        r = (rec or "").strip().upper().split()[0] if (rec or "").strip() else ""
        if r in ("APPLY", "BUY", "SUBSCRIBE"): return "#22c55e"
        if r in ("WATCH",):                    return "#F59E0B"
        if r in ("AVOID", "SKIP", "NO"):       return "#ef4444"
        return "#52525b"

    def _ipo_cards(ipos, label):
        if not ipos:
            st.markdown(
                f'<p style="font-size:12px;color:var(--zinc-500);padding:8px 0;">No {label} IPOs right now.</p>',
                unsafe_allow_html=True,
            )
            return

        # 2-column card grid
        cards_html = '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:4px;">'
        for ipo in ipos:
            gmp_val   = ipo.get("gmp") or 0
            gmp_pct   = ipo.get("gmp_pct")
            pb        = ipo.get("price_band_str") or ipo.get("price_band")
            pb_str    = f"₹{pb}" if pb else "—"
            name_safe = (ipo.get("name") or "—").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
            dates     = ipo.get("dates") or "—"
            rec       = (ipo.get("rec") or "—").strip().upper().split()[0]
            status    = (ipo.get("status") or "").strip().upper()
            acc_color = _action_color(rec)

            # Status pill
            st_bg  = {"OPEN":"rgba(34,197,94,.15)","UPCOMING":"rgba(245,158,11,.12)","CLOSING":"rgba(239,68,68,.15)"}.get(status,"rgba(82,82,91,.2)")
            st_col = {"OPEN":"#22c55e","UPCOMING":"#F59E0B","CLOSING":"#ef4444"}.get(status,"#a1a1aa")

            # GMP chip
            if gmp_val and gmp_val != 0:
                gmp_col  = "#22c55e" if gmp_val >= 0 else "#ef4444"
                pct_str  = f" ({gmp_pct:+.1f}%)" if gmp_pct is not None else ""
                gmp_chip = (f'<span style="font-family:var(--mono);font-size:11px;'
                            f'color:{gmp_col};">₹{gmp_val:.0f}{pct_str}</span>')
            else:
                gmp_chip = '<span style="color:#52525b;font-size:11px;">GMP —</span>'

            cards_html += (
                f'<div style="background:#141414;border:1px solid #262626;'
                f'border-left:3px solid {acc_color};border-radius:8px;padding:14px 16px;">'
                # Top row: name + action badge
                f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">'
                f'  <div style="font-weight:600;font-size:13px;line-height:1.3;">{name_safe}</div>'
                f'  <span style="background:{acc_color}22;color:{acc_color};border:1px solid {acc_color}44;'
                f'  border-radius:4px;padding:2px 8px;font-size:10px;font-family:var(--mono);'
                f'  white-space:nowrap;flex-shrink:0;">{rec}</span>'
                f'</div>'
                # Middle: dates + price band
                f'<div style="margin-top:8px;display:flex;justify-content:space-between;align-items:center;">'
                f'  <span style="font-size:11px;color:#a1a1aa;font-family:var(--mono);">{dates}</span>'
                f'  <span style="font-size:12px;font-family:var(--mono);color:#e4e4e7;">{pb_str}</span>'
                f'</div>'
                # Bottom: status + GMP
                f'<div style="margin-top:10px;padding-top:8px;border-top:1px solid #262626;'
                f'display:flex;justify-content:space-between;align-items:center;">'
                f'  <span style="background:{st_bg};color:{st_col};border-radius:4px;'
                f'  padding:2px 7px;font-size:10px;font-family:var(--mono);">{status}</span>'
                f'  {gmp_chip}'
                f'</div>'
                f'</div>'
            )
        cards_html += '</div>'
        st.markdown(cards_html, unsafe_allow_html=True)

    def _section_pill(label, count):
        st.markdown(
            f'<div style="display:flex;align-items:center;gap:8px;margin:16px 0 10px;">'
            f'<span style="font-family:var(--mono);font-size:11px;text-transform:uppercase;'
            f'letter-spacing:.06em;color:#a1a1aa;">{label}</span>'
            f'<span style="background:#1f1f1f;border:1px solid #303030;border-radius:4px;'
            f'padding:1px 7px;font-size:10px;color:#71717a;">{count}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

    if mainboard or sme:
        if mainboard:
            _section_pill("Mainboard", len(mainboard))
            _ipo_cards(mainboard, "mainboard")
        if sme:
            _section_pill("SME", len(sme))
            _ipo_cards(sme, "SME")
    else:
        st.info("No open or upcoming IPOs right now.")

    if recent:
        _spacer(8)
        _section("Recent Listings")
        # Header
        st.markdown(
            '<div style="display:grid;grid-template-columns:2fr .8fr .9fr .8fr .8fr 1.4fr;'
            'gap:0 10px;padding:6px 14px;border-bottom:1px solid #262626;'
            'font-family:var(--mono);font-size:10px;color:#52525b;'
            'text-transform:uppercase;letter-spacing:.06em;">'
            '<span>Company</span><span>Issue</span><span>Listed @</span>'
            '<span>Day 1</span><span>Now</span><span>Verdict</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        for idx, r in enumerate(recent[:10]):
            lg    = r.get("listing_gain")
            lp    = r.get("live_price")
            ip    = r.get("ipo_price")
            lisp  = r.get("listing_price")
            verd  = (r.get("verdict") or "").strip()
            name_safe = (r.get("name") or "—").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

            # Listing gain color + bar
            if lg is not None:
                gain_col  = "#22c55e" if lg >= 0 else "#ef4444"
                gain_html = f'<span style="font-family:var(--mono);color:{gain_col};font-size:12px;">{lg:+.1f}%</span>'
            else:
                gain_html = '<span style="color:#52525b;">—</span>'

            cur_html  = (f'<span style="font-family:var(--mono);font-size:12px;">₹{lp:,.0f}</span>'
                         if lp is not None else '<span style="color:#52525b;">—</span>')
            ip_html   = (f'<span style="font-family:var(--mono);font-size:12px;">₹{ip:,.0f}</span>'
                         if ip is not None else '<span style="color:#52525b;">—</span>')
            lisp_html = (f'<span style="font-family:var(--mono);font-size:12px;">₹{lisp:,.0f}</span>'
                         if lisp is not None else '<span style="color:#52525b;">—</span>')

            # Verdict badge color
            vu = verd.upper()
            if any(k in vu for k in ("STRONG", "APPLY", "BUY")):
                v_bg, v_col = "rgba(34,197,94,.12)", "#22c55e"
                v_icon = "↑↑"
            elif any(k in vu for k in ("DECENT", "SMALL", "GAIN")):
                v_bg, v_col = "rgba(245,158,11,.12)", "#F59E0B"
                v_icon = "↑"
            elif any(k in vu for k in ("FLAT", "ISSUE")):
                v_bg, v_col = "rgba(113,113,122,.12)", "#a1a1aa"
                v_icon = "→"
            elif any(k in vu for k in ("POOR", "WEAK", "LOSS")):
                v_bg, v_col = "rgba(239,68,68,.12)", "#ef4444"
                v_icon = "↓↓"
            else:
                v_bg, v_col, v_icon = "rgba(113,113,122,.1)", "#71717a", "→"

            row_bg = "#141414" if idx % 2 == 0 else "#0f0f0f"
            v_label = verd if verd else "—"

            st.markdown(
                f'<div style="display:grid;grid-template-columns:2fr .8fr .9fr .8fr .8fr 1.4fr;'
                f'gap:0 10px;padding:10px 14px;border-bottom:1px solid #1a1a1a;'
                f'background:{row_bg};align-items:center;">'
                f'<span style="font-weight:500;font-size:13px;">{name_safe}</span>'
                f'<span>{ip_html}</span>'
                f'<span>{lisp_html}</span>'
                f'<span>{gain_html}</span>'
                f'<span>{cur_html}</span>'
                f'<span><span style="background:{v_bg};color:{v_col};border-radius:4px;'
                f'padding:3px 8px;font-size:11px;font-family:var(--mono);">'
                f'{v_icon} {v_label}</span></span>'
                f'</div>',
                unsafe_allow_html=True,
            )

    if ipo_data.get("error"):
        st.warning(f"Data note: {ipo_data['error']}")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 8 — PAPER TRADING PLATFORM
# ════════════════════════════════════════════════════════════════════════════════
with tab_paper:
    # ── Control bar rendered as a fragment — fast isolated rerun ──────────────
    @st.fragment
    def _render_paper_controls():
        from broker_safety import KillSwitch as _KS, DailyRiskLimits as _DRL, get_execution_mode as _gem
        from paper_engine import PAPER_CAPITAL as _PC2

        _ks_status  = _KS.get_status()
        _ks_active  = _ks_status["active"]
        _exec_mode  = _gem().upper()
        _daily_risk = _DRL.get_summary(float(_PC2))
        _in_lim     = _daily_risk.get("within_limits", True)

        _mode_color = {"PAPER": "#22c55e", "SEMI_AUTO": "#f59e0b", "LIVE": "#ef4444"}.get(_exec_mode, "#71717a")
        _mode_label = {"PAPER": "🟢 PAPER", "SEMI_AUTO": "🟡 SEMI_AUTO", "LIVE": "🔴 LIVE"}.get(_exec_mode, _exec_mode)

        _ks_col, _mode_col, _risk_col, _act1, _act2, _act3, _act4 = st.columns([1.2, 1.2, 2.5, 1, 1, 1, 1])

        # ── Kill Switch ───────────────────────────────────────────────────────
        with _ks_col:
            if _ks_active:
                _do_resume = st.button("✅ Resume Trading", key="btn_ks_deactivate",
                                       use_container_width=True, type="secondary")
            else:
                _do_stop = st.button("🛑 Kill Switch", key="btn_ks_activate",
                                     use_container_width=True, type="primary")

        # Handle OUTSIDE any try/except — st.rerun() must not be caught
        if _ks_active and locals().get("_do_resume"):
            _KS.deactivate()
            st.rerun()
        if not _ks_active and locals().get("_do_stop"):
            _KS.activate("Manual stop via dashboard")
            st.rerun()

        # ── Execution mode badge ──────────────────────────────────────────────
        with _mode_col:
            st.markdown(
                f'<div style="padding:6px 10px;border:1px solid {_mode_color};border-radius:6px;'
                f'text-align:center;font-size:12px;font-family:var(--mono);color:{_mode_color};">'
                f'{_mode_label}</div>',
                unsafe_allow_html=True,
            )
            if _ks_active:
                st.markdown(
                    f'<p style="font-size:10px;color:#ef4444;margin:3px 0 0;text-align:center;">'
                    f'⛔ {_ks_status.get("reason","")[:30]}</p>',
                    unsafe_allow_html=True,
                )

        # ── Daily risk bar ────────────────────────────────────────────────────
        with _risk_col:
            _dpnl      = _daily_risk.get("daily_pnl", 0)
            _dpnlpct   = _daily_risk.get("daily_pnl_pct", 0)
            _consec    = _daily_risk.get("consecutive_losses", 0)
            _ml_limit  = _daily_risk.get("max_consec_losses", 3)
            _dpnl_col  = "#ef4444" if _dpnl < 0 else "#22c55e"
            _cc_col    = "#ef4444" if _consec >= _ml_limit else (
                         "#f59e0b" if _consec >= _ml_limit - 1 else "#71717a")
            st.markdown(
                f'<div style="font-size:11px;color:var(--zinc-400);line-height:1.9;">'
                f'Today P&amp;L: <span style="color:{_dpnl_col};font-family:var(--mono);">'
                f'{"+" if _dpnl >= 0 else ""}₹{_dpnl:,.0f} ({_dpnlpct:+.1f}%)</span>'
                f' &nbsp;·&nbsp; Consec losses: '
                f'<span style="color:{_cc_col};font-family:var(--mono);">{_consec}/{_ml_limit}</span>'
                + (f' &nbsp;<span style="color:#ef4444;">⚠ LIMITS HIT</span>' if not _in_lim else '')
                + '</div>',
                unsafe_allow_html=True,
            )

        # ── Action buttons ────────────────────────────────────────────────────
        _do_morning = _do_scan = _do_monitor = _do_eod = False
        with _act1:
            _do_morning = st.button("☀️ Morning", key="btn_paper_morning",
                                    use_container_width=True, disabled=_ks_active)
        with _act2:
            _do_scan = st.button("🔍 Scan", key="btn_paper_scan",
                                 use_container_width=True,
                                 disabled=_ks_active or not _in_lim)
        with _act3:
            _do_monitor = st.button("📊 Monitor", key="btn_paper_monitor",
                                    use_container_width=True)
        with _act4:
            _do_eod = st.button("🌙 EOD", key="btn_paper_eod",
                                use_container_width=True)

        # Handle buttons OUTSIDE try/except so st.rerun() is never swallowed
        _rerun_needed = False
        if _do_morning:
            with st.spinner("Running morning setup…"):
                try:
                    from paper_scheduler import run_morning_setup
                    run_morning_setup()
                    _load_paper_portfolio.clear()
                    st.success("☀️ Morning setup done!")
                except Exception as _ex:
                    st.error(f"Morning: {_ex}")
            _rerun_needed = True

        if _do_scan:
            with st.spinner("Running signal scan (using cached opportunities)…"):
                try:
                    from paper_scheduler import run_scan_from_opportunities
                    _opps   = _load_opportunities() or []
                    _md     = _load_market()
                    _regime = (_md[0].get("regime", "SIDEWAYS") if isinstance(_md, tuple) and _md
                               else "SIDEWAYS")
                    _res = run_scan_from_opportunities(_opps, _regime)
                    _load_paper_portfolio.clear()
                    _load_paper_signals.clear()
                    _nb = sum(1 for r in (_res or []) if r.get("action") == "BUY")
                    st.success(f"🔍 Scan done — {_nb} signal(s) generated.")
                except Exception as _ex:
                    st.error(f"Scan: {_ex}")
            _rerun_needed = True

        if _do_monitor:
            with st.spinner("Monitoring positions…"):
                try:
                    from paper_scheduler import run_position_monitor
                    _exits = run_position_monitor()
                    _load_paper_portfolio.clear()
                    st.success(f"📊 Monitor done — {len(_exits) if _exits else 0} exit(s).")
                except Exception as _ex:
                    st.error(f"Monitor: {_ex}")
            _rerun_needed = True

        if _do_eod:
            with st.spinner("Taking EOD snapshot…"):
                try:
                    from paper_scheduler import run_eod
                    run_eod()
                    _load_paper_portfolio.clear()
                    _load_paper_analytics.clear()
                    st.success("🌙 EOD snapshot saved.")
                except Exception as _ex:
                    st.error(f"EOD: {_ex}")
            _rerun_needed = True

        if _rerun_needed:
            st.rerun()

        # ── SEMI_AUTO approval queue ──────────────────────────────────────────
        if _exec_mode == "SEMI_AUTO":
            _pending = []
            try:
                from paper_engine import get_pending_approvals as _gpa
                _pending = _gpa("PENDING")
            except Exception:
                pass
            if _pending:
                _spacer(8)
                st.markdown(
                    f'<div style="background:#1c1410;border:1px solid #f59e0b;border-radius:8px;'
                    f'padding:12px 16px;margin-bottom:4px;">'
                    f'<span style="color:#f59e0b;font-size:13px;font-weight:600;">'
                    f'⏳ {len(_pending)} order(s) awaiting your approval</span></div>',
                    unsafe_allow_html=True,
                )
                _approve_id = _reject_id = None
                for _ap in _pending:
                    _apc1, _apc2, _apc3, _apc4, _apc5 = st.columns([1.5, 1, 1, 1, 1.5])
                    _apc1.markdown(
                        f'<span style="font-family:var(--mono);font-size:12px;">'
                        f'<b>{_ap["symbol"]}</b> · {_ap["shares"]} shares<br>'
                        f'<span style="color:var(--zinc-400);">@ ₹{_ap["entry_price"]:.2f} · '
                        f'Stop ₹{_ap["stop_loss"]:.2f}</span></span>',
                        unsafe_allow_html=True,
                    )
                    _apc2.metric("Score",  _ap.get("score", "—"))
                    _apc3.metric("Conf",   f"{_ap.get('confidence','—')}%")
                    _apc4.metric("Sector", _ap.get("sector") or "—")
                    with _apc5:
                        _ac, _rc = st.columns(2)
                        if _ac.button("✅", key=f"approve_{_ap['id']}", help="Approve & execute"):
                            _approve_id = _ap["id"]
                        if _rc.button("❌", key=f"reject_{_ap['id']}", help="Reject"):
                            _reject_id = _ap["id"]

                # Handle approve/reject OUTSIDE button if-blocks
                if _approve_id is not None:
                    from broker import SemiAutoBroker, PaperBroker
                    _sab = SemiAutoBroker(underlying=PaperBroker())
                    _sab.execute_approval(_approve_id)   # result not needed — success/fail logged internally
                    _load_paper_portfolio.clear()
                    st.rerun()
                if _reject_id is not None:
                    from broker import SemiAutoBroker, PaperBroker
                    _sab = SemiAutoBroker(underlying=PaperBroker())
                    _sab.reject_approval(_reject_id)
                    st.rerun()

    _render_paper_controls()
    _spacer(12)

    _section("📄 Paper Trading Platform")
    st.markdown(
        '<p style="font-size:12px;color:var(--zinc-500);margin:-4px 0 16px 0;">'
        'Virtual ₹10,00,000 portfolio · Automated signals · Full analytics · No real money</p>',
        unsafe_allow_html=True,
    )

    # ── TEST MODE banner ──────────────────────────────────────────────────────
    try:
        from paper_risk import is_test_mode
        if is_test_mode():
            st.markdown(
                """
                <div style="background:#422006;border:2px solid #f59e0b;border-radius:10px;
                            padding:16px 20px;margin-bottom:20px;">
                  <div style="font-size:20px;font-weight:700;color:#fbbf24;margin-bottom:6px;">
                    🧪 TEST MODE ENABLED
                  </div>
                  <div style="font-size:13px;color:#fde68a;line-height:1.6;">
                    This session is <strong>NOT</strong> using production thresholds.<br>
                    SIDEWAYS regime: min score <strong>84</strong> (prod: 88) &nbsp;·&nbsp;
                    min confidence <strong>70%</strong> (prod: 75%) &nbsp;·&nbsp;
                    max positions <strong>10</strong> (prod: 6)<br>
                    Risk management (stop-loss, RR, sector limits, daily loss) is <strong>unchanged</strong>.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    except Exception:
        pass

    # ── Load paper data ────────────────────────────────────────────────────────
    try:
        _pp = _load_paper_portfolio()
        _pp_state     = _pp.get("state", {})
        _pp_positions = _pp.get("positions", [])
        _pp_exits     = _pp.get("exits", [])
    except Exception as _e:
        _pp_state, _pp_positions, _pp_exits = {}, [], []
        st.warning(f"Paper portfolio unavailable: {_e}")

    try:
        _pa = _load_paper_analytics()
    except Exception:
        _pa = {}

    # ── KPI Bar ───────────────────────────────────────────────────────────────
    _kp1, _kp2, _kp3, _kp4, _kp5 = st.columns(5)

    _total_val  = _pp_state.get("total_value", 1_000_000)
    _pp_cash    = _pp_state.get("cash", 1_000_000)
    _pp_equity  = _pp_state.get("equity_value", 0)
    _pp_pnl     = _pp_state.get("total_pnl", 0)
    _pp_pnlpct  = _pp_state.get("total_pnl_pct", 0)
    _pp_npos    = _pp_state.get("n_positions", 0)
    _pp_stats   = _pa.get("stats", {})
    _pp_risk    = _pa.get("risk", {})

    _pnl_class  = "c-green" if _pp_pnl >= 0 else "c-red"
    _heat       = _pp_risk.get("portfolio_heat", "COOL")
    _heat_class = "c-green" if _heat == "COOL" else ("c-amber" if _heat == "WARM" else "c-red")

    _kpi(_kp1, "Portfolio Value",  _inr(_total_val),               "c-text")
    _kpi(_kp2, "Cash Available",   _inr(_pp_cash),                 "c-text")
    _kpi(_kp3, "Total P&amp;L",   f"{'+' if _pp_pnl >= 0 else ''}{_inr(_pp_pnl)} ({_pct(_pp_pnlpct)})", _pnl_class)
    _kpi(_kp4, "Open Positions",   f"{_pp_npos} / {_pp_risk.get('max_positions', 12)}", "c-text")
    _kpi(_kp5, "Portfolio Heat",   _heat,                          _heat_class)

    _spacer(20)

    # ── Sub-tabs ───────────────────────────────────────────────────────────────
    _pt1, _pt2, _pt3, _pt4, _pt5, _pt6 = st.tabs(
        ["Overview", "Positions", "Signals", "Analytics", "Risk & Learning", "🔄 Rotation"]
    )

    # ── Sub-tab 1: Overview ────────────────────────────────────────────────────
    with _pt1:
        _ov_l, _ov_r = st.columns([3, 2], gap="large")

        with _ov_l:
            _section("Equity Curve")
            _eq_data = _pa.get("equity", [])
            if len(_eq_data) >= 2:
                _eq_df = pd.DataFrame(_eq_data)
                _eq_fig = go.Figure()
                _eq_fig.add_trace(go.Scatter(
                    x=_eq_df["date"], y=_eq_df["total_value"],
                    mode="lines", line=dict(color="#F59E0B", width=2),
                    fill="tozeroy", fillcolor="rgba(245,158,11,0.08)",
                    hovertemplate="%{x}<br>₹%{y:,.0f}<extra></extra>",
                ))
                _eq_fig.add_hline(y=1_000_000, line_dash="dot",
                                  line_color="#52525B", line_width=1)
                _eq_fig.update_layout(**_plotly_layout(), height=260,
                    yaxis_tickformat=",.0f", yaxis_tickprefix="₹")
                st.plotly_chart(_eq_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.info("No equity curve data yet. Run signal scans to build history.")

        with _ov_r:
            _section("Performance Summary")
            _spacer(8)
            _ov_metrics = [
                ("Total Trades",    _pp_stats.get("total_trades", 0), ""),
                ("Win Rate",        f"{_pp_stats.get('win_rate', 0):.1f}%", ""),
                ("Profit Factor",   "No losses yet" if _pp_stats.get("profit_factor") == float("inf") else f"{_pp_stats.get('profit_factor', 0):.2f}", ""),
                ("Avg R-Multiple",  f"{_pp_stats.get('avg_r', 0):.2f}R", ""),
                ("Sharpe Ratio",    f"{_pp_stats.get('sharpe', 0):.2f}", ""),
                ("Sortino Ratio",   f"{_pp_stats.get('sortino', 0):.2f}", ""),
                ("Max Drawdown",    f"{_pp_stats.get('max_drawdown_pct', 0):.1f}%", ""),
                ("Avg Hold Days",   f"{_pp_stats.get('avg_hold_days', 0):.1f}d", ""),
            ]
            for _lbl, _val, _cls in _ov_metrics:
                st.markdown(
                    f'<div style="display:flex;justify-content:space-between;'
                    f'padding:5px 0;border-bottom:1px solid var(--border);">'
                    f'<span style="font-size:12px;color:var(--zinc-400);">{_lbl}</span>'
                    f'<span class="mono" style="font-size:12px;color:var(--text);">{_val}</span>'
                    f'</div>', unsafe_allow_html=True,
                )

        # Monthly returns heatmap
        _spacer(20)
        _section("Monthly Returns")
        _monthly = _pa.get("monthly", {})
        if _monthly:
            _mo_df = pd.DataFrame(
                [{"Month": k, "Return %": v} for k, v in sorted(_monthly.items())]
            )
            _mo_fig = px.bar(
                _mo_df, x="Month", y="Return %",
                color="Return %",
                color_continuous_scale=["#EF4444", "#141414", "#22C55E"],
                color_continuous_midpoint=0,
            )
            _mo_fig.update_layout(**_plotly_layout(), height=180,
                coloraxis_showscale=False,
                yaxis_ticksuffix="%")
            _mo_fig.update_traces(hovertemplate="%{x}<br>%{y:+.2f}%<extra></extra>")
            st.plotly_chart(_mo_fig, use_container_width=True,
                            config={"displayModeBar": False})
        else:
            st.caption("No monthly data yet — take EOD snapshots to build history.")

    # ── Sub-tab 2: Positions ───────────────────────────────────────────────────
    with _pt2:
        _pos_l, _pos_r = st.columns([2, 1], gap="large")

        with _pos_l:
            _section(f"Open Positions ({len(_pp_positions)})")
            if _pp_positions:
                for _p in _pp_positions:
                    _sym    = _p.get("symbol", "?")
                    _entry  = _p.get("entry_price", 0)
                    _last   = _p.get("last_price") or _entry
                    _upnl   = _p.get("unrealised_pnl") or 0
                    _upct   = _p.get("unrealised_pct") or 0
                    _shopen = _p.get("shares_open", 0)
                    _stop   = _p.get("stop_loss", 0)
                    _t1     = _p.get("target_1", 0) or 0
                    _t2     = _p.get("target_2", 0) or 0
                    _score  = _p.get("score") or 0
                    _conf   = _p.get("confidence") or 0
                    _setup  = _p.get("setup_type") or "—"
                    _regime = _p.get("market_regime") or "—"
                    _t1h    = bool(_p.get("t1_hit"))
                    _t2h    = bool(_p.get("t2_hit"))
                    _pnl_c  = "#22C55E" if _upnl >= 0 else "#EF4444"

                    # Progress bar: stop → entry → last → T1 → T2
                    _range_total = _t2 - _stop if _t2 > _stop else 1
                    _progress    = max(0, min(100, (_last - _stop) / _range_total * 100))

                    with st.expander(
                        f"{'🟢' if _upnl >= 0 else '🔴'} {_sym}  ·  "
                        f"{'+' if _upnl >= 0 else ''}{_upct:.1f}%  ·  "
                        f"₹{_upnl:+,.0f}  ·  {_shopen} shares",
                        expanded=False,
                    ):
                        _px1, _px2, _px3, _px4 = st.columns(4)
                        _px1.metric("Entry", f"₹{_entry:.2f}")
                        _px2.metric("Last", f"₹{_last:.2f}",
                                    f"{'+' if _upct >= 0 else ''}{_upct:.1f}%")
                        _px3.metric("Stop", f"₹{_stop:.2f}")
                        _px4.metric("T1 / T2", f"₹{_t1:.0f} / ₹{_t2:.0f}")

                        # Risk bar
                        st.markdown(
                            f'<div style="margin:8px 0 4px;font-size:11px;color:var(--zinc-500);">'
                            f'Progress to T2 &nbsp;·&nbsp; '
                            f'{"✅ T1 hit" if _t1h else "⬜ T1"} &nbsp; '
                            f'{"✅ T2 hit" if _t2h else "⬜ T2"}</div>'
                            f'<div style="height:6px;background:var(--border);border-radius:3px;">'
                            f'<div style="height:100%;width:{_progress:.0f}%;'
                            f'background:{_pnl_c};border-radius:3px;transition:width 0.3s;"></div>'
                            f'</div>',
                            unsafe_allow_html=True,
                        )
                        _spacer(6)
                        st.markdown(
                            f'<span style="font-size:11px;color:var(--zinc-500);">'
                            f'Score {_score} · Conf {_conf}% · {_setup} · Regime: {_regime}'
                            f'</span>',
                            unsafe_allow_html=True,
                        )
            else:
                st.info("No open paper positions. Run a signal scan to generate entries.")

        with _pos_r:
            _section("Recent Exits")
            if _pp_exits:
                for _ex in _pp_exits[:10]:
                    _ex_pnl  = _ex.get("net_pnl", 0)
                    _ex_rsn  = _ex.get("exit_reason", "—")
                    _ex_sym  = _ex.get("symbol", "?")
                    _ex_pct  = _ex.get("pnl_pct", 0) or 0
                    _ex_r    = _ex.get("r_multiple")
                    _ex_col  = "#22C55E" if _ex_pnl > 0 else "#EF4444"
                    _r_label = f" · {_ex_r:+.1f}R" if _ex_r is not None else ""

                    st.markdown(
                        f'<div style="display:flex;justify-content:space-between;'
                        f'align-items:center;padding:6px 0;'
                        f'border-bottom:1px solid var(--border);">'
                        f'<div>'
                        f'<span class="mono" style="font-size:12px;color:var(--text);">{_ex_sym}</span>'
                        f'<span style="font-size:10px;color:var(--zinc-500);margin-left:6px;">{_ex_rsn}</span>'
                        f'</div>'
                        f'<span class="mono" style="font-size:12px;color:{_ex_col};">'
                        f'{"+₹" if _ex_pnl >= 0 else "-₹"}{abs(_ex_pnl):,.0f}'
                        f'&nbsp;({_ex_pct:+.1f}%{_r_label})'
                        f'</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No closed positions yet.")

    # ── Sub-tab 3: Signals ─────────────────────────────────────────────────────
    with _pt3:
        _section("Today's Signals")

        try:
            _sigs = _load_paper_signals()
        except Exception:
            _sigs = []

        _col_refresh = st.columns([1, 3])[0]
        if _col_refresh.button("🔄 Refresh Signals", key="paper_refresh_signals"):
            _load_paper_signals.clear()
            _load_paper_portfolio.clear()
            _load_paper_analytics.clear()
            st.rerun()

        _spacer(8)

        if not _sigs:
            st.info("No signals generated today. Run: `python3 paper_scheduler.py scan`")
        else:
            _buy_sigs  = [s for s in _sigs if s.get("action") == "BUY"]
            _skip_sigs = [s for s in _sigs if s.get("action") == "SKIP"]

            _sc1, _sc2, _sc3 = st.columns(3)
            _sc1.metric("Total Scanned", len(_sigs))
            _sc2.metric("BUY Signals",   len(_buy_sigs))
            _sc3.metric("Skipped",       len(_skip_sigs))
            _spacer(12)

            if _buy_sigs:
                _section("BUY Signals")
                _buy_rows = []
                for _s in _buy_sigs:
                    _buy_rows.append({
                        "Symbol":     _s.get("symbol", ""),
                        "Score":      _s.get("score") or 0,
                        "Conf %":     _s.get("confidence") or 0,
                        "Grade":      _s.get("grade") or "",
                        "Entry":      _s.get("entry_high") or 0,
                        "Stop":       _s.get("stop_loss") or 0,
                        "T1":         _s.get("target_1") or 0,
                        "T2":         _s.get("target_2") or 0,
                        "R:R":        _s.get("rr_ratio") or 0,
                        "Sector":     _s.get("sector") or "",
                        "Setup":      _s.get("setup_type") or "",
                        "Regime":     _s.get("market_regime") or "",
                    })
                try:
                    st.dataframe(pd.DataFrame(_buy_rows), use_container_width=True,
                                 hide_index=True)
                except Exception as _dfe:
                    st.json(_buy_rows)

            _spacer(12)
            if _skip_sigs:
                with st.expander(f"Skipped Signals ({len(_skip_sigs)})", expanded=False):
                    _skip_rows = [
                        {"Symbol": _s.get("symbol",""), "Score": _s.get("score") or 0,
                         "Conf %": _s.get("confidence") or 0, "Skip Reason": _s.get("skip_reason","—")}
                        for _s in _skip_sigs
                    ]
                    try:
                        st.dataframe(pd.DataFrame(_skip_rows), use_container_width=True,
                                     hide_index=True)
                    except Exception:
                        st.json(_skip_rows)

    # ── Sub-tab 4: Analytics ───────────────────────────────────────────────────
    with _pt4:
        _section("Performance Analytics")

        _an_l, _an_r = st.columns(2, gap="large")

        with _an_l:
            # Win/Loss breakdown pie
            _n_wins = _pp_stats.get("wins", 0)
            _n_loss = _pp_stats.get("losses", 0)
            if _n_wins + _n_loss > 0:
                _pie_fig = go.Figure(data=[go.Pie(
                    labels=["Wins", "Losses"],
                    values=[_n_wins, _n_loss],
                    hole=0.55,
                    marker_colors=["#22C55E", "#EF4444"],
                    textinfo="label+percent",
                    textfont_size=11,
                )])
                _pie_fig.update_layout(**_plotly_layout(), height=220,
                    annotations=[dict(text=f"<b>{_pp_stats.get('win_rate', 0):.0f}%</b>",
                                      font_size=18, font_color="#E4E4E7",
                                      showarrow=False)])
                st.plotly_chart(_pie_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.caption("No completed trades yet for analytics.")

        with _an_r:
            # Exit reason breakdown
            _exit_reasons = _pa.get("exits_by_reason", [])
            if _exit_reasons:
                _er_df = pd.DataFrame(_exit_reasons)
                _er_fig = px.bar(
                    _er_df, x="count", y="reason", orientation="h",
                    color="win_rate",
                    color_continuous_scale=["#EF4444", "#F59E0B", "#22C55E"],
                    range_color=[0, 100],
                    labels={"count": "Trades", "reason": "Exit Reason"},
                )
                _er_fig.update_layout(**_plotly_layout(), height=220,
                    coloraxis_showscale=False)
                _er_fig.update_traces(hovertemplate="%{y}<br>Count: %{x}<extra></extra>")
                st.plotly_chart(_er_fig, use_container_width=True,
                                config={"displayModeBar": False})

        _spacer(16)

        # Sector & Setup performance
        _sec_col, _set_col = st.columns(2, gap="large")

        with _sec_col:
            _section("Sector Performance")
            _sector_perf = _pa.get("sectors", [])
            if _sector_perf:
                _sp_rows = [{
                    "Sector": s["sector"],
                    "Trades": s["trades"],
                    "Win %":  s["win_rate"],
                    "Avg P&L": s["avg_pnl"],
                    "Total P&L": s["total_pnl"],
                } for s in _sector_perf]
                try:
                    st.dataframe(pd.DataFrame(_sp_rows), use_container_width=True,
                                 hide_index=True, height=200)
                except Exception:
                    st.json(_sp_rows)
            else:
                st.caption("No sector data yet.")

        with _set_col:
            _section("Setup Performance")
            _setup_perf = _pa.get("setups", [])
            if _setup_perf:
                _st_rows = [{
                    "Setup":   s["setup"],
                    "Trades":  s["trades"],
                    "Win %":   s["win_rate"],
                    "Avg R":   s["avg_r"],
                    "Total P&L": s["total_pnl"],
                } for s in _setup_perf]
                try:
                    st.dataframe(pd.DataFrame(_st_rows), use_container_width=True,
                                 hide_index=True, height=200)
                except Exception:
                    st.json(_st_rows)
            else:
                st.caption("No setup data yet.")

    # ── Sub-tab 5: Risk & Learning ─────────────────────────────────────────────
    with _pt5:
        _rk_l, _rk_r = st.columns([1, 1], gap="large")

        with _rk_l:
            _section("Portfolio Risk Meter")
            _rk = _pp_risk

            # Risk gauges
            _risk_pct    = _rk.get("risk_pct", 0)
            _deploy_pct  = _rk.get("deployed_pct", 0)
            _slots_left  = _rk.get("slots_available", 12)
            _max_sector  = _rk.get("max_sector", 0)
            _sector_name = _rk.get("max_sector_name", "—")

            _gauge_metrics = [
                ("Portfolio Risk",      _risk_pct,   "% of capital at risk",  9.0,  "%"),
                ("Deployment",          _deploy_pct, "% of capital deployed", 80.0, "%"),
                ("Sector Concentration",_max_sector, f"Max: {_sector_name}",  25.0, "%"),
            ]
            for _gm_lbl, _gm_val, _gm_sub, _gm_max, _gm_sfx in _gauge_metrics:
                _gm_pct  = min(100, _gm_val / _gm_max * 100) if _gm_max else 0
                _gm_col  = "#22C55E" if _gm_pct < 60 else ("#F59E0B" if _gm_pct < 85 else "#EF4444")
                st.markdown(
                    f'<div style="margin-bottom:14px;">'
                    f'<div style="display:flex;justify-content:space-between;margin-bottom:4px;">'
                    f'<span style="font-size:12px;color:var(--zinc-400);">{_gm_lbl}</span>'
                    f'<span class="mono" style="font-size:12px;color:{_gm_col};">'
                    f'{_gm_val:.1f}{_gm_sfx}</span>'
                    f'</div>'
                    f'<div style="height:6px;background:var(--border);border-radius:3px;">'
                    f'<div style="height:100%;width:{_gm_pct:.0f}%;'
                    f'background:{_gm_col};border-radius:3px;"></div>'
                    f'</div>'
                    f'<div style="font-size:10px;color:var(--zinc-600);margin-top:2px;">'
                    f'{_gm_sub}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            _spacer(8)
            _rk_warns = _rk.get("warnings", [])
            if _rk_warns:
                for _w in _rk_warns:
                    st.warning(_w)
            else:
                st.success("All risk parameters within limits.")

            _spacer(12)
            _section("Sector Exposure")
            _sec_exp = _rk.get("sector_exposure", {})
            if _sec_exp:
                for _sx_name, _sx_pct in sorted(_sec_exp.items(), key=lambda x: x[1], reverse=True):
                    _sx_c = "#22C55E" if _sx_pct < 15 else ("#F59E0B" if _sx_pct < 25 else "#EF4444")
                    st.markdown(
                        f'<div style="display:flex;justify-content:space-between;'
                        f'padding:4px 0;border-bottom:1px solid var(--border);">'
                        f'<span style="font-size:12px;color:var(--text);">{_sx_name}</span>'
                        f'<span class="mono" style="font-size:12px;color:{_sx_c};">{_sx_pct:.1f}%</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No sector exposure yet.")

        with _rk_r:
            _section("Learning Engine")
            st.markdown(
                '<p style="font-size:11px;color:var(--zinc-500);margin:-4px 0 12px 0;">'
                'Your own data — which indicator combinations produce wins?</p>',
                unsafe_allow_html=True,
            )
            _learning = _pa.get("learning", [])
            if _learning:
                for _li in _learning[:15]:
                    _li_wr   = _li.get("win_rate", 0)
                    _li_n    = _li.get("trades", 0)
                    _li_lbl  = _li.get("label", "")
                    _li_pnl  = _li.get("avg_pnl", 0)
                    _li_c    = "#22C55E" if _li_wr >= 60 else ("#F59E0B" if _li_wr >= 45 else "#EF4444")
                    _li_bar  = int(_li_wr)
                    st.markdown(
                        f'<div style="margin-bottom:10px;">'
                        f'<div style="display:flex;justify-content:space-between;margin-bottom:3px;">'
                        f'<span style="font-size:11px;color:var(--text);">{_li_lbl}</span>'
                        f'<span class="mono" style="font-size:11px;color:{_li_c};">'
                        f'{_li_wr:.0f}% &nbsp;·&nbsp; {_li_n}T &nbsp;·&nbsp; '
                        f'avg ₹{_li_pnl:+,.0f}</span>'
                        f'</div>'
                        f'<div style="height:4px;background:var(--border);border-radius:2px;">'
                        f'<div style="height:100%;width:{_li_bar}%;'
                        f'background:{_li_c};border-radius:2px;"></div>'
                        f'</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.info(
                    "Learning engine activates after 5+ completed paper trades. "
                    "Run signal scans daily to build data."
                )

            _spacer(12)
            # Signal accuracy
            _sig_acc = _pa.get("signal_acc", {})
            if _sig_acc.get("total_buy_signals", 0) > 0:
                _section("Signal Accuracy")
                _sa_cols = st.columns(3)
                _sa_cols[0].metric("Buy Signals",  _sig_acc.get("total_buy_signals", 0))
                _sa_cols[1].metric("Executed",     _sig_acc.get("executed", 0))
                _sa_cols[2].metric("Accuracy",     f"{_sig_acc.get('signal_accuracy', 0):.1f}%")

    # ── Risk rules summary ─────────────────────────────────────────────────────
    _spacer(20)
    with st.expander("📋 Risk Rules & CLI Reference", expanded=False):
        try:
            from paper_engine import PAPER_CAPITAL as _PC
            from paper_risk import PAPER_RULES as _PR
            from broker_safety import DAILY_LOSS_LIMIT_PCT as _DLP, MAX_CONSECUTIVE_LOSSES as _MCL
            _rr_c1, _rr_c2, _rr_c3 = st.columns(3)
            with _rr_c1:
                st.markdown(
                    f'<div style="font-size:11px;color:var(--zinc-400);line-height:2.0;">'
                    f'<b style="color:var(--zinc-300);">Entry Criteria</b><br>'
                    f'Score ≥ {_PR["min_score"]}<br>'
                    f'Confidence ≥ {_PR["min_confidence"]}%<br>'
                    f'R:R ≥ {_PR["min_rr"]}</div>', unsafe_allow_html=True)
            with _rr_c2:
                st.markdown(
                    f'<div style="font-size:11px;color:var(--zinc-400);line-height:2.0;">'
                    f'<b style="color:var(--zinc-300);">Position Limits</b><br>'
                    f'Max positions: {_PR["max_positions"]}<br>'
                    f'Per position: {_PR["max_position_pct"]}%<br>'
                    f'Risk/trade: {_PR["max_risk_pct"]}%<br>'
                    f'Max sector: {_PR["max_sector_pct"]}%</div>', unsafe_allow_html=True)
            with _rr_c3:
                st.markdown(
                    f'<div style="font-size:11px;color:var(--zinc-400);line-height:2.0;">'
                    f'<b style="color:var(--zinc-300);">Daily Risk Limits</b><br>'
                    f'Daily loss halt: -{_DLP}%<br>'
                    f'Consec loss pause: {_MCL} trades<br>'
                    f'Virtual capital: ₹{_PC:,.0f}</div>', unsafe_allow_html=True)
        except Exception:
            pass
        _spacer(8)
        st.markdown(
            '<p style="font-size:11px;color:var(--zinc-500);margin-bottom:6px;">Terminal commands:</p>',
            unsafe_allow_html=True,
        )
        _cmds = [
            ("Morning Setup",   "python3 paper_scheduler.py morning"),
            ("Signal Scan",     "python3 paper_scheduler.py scan"),
            ("Dry Run",         "python3 paper_scheduler.py scan --dry"),
            ("Monitor",         "python3 paper_scheduler.py monitor"),
            ("EOD Snapshot",    "python3 paper_scheduler.py eod"),
            ("Status",          "python3 paper_scheduler.py status"),
        ]
        for _lbl, _cmd in _cmds:
            _ci, _cc = st.columns([1, 2])
            _ci.markdown(f'<span style="font-size:11px;color:var(--zinc-400);">{_lbl}</span>',
                         unsafe_allow_html=True)
            _cc.code(_cmd, language=None)

    # ── Sub-tab 6: Rotation Advisor ────────────────────────────────────────────
    with _pt6:
        _section("🔄 Rotation Advisor")
        st.caption(
            "Advisory only — no trades are placed. "
            "Shows which existing positions could be rotated out for a significantly better incoming setup."
        )

        _rot_refresh_col, _ = st.columns([1, 3])
        if _rot_refresh_col.button("Refresh", key="btn_rotation_refresh", use_container_width=True):
            _load_rotation_advice.clear()
            st.rerun()

        try:
            _ranked, _recs = _load_rotation_advice()
        except Exception:
            _ranked, _recs = [], []

        if not _ranked:
            st.info("No open paper positions to analyse.")
        else:
            # ── Portfolio ranking ─────────────────────────────────────────────
            _section("Portfolio Health Ranking")
            st.caption("Sorted by rotation priority — most rotatable first.")
            for _rank_i, _r in enumerate(_ranked, 1):
                _wk   = _r["weakness_score"]
                _wk_c = "#EF4444" if _wk >= 25 else ("#F59E0B" if _wk >= 12 else "#22C55E")
                _rr   = _r["remaining_rr"]
                _rr_s = f"Rem R:R {_rr:.1f}:1 · " if _rr is not None else ""
                _sc   = _r.get("current_score")
                _sc_s = f"Score {_r['entry_score']}→{_sc}" if _sc else f"Score {_r['entry_score']}"
                st.markdown(
                    f'<div style="display:flex;justify-content:space-between;align-items:center;'
                    f'padding:8px 0;border-bottom:1px solid var(--border);">'
                    f'<div>'
                    f'<span class="mono" style="font-size:13px;font-weight:600;">'
                    f'{_rank_i}. {_r["symbol"]}</span>'
                    f'<span style="font-size:11px;color:var(--zinc-400);margin-left:8px;">'
                    f'{_r["days_held"]}d held · {_rr_s}{_sc_s}</span>'
                    f'</div>'
                    f'<div style="display:flex;align-items:center;gap:8px;">'
                    f'<span class="mono" style="font-size:12px;'
                    f'color:{"#22C55E" if _r["pnl_pct"] >= 0 else "#EF4444"};">'
                    f'{"+"+str(_r["pnl_pct"])+"%" if _r["pnl_pct"] >= 0 else str(_r["pnl_pct"])+"%"}'
                    f'</span>'
                    f'<span class="mono" style="font-size:11px;color:{_wk_c};">'
                    f'Weakness {_wk}/40</span>'
                    f'{"<span style=font-size:11px;color:#22C55E;>✅T1</span>" if _r["t1_hit"] else ""}'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            _spacer(16)

            # ── Rotation recommendations ──────────────────────────────────────
            _section("Rotation Recommendations")
            if not _recs:
                st.success(
                    "✅ No rotation needed today — incoming opportunities are not "
                    "significantly better than your existing positions.",
                )
            else:
                for _rec in _recs:
                    _rs    = _rec["rotation_score"]
                    _rlbl  = _rec["label"]
                    _col   = "#EF4444" if _rlbl == "Strong Rotate" else ("#F59E0B" if _rlbl == "Consider Rotate" else "#3B82F6")
                    _icon  = "🔴" if _rlbl == "Strong Rotate" else ("🟡" if _rlbl == "Consider Rotate" else "🔵")
                    _gates = _rec.get("gates", {})
                    _gate_str = "  ".join(
                        f'{"✅" if v else "❌"} {k.title()}'
                        for k, v in _gates.items()
                    )
                    with st.expander(
                        f"{_icon} [{_rs}/100] {_rlbl}  ·  "
                        f"Exit {_rec['existing_symbol']} → Enter {_rec['new_symbol']}",
                        expanded=_rs >= 75,
                    ):
                        st.markdown(
                            f'<div style="height:3px;width:{_rs}%;background:{_col};'
                            f'border-radius:2px;margin-bottom:12px;"></div>',
                            unsafe_allow_html=True,
                        )
                        _ca, _cb = st.columns(2)
                        with _ca:
                            st.markdown("**Exit (existing)**")
                            st.markdown(
                                f'`{_rec["existing_symbol"]}` · Score **{_rec["pos_score"]}** · '
                                f'Conf **{_rec["pos_conf"]}%** · '
                                f'{_rec["days_held"]}d held · '
                                f'Rem R:R {_rec.get("rem_rr") or "—"}'
                            )
                        with _cb:
                            st.markdown("**Enter (new)**")
                            st.markdown(
                                f'`{_rec["new_symbol"]}` · Score **{_rec["opp_score"]}** · '
                                f'Conf **{_rec["opp_conf"]}%** · '
                                f'R:R {_rec["opp_rr"]:.1f}:1'
                            )
                        st.markdown(f"**Gates:** {_gate_str}")
                        st.markdown(f"**Summary:** {_rec['summary']}")
                        if _rec.get("reasons_for"):
                            st.markdown("**Reasons to rotate:**")
                            for _rf in _rec["reasons_for"]:
                                st.markdown(f"- {_rf}")
                        if _rec.get("reasons_against"):
                            st.markdown("**Reasons to keep:**")
                            for _ra in _rec["reasons_against"]:
                                st.markdown(f"- {_ra}")
                        st.warning(
                            "⚠️ Advisory only — no trade has been placed. "
                            "Use `paper_scheduler.py` to execute manually.",
                            icon=None,
                        )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 9 — SYSTEM HEALTH
# ════════════════════════════════════════════════════════════════════════════════
with tab_system:
    _section("System Health")


    try:
        health = _load_health()
    except Exception as e:
        health = {}
        st.error(f"Health data unavailable: {e}")

    sig    = health.get("signal", "—")
    issues = health.get("issues", [])
    u      = health.get("universe", {})
    d      = health.get("delivery", {})

    badge_kind = "ok" if sig == "HEALTHY" else ("warn" if sig == "WARNING" else "bad")
    st.markdown(
        f'Overall Status &nbsp; {_badge(sig, badge_kind)}',
        unsafe_allow_html=True,
    )

    if issues:
        _spacer(8)
        st.warning("Issues detected:\n" + "\n".join(f"• {i}" for i in issues))

    _spacer(16)
    col_u, col_d = st.columns(2, gap="large")

    with col_u:
        _section("Universe Cache")
        u1, u2 = st.columns(2)
        with u1:
            st.metric("Stocks",     u.get("symbol_count", "—"))
            st.metric("Cache Age",  f"{u.get('age_days', '?')}d")
        with u2:
            sr = u.get("build_summary", {}).get("success_rate")
            st.metric("Download OK", f"{sr:.1f}%" if sr is not None else "—")
            built = u.get("built_at") or u.get("last_built") or "—"
            st.metric("Last Built",  built)

    with col_d:
        _section("Delivery (7 days)")
        d1, d2 = st.columns(2)
        with d1:
            st.metric("Reports Sent",   d.get("sent", 0))
            st.metric("Email OK",       d.get("email_ok", 0))
        with d2:
            st.metric("Email Failures", d.get("email_fail", 0))
            tg_stat = "Disabled" if d.get("tg_disabled", 0) else str(d.get("tg_ok", 0))
            st.metric("Telegram",       tg_stat)

    # API failure details
    api_failures = health.get("api_failures") or []
    if api_failures:
        _spacer()
        _section("API Failures (Last 7 Days)")
        af_rows = [{"Symbol": f.get("symbol","—"), "Error": f.get("error","—"),
                    "Time": f.get("ts","—")} for f in api_failures[:20]]
        try:
            st.dataframe(pd.DataFrame(af_rows), use_container_width=True, hide_index=True)
        except Exception as df_err:
            st.warning(f"Table render error: {df_err}")
            st.json(af_rows[:5])

    # Cron jobs
    _spacer(16)
    _section("Cron Schedule")
    cron_lines = _load_crontab()
    if cron_lines:
        for cl in cron_lines:
            st.code(cl, language=None)
    else:
        st.markdown(
            '<p style="font-size:12px;color:var(--zinc-500);">'
            'No swing-screener cron jobs found. Run <code>python3 install_schedule.py</code></p>',
            unsafe_allow_html=True,
        )

    # Log tail
    log_path = os.path.expanduser("~/swing_screener_cron.log")
    if os.path.exists(log_path):
        _spacer(8)
        _section("Recent Log")
        lines = _load_log_tail(log_path, n=20)
        st.code("".join(lines), language=None)

    # Cache file info
    cache_path = os.path.join(_DIR, "universe_cache.json")
    if os.path.exists(cache_path):
        mtime = os.path.getmtime(cache_path)
        dt    = datetime.datetime.fromtimestamp(mtime)
        st.markdown(
            f'<p class="mono" style="font-size:11px;color:var(--zinc-500);margin-top:12px;">'
            f'universe_cache.json · last modified {dt.strftime("%d %b %Y %H:%M")}</p>',
            unsafe_allow_html=True,
        )
