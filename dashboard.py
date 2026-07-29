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
except Exception:
    CAPITAL       = 300_000
    MAX_POSITIONS = 5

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

/* Verdict pill */
.verdict-go     { color:#4ade80; background:rgba(34,197,94,0.12); border:1px solid rgba(34,197,94,0.25); }
.verdict-caution{ color:#fbbf24; background:rgba(245,158,11,0.12); border:1px solid rgba(245,158,11,0.25); }
.verdict-nogo   { color:#f87171; background:rgba(239,68,68,0.12); border:1px solid rgba(239,68,68,0.25); }
</style>
""", unsafe_allow_html=True)

# ── Cached data loaders ────────────────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner=False)
def _load_market():
    from decision_engine import get_market_decision, get_capital_allocation
    from drawdown import get_drawdown_stats
    from journal import get_open_trades
    dd = get_drawdown_stats()
    md = get_market_decision(drawdown_stats=dd)
    trades = get_open_trades()
    try:
        from notify import HOLDINGS_META
        hd = sum(m.get('allocated', 0) for m in HOLDINGS_META.values())
    except Exception:
        hd = 0
    try:
        cap = get_capital_allocation(md, dd, trades, holdings_deployed=hd)
    except Exception:
        cap = {}
    return md, dd, cap

@st.cache_data(ttl=600, show_spinner=False)
def _load_breadth():
    from breadth import get_breadth_data
    return get_breadth_data()

@st.cache_data(ttl=600, show_spinner=False)
def _load_opportunities():
    from opportunity_finder import get_top_opportunities
    return get_top_opportunities()

@st.cache_data(ttl=60, show_spinner=False)
def _load_portfolio():
    from journal import get_open_trades
    return get_open_trades()

@st.cache_data(ttl=60, show_spinner=False)
def _load_stats():
    from journal import get_stats, get_all_trades
    return get_stats(), get_all_trades(limit=100)

@st.cache_data(ttl=600, show_spinner=False)
def _load_ipo():
    from ipo import get_ipo_data
    return get_ipo_data()

@st.cache_data(ttl=300, show_spinner=False)
def _load_health():
    from health_report import get_health_data
    return get_health_data()

@st.cache_data(ttl=300, show_spinner=False)
def _load_holdings():
    from holdings_advisor import get_all_holdings_actions
    return get_all_holdings_actions(skip_fundamentals=True)

@st.cache_data(ttl=60, show_spinner=False)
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

@st.cache_data(ttl=300, show_spinner=False)
def _load_entry():
    from journal import get_open_trades
    from entry_report import get_entry_confirmation
    trades = get_open_trades()
    return get_entry_confirmation(open_trades=trades)

@st.cache_data(ttl=3600, show_spinner=False)
def _load_weekly():
    from weekly_review import get_weekly_stats
    return get_weekly_stats()

@st.cache_data(ttl=300, show_spinner=False)
def _load_home():
    from decision_engine import (
        get_market_decision, get_capital_allocation,
        get_portfolio_health, build_ai_summary,
    )
    from holdings_advisor import get_all_holdings_actions
    from opportunity_finder import get_top_opportunities
    from breadth import get_breadth_data
    from journal import get_open_trades
    from learning import get_todays_lesson
    from exit_signals import run_exit_signals
    from drawdown import get_drawdown_stats
    from plan_engine import get_todays_plan, get_risk_warnings
    from journal import get_stats

    dd          = get_drawdown_stats()
    md          = get_market_decision(drawdown_stats=dd)
    stats       = get_stats()
    open_trades = get_open_trades()
    holdings    = get_all_holdings_actions(skip_fundamentals=True)
    breadth_data = get_breadth_data()
    opportunities = get_top_opportunities(n=5)
    exit_results  = run_exit_signals(verbose=False)

    try:
        from notify import HOLDINGS_META as _HM
        _hd = sum(m.get('allocated', 0) for m in _HM.values())
    except Exception:
        _hd = 0
    portfolio_health = get_portfolio_health(holdings, open_trades, dd, holdings_deployed=_hd)
    capital_alloc    = get_capital_allocation(md, dd, open_trades, holdings_deployed=_hd)
    ai_summary_text  = build_ai_summary(md, holdings, exit_results, capital_alloc, breadth_data)
    lesson           = get_todays_lesson()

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

def _verdict_badge(verdict):
    v = (verdict or "").upper()
    if v == "BUY":
        return _badge("BUY", "buy")
    if v == "WATCH":
        return _badge("WATCH", "watch")
    if "ZONE" in v:
        return _badge("IN ZONE", "zone")
    if v in ("SKIP", "AVOID"):
        return _badge(v, "skip")
    return _badge(v or "—", "neutral")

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
 tab_portfolio, tab_journal, tab_ipo, tab_system) = st.tabs(
    ["Home", "Market", "Screener", "Entry",
     "Portfolio", "Journal", "IPO", "System"]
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
                f'<div class="plan-card">{ai_txt}</div>',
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
            _section("Portfolio Health")
            heat = ph.get("portfolio_heat", "COOL")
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
        except Exception:
            pass


# ════════════════════════════════════════════════════════════════════════════════
# TAB 2 — MARKET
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
            st.metric("Max DD", _pct(max_dd) if max_dd else "—")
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
        if "last_scan" in st.session_state:
            st.markdown(
                f'<p style="font-family:var(--mono);font-size:11px;color:var(--zinc-500);margin:0;">'
                f'Last scan: {st.session_state["last_scan"]} · {_age(st.session_state.get("last_scan_ts"))}'
                f'</p>',
                unsafe_allow_html=True,
            )

    with hdr_r:
        if st.button("Run Full Scan", use_container_width=True, type="primary"):
            with st.spinner("Running screener (30–60s)…"):
                _load_opportunities.clear()
                st.session_state["last_scan"]    = datetime.datetime.now().strftime("%d %b %Y %H:%M")
                st.session_state["last_scan_ts"] = datetime.datetime.now().isoformat()
            st.rerun()

    try:
        opps = _load_opportunities() or []
        if not st.session_state.get("last_scan"):
            st.session_state["last_scan"]    = "Cached"
            st.session_state["last_scan_ts"] = datetime.datetime.now().isoformat()
    except Exception as e:
        opps = []
        st.error(f"Screener error: {e}")

    if opps:
        f1, f2, f3 = st.columns([1, 1, 2])
        with f1:
            min_score = st.slider("Min Score", 0, 100, 80)
        with f2:
            setup_types = sorted({o.get("setup_type", "—") for o in opps if o.get("setup_type")})
            sel_setup   = st.selectbox("Setup Type", ["All"] + setup_types)
        with f3:
            search = st.text_input("Search symbol", "")

        filtered = [
            o for o in opps
            if (o.get("score", 0) or 0) >= min_score
            and (sel_setup == "All" or o.get("setup_type") == sel_setup)
            and (not search or search.upper() in (o.get("symbol", "")).upper())
        ]

        for opp in filtered[:15]:
            sym      = opp.get("symbol", "—")
            score    = opp.get("score", 0) or 0
            setup    = opp.get("setup_type") or "—"
            conf     = opp.get("confidence_pct") or 0
            ezone_lo = opp.get("entry_zone_low")
            ezone_hi = opp.get("entry_zone_high")
            stop_p   = opp.get("stop")
            t1       = opp.get("target_1")
            t2       = opp.get("target_2")
            rr       = opp.get("rr_ratio")
            rsi      = opp.get("rsi")
            adx      = opp.get("adx")
            vol_r    = opp.get("vol_ratio")
            why      = opp.get("why_narrative") or ""
            pos_sz   = opp.get("position_size")
            pos_val  = opp.get("position_value")
            hold_d   = opp.get("expected_holding_days")

            score_color = (
                "var(--green)" if score >= 85
                else "var(--amber)" if score >= 70
                else "var(--red)"
            )

            with st.expander(f"{sym}   ·   {score}/100   ·   {setup}", expanded=False):
                st.markdown(
                    f'<div style="height:3px;background:var(--border);border-radius:2px;margin-bottom:14px;">'
                    f'<div style="height:3px;width:{min(score,100)}%;background:{score_color};border-radius:2px;"></div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    zone_str = f"₹{ezone_lo:,.0f} – ₹{ezone_hi:,.0f}" if ezone_lo and ezone_hi else "—"
                    st.metric("Entry Zone", zone_str)
                with c2:
                    st.metric("Stop",     f"₹{stop_p:,.0f}" if stop_p else "—")
                with c3:
                    st.metric("Target 1", f"₹{t1:,.0f}" if t1 else "—")
                with c4:
                    st.metric("R:R",      f"{rr:.1f}:1" if rr else "—")

                c5, c6, c7, c8 = st.columns(4)
                with c5:
                    st.metric("RSI",        f"{rsi:.1f}"  if rsi  else "—")
                with c6:
                    st.metric("ADX",        f"{adx:.1f}"  if adx  else "—")
                with c7:
                    st.metric("Vol ×",      f"{vol_r:.2f}" if vol_r else "—")
                with c8:
                    st.metric("Confidence", f"{conf:.0f}%" if conf else "—")

                if pos_sz or pos_val or hold_d:
                    c9, c10, c11 = st.columns(3)
                    with c9:
                        st.metric("Shares",   pos_sz if pos_sz else "—")
                    with c10:
                        st.metric("Pos Value", _inr(pos_val) if pos_val else "—")
                    with c11:
                        st.metric("Hold Days", f"~{hold_d}d" if hold_d else "—")

                if why:
                    bullets = why if isinstance(why, list) else [why]
                    st.markdown(
                        '<p style="font-family:var(--sans);font-size:12px;'
                        'color:var(--zinc-500);margin:8px 0 0;line-height:1.6;">'
                        + "  ".join(str(b) for b in bullets) + "</p>",
                        unsafe_allow_html=True,
                    )
    else:
        st.info("No opportunities loaded. Click **Run Full Scan** to fetch today's candidates.")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 4 — ENTRY CONFIRMATION
# ════════════════════════════════════════════════════════════════════════════════
with tab_entry:
    e_hdr_l, e_hdr_r = st.columns([3, 1])
    with e_hdr_l:
        _section("Entry Confirmation — 9:50 AM Zone Check")
    with e_hdr_r:
        if st.button("Refresh Entry", use_container_width=True):
            _load_entry.clear()
            st.rerun()

    try:
        entry_data = _load_entry() or {}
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
            stop_p   = o.get("stop")
            t1       = o.get("target_1")
            rr       = o.get("rr_ratio")
            conf     = o.get("confidence_pct") or 0
            dev      = o.get("pct_deviation")
            setup    = o.get("setup_type", "—")
            in_zone_label = o.get("time_in_zone_label", "")
            pct_to_t1 = o.get("pct_to_t1")

            badge_map = {
                "ENTRY_READY": "zone", "EXPIRED": "bad",
                "WAIT": "watch", "WATCH": "neutral", "SKIP": "skip",
            }
            badge_kind = badge_map.get(verdict, "neutral")

            with st.expander(
                f"{sym}  [{score}/100]  {setup}  — {verdict}",
                expanded=(verdict == "ENTRY_READY"),
            ):
                r1c1, r1c2, r1c3, r1c4 = st.columns(4)
                with r1c1:
                    zone_str = f"₹{zone_lo:,.0f} – ₹{zone_hi:,.0f}" if zone_lo and zone_hi else "—"
                    st.metric("Entry Zone", zone_str)
                with r1c2:
                    st.metric("Live Price", f"₹{price:,.2f}" if price else "—")
                with r1c3:
                    st.metric("Stop",     f"₹{stop_p:,.0f}" if stop_p else "—")
                with r1c4:
                    st.metric("T1",       f"₹{t1:,.0f}" if t1 else "—")

                r2c1, r2c2, r2c3, r2c4 = st.columns(4)
                with r2c1:
                    st.metric("R:R",        f"{rr:.1f}:1" if rr else "—")
                with r2c2:
                    st.metric("Confidence", f"{conf:.0f}%" if conf else "—")
                with r2c3:
                    st.metric("% in Zone",  f"{dev:+.1f}%" if dev is not None else "—")
                with r2c4:
                    st.metric("→ T1",       f"{pct_to_t1:.1f}%" if pct_to_t1 else "—")

                if in_zone_label:
                    st.markdown(
                        f'<p class="mono" style="font-size:11px;color:var(--zinc-500);margin-top:6px;">'
                        f'In zone: {in_zone_label}</p>',
                        unsafe_allow_html=True,
                    )

                why = o.get("why_narrative") or []
                if why:
                    bullets = why if isinstance(why, list) else [why]
                    st.markdown(
                        '<p style="font-family:var(--sans);font-size:12px;'
                        'color:var(--zinc-500);margin:6px 0 0;line-height:1.6;">'
                        + "  ".join(str(b) for b in bullets) + "</p>",
                        unsafe_allow_html=True,
                    )

        if en_ready:
            if "show_entry_ready" not in st.session_state:
                st.session_state["show_entry_ready"] = True
            _hdr_col, _btn_col = st.columns([7, 1])
            with _hdr_col:
                _section(f"Entry Ready ({len(en_ready)})")
            with _btn_col:
                _spacer(10)
                _lbl = "▲ Hide" if st.session_state["show_entry_ready"] else "▼ Show"
                if st.button(_lbl, key="btn_entry_ready", use_container_width=True):
                    st.session_state["show_entry_ready"] = not st.session_state["show_entry_ready"]
            if st.session_state["show_entry_ready"]:
                for o in en_ready:
                    _opp_card(o, "ENTRY_READY")
                _spacer()

        if expired:
            if "show_expired" not in st.session_state:
                st.session_state["show_expired"] = True
            _hdr_col, _btn_col = st.columns([7, 1])
            with _hdr_col:
                _section(f"Expired — Price Past T1 ({len(expired)})")
            with _btn_col:
                _spacer(10)
                _lbl = "▲ Hide" if st.session_state["show_expired"] else "▼ Show"
                if st.button(_lbl, key="btn_expired", use_container_width=True):
                    st.session_state["show_expired"] = not st.session_state["show_expired"]
            if st.session_state["show_expired"]:
                for o in expired:
                    _opp_card(o, "EXPIRED")
                _spacer()

        if wait_grp:
            if "show_wait" not in st.session_state:
                st.session_state["show_wait"] = True
            _hdr_col, _btn_col = st.columns([7, 1])
            with _hdr_col:
                _section(f"Wait — Above Zone ({len(wait_grp)})")
            with _btn_col:
                _spacer(10)
                _lbl = "▲ Hide" if st.session_state["show_wait"] else "▼ Show"
                if st.button(_lbl, key="btn_wait", use_container_width=True):
                    st.session_state["show_wait"] = not st.session_state["show_wait"]
            if st.session_state["show_wait"]:
                for o in wait_grp:
                    _opp_card(o, "WAIT")
                _spacer()

        if watch_grp:
            if "show_watch" not in st.session_state:
                st.session_state["show_watch"] = True
            _hdr_col, _btn_col = st.columns([7, 1])
            with _hdr_col:
                _section(f"Watch — Not Yet In Zone ({len(watch_grp)})")
            with _btn_col:
                _spacer(10)
                _lbl = "▲ Hide" if st.session_state["show_watch"] else "▼ Show"
                if st.button(_lbl, key="btn_watch", use_container_width=True):
                    st.session_state["show_watch"] = not st.session_state["show_watch"]
            if st.session_state["show_watch"]:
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
            rows       = []
            risk_total = 0.0
            for t in trades:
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

                rows.append({
                    "Symbol": sym,
                    "Entry":  f"₹{entry:,.2f}",
                    "Stop":   f"₹{stop_l:,.2f}" if stop_l else "—",
                    "T1":     f"₹{t1:,.2f}"     if t1     else "—",
                    "Shares": shares,
                    "Risk":   _inr(risk),
                    "Setup":  setup,
                    "Date":   ed,
                    "Alerts": " | ".join(flags) if flags else "",
                })

            df = pd.DataFrame(rows)
            try:
                st.dataframe(df, use_container_width=True, hide_index=True)
            except Exception as df_err:
                st.warning(f"Table render error: {df_err}")
                st.json(rows[:5])

            alerts = [r for r in rows if r["Alerts"]]
            for w in alerts:
                st.warning(f"**{w['Symbol']}**: {w['Alerts']}")

            st.markdown(
                f'<p class="mono" style="font-size:12px;color:var(--zinc-500);margin-top:10px;">'
                f'Positions: {len(trades)} / {MAX_POSITIONS} &nbsp;·&nbsp; Risk deployed: {_inr(risk_total)}'
                f'</p>',
                unsafe_allow_html=True,
            )

        # ── Live MTM (EOD data) ───────────────────────────────
        _spacer(20)
        _section("Live MTM P&L (End-of-Day)")
        if st.button("Refresh EOD Data", use_container_width=False):
            _load_eod.clear()
            st.rerun()

        try:
            eod = _load_eod() or {}
        except Exception as e:
            eod = {}
            st.error(f"EOD data error: {e}")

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
            st.info("Click **Refresh EOD Data** to load today's closing prices and MTM P&L.")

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
        st.metric("Avg R", f"{ar:.2f}R" if ar else "—")
    with s3:
        pf = stats.get("profit_factor")
        pf_str = "∞" if pf == float("inf") else (f"{pf:.2f}" if pf else "—")
        st.metric("Profit Factor", pf_str)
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
    if st.button("Load Weekly Stats", use_container_width=False):
        _load_weekly.clear()
        st.session_state["weekly_loaded"] = True
        st.rerun()

    if st.session_state.get("weekly_loaded"):
        try:
            wk = _load_weekly() or {}
        except Exception as e:
            wk = {}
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

    def _status_badge(status):
        s = (status or "").strip().lower()
        if "open" in s:
            return '<span class="badge ok">OPEN</span>'
        if "upcoming" in s or "coming" in s:
            return '<span class="badge watch">UPCOMING</span>'
        if "clos" in s:
            return '<span class="badge warn">CLOSING</span>'
        return f'<span class="badge neutral">{status or "—"}</span>'

    def _action_badge(rec):
        # Normalize: strip suffix symbols like "✓"/"✗", take first word only
        r = (rec or "").strip().upper().split()[0] if (rec or "").strip() else ""
        if r in ("APPLY", "BUY", "SUBSCRIBE"):
            return '<span class="badge ok">APPLY</span>'
        if r in ("AVOID", "SKIP", "NO"):
            return '<span class="badge bad">AVOID</span>'
        if r in ("NEUTRAL", "HOLD", "WAIT"):
            return '<span class="badge watch">NEUTRAL</span>'
        return f'<span class="badge neutral">{rec or "—"}</span>'

    def _gmp_html(gmp_val, gmp_pct):
        if not gmp_val:
            return '<span class="c-dim">—</span>'
        cls = "c-green" if gmp_val >= 0 else "c-red"
        pct_str = f" ({gmp_pct:+.1f}%)" if gmp_pct is not None else ""
        return f'<span class="{cls} mono">₹{gmp_val:.0f}{pct_str}</span>'

    def _ipo_table(ipos, label):
        if not ipos:
            st.markdown(
                f'<p style="font-size:12px;color:var(--zinc-500);">No {label} IPOs to show.</p>',
                unsafe_allow_html=True,
            )
            return
        # Header row
        st.markdown(
            '<div style="display:grid;grid-template-columns:2fr 1fr 1.4fr 1fr 1fr 1fr;'
            'gap:0 12px;padding:6px 12px;border-bottom:1px solid var(--bord);'
            'font-family:var(--mono);font-size:10px;color:var(--zinc-500);'
            'text-transform:uppercase;letter-spacing:0.06em;">'
            '<span>Company</span><span>Status</span><span>Dates</span>'
            '<span>Price Band</span><span>GMP</span><span>Action</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        for ipo in ipos:
            gmp_val = ipo.get("gmp") or 0
            gmp_pct = ipo.get("gmp_pct")
            pb      = ipo.get("price_band_str") or ipo.get("price_band")
            pb_str    = str(pb) if pb is not None else "—"
            reason    = (ipo.get("rec_reason") or "").replace('"', "&quot;")
            title     = f'title="{reason}"' if reason else ""
            name_safe = (ipo.get("name") or "—").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            st.markdown(
                f'<div {title} style="display:grid;grid-template-columns:2fr 1fr 1.4fr 1fr 1fr 1fr;'
                f'gap:0 12px;padding:10px 12px;border-bottom:1px solid var(--bord);'
                f'align-items:center;font-size:13px;">'
                f'<span style="font-weight:500;">{name_safe}</span>'
                f'<span>{_status_badge(ipo.get("status",""))}</span>'
                f'<span class="mono" style="font-size:11px;color:var(--zinc-400);">{ipo.get("dates","—")}</span>'
                f'<span class="mono">₹{pb_str}</span>'
                f'<span>{_gmp_html(gmp_val, gmp_pct)}</span>'
                f'<span>{_action_badge(ipo.get("rec",""))}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

    if mainboard or sme:
        st.markdown(
            '<p style="font-family:var(--mono);font-size:11px;color:var(--zinc-500);'
            'text-transform:uppercase;letter-spacing:0.06em;margin:0 0 6px;">Mainboard</p>',
            unsafe_allow_html=True,
        )
        _ipo_table(mainboard, "mainboard")

        if sme:
            _spacer(12)
            st.markdown(
                '<p style="font-family:var(--mono);font-size:11px;color:var(--zinc-500);'
                'text-transform:uppercase;letter-spacing:0.06em;margin:12px 0 6px;">SME</p>',
                unsafe_allow_html=True,
            )
            _ipo_table(sme, "SME")
    else:
        st.info("No open or upcoming IPOs right now.")

    if recent:
        _spacer(16)
        _section("Recent Listings")
        # Header
        st.markdown(
            '<div style="display:grid;grid-template-columns:2fr 1fr 1fr 1fr 1fr 1fr;'
            'gap:0 12px;padding:6px 12px;border-bottom:1px solid var(--bord);'
            'font-family:var(--mono);font-size:10px;color:var(--zinc-500);'
            'text-transform:uppercase;letter-spacing:0.06em;">'
            '<span>Company</span><span>IPO Price</span><span>Listing Price</span>'
            '<span>Listing Gain</span><span>Current</span><span>Verdict</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        for r in recent[:10]:
            lg   = r.get("listing_gain")
            lp   = r.get("live_price")
            ip   = r.get("ipo_price")
            lisp = r.get("listing_price")
            if lg is not None:
                gain_cls = "c-green" if lg >= 0 else "c-red"
                gain_html = f'<span class="{gain_cls} mono">{lg:+.1f}%</span>'
            else:
                gain_html = '<span class="c-dim">—</span>'
            verd = (r.get("verdict") or "").upper()
            if verd in ("HOLD", "BOOK PARTIAL"):
                v_cls = "watch"
            elif verd in ("EXIT", "BOOK PROFIT"):
                v_cls = "bad"
            elif verd in ("ADD", "BUY MORE"):
                v_cls = "ok"
            else:
                v_cls = "neutral"
            v_html = f'<span class="badge {v_cls}">{verd or "—"}</span>'
            ip_html   = (f'<span class="mono">₹{ip:,.0f}</span>'
                         if ip is not None else '<span class="c-dim">—</span>')
            lisp_html = (f'<span class="mono">₹{lisp:,.0f}</span>'
                         if lisp is not None else '<span class="c-dim">—</span>')
            name_safe = (r.get("name") or "—").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            st.markdown(
                f'<div style="display:grid;grid-template-columns:2fr 1fr 1fr 1fr 1fr 1fr;'
                f'gap:0 12px;padding:10px 12px;border-bottom:1px solid var(--bord);'
                f'align-items:center;font-size:13px;">'
                f'<span style="font-weight:500;">{name_safe}</span>'
                f'<span>{ip_html}</span>'
                f'<span>{lisp_html}</span>'
                f'<span>{gain_html}</span>'
                f'<span>{cur_html}</span>'
                f'<span>{v_html}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

    if ipo_data.get("error"):
        st.warning(f"Data note: {ipo_data['error']}")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 8 — SYSTEM HEALTH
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
