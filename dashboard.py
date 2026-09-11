#!/usr/bin/env python3
"""
dashboard.py — Swing Screener · Streamlit Dashboard

8 tabs:  Home · Market · Screener · Entry · Portfolio · Journal · IPO · System

Run:  python3 -m streamlit run dashboard.py --browser.gatherUsageStats false
"""

import os
import sys
import html
import datetime

import streamlit as st
import streamlit.components.v1 as components
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
from config import WATCHLIST
from market_data import get_candles
from tab_intraday import render_intraday_tab
from tab_alerts import render_alerts_tab
from ui_components import (
    inr, pct, age, score_grade,
    regime_css, signal_css, action_color,
    badge, bar,
    score_ring, metric_card, section_header, status_badge,
    journey_bar, alert_row, glass_panel, kpi_strip,
    sparkline, empty_state, ai_card, sector_bars, skeleton,
    skeleton_card, position_card, holdings_card, risk_gauge, coach_card,
    section, spacer, kpi, section_pill, signal_row, warn_card, hr_divider,
    checklist_item, status_card,
    plotly_layout,
)

_STREAMLIT_MOCKED = type(st).__module__.startswith("unittest.mock")

if _STREAMLIT_MOCKED:
    class _MockCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    def _identity_cache(*args, **kwargs):
        def _decorator(func):
            func.clear = lambda: None
            return func
        return _decorator

    st.cache_data = _identity_cache
    st.session_state = {}
    st.tabs = lambda labels: [_MockCtx() for _ in labels]
    st.columns = lambda spec, **kwargs: [_MockCtx() for _ in range(spec if isinstance(spec, int) else len(spec))]
    st.container = lambda *args, **kwargs: _MockCtx()
    st.expander = lambda *args, **kwargs: _MockCtx()
    st.spinner = lambda *args, **kwargs: _MockCtx()
    st.button = lambda *args, **kwargs: False
    st.toggle = lambda *args, **kwargs: False
    st.checkbox = lambda *args, **kwargs: False
    st.radio = lambda label, options, *args, **kwargs: options[0] if options else None
    st.selectbox = lambda label, options, *args, **kwargs: options[0] if options else None
    st.multiselect = lambda *args, **kwargs: []
    st.text_input = lambda *args, **kwargs: ""
    st.text_area = lambda *args, **kwargs: ""
    st.file_uploader = lambda *args, **kwargs: None
    st.rerun = lambda *args, **kwargs: None
    st.number_input = lambda *args, **kwargs: 0
    st.slider = lambda *args, **kwargs: 0
    st.date_input = lambda *args, **kwargs: datetime.date.today()
    st.time_input = lambda *args, **kwargs: datetime.datetime.now().time()
    components.html = lambda *args, **kwargs: None
    render_market_intel_tab = lambda: None
    render_intraday_tab = lambda: None
    render_alerts_tab = lambda: None

# ── Path setup ─────────────────────────────────────────────────────────────────
_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

# ── Config constants ───────────────────────────────────────────────────────────
try:
    from config import CAPITAL, MAX_POSITIONS
except Exception as _cfg_err:
    CAPITAL       = 300_000
    MAX_POSITIONS = 10
    # Surface on dashboard after page config is set (deferred warning below)

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Swing Screener",
    page_icon="▲",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Auto-refresh every 10 minutes during market hours ─────────────────────────
_now = datetime.datetime.now()
if _now.weekday() < 5 and datetime.time(9, 15) <= _now.time() <= datetime.time(15, 35):
    components.html(
        "<script>setTimeout(function(){window.parent.location.reload()},600000)</script>",
        height=0,
    )

# ── gstack Design System CSS ───────────────────────────────────────────────────
st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">

<style>
:root {
  --bg-base:        #05050A;
  --bg-surface:     #0D0D17;
  --bg-elevated:    #13131F;
  --bg-glass:       rgba(255,255,255,0.03);
  --bg-glass-hover: rgba(255,255,255,0.05);
  --base:       #05050A;
  --surface:    #0D0D17;
  --surface-2:  #13131F;
  --border:     rgba(255,255,255,0.06);
  --border-2:   rgba(255,255,255,0.12);
  --accent:         #7C6EFA;
  --accent-bright:  #9D90FF;
  --accent-dim:     rgba(124,110,250,0.15);
  --accent-glow:    rgba(124,110,250,0.30);
  --border-accent:  rgba(124,110,250,0.30);
  --border-hover:   rgba(255,255,255,0.12);
  --amber:      #7C6EFA;
  --amber-dim:  #9D90FF;
  --amber-muted:#2A2550;
  --gain:       #00D4AA;
  --gain-dim:   rgba(0,212,170,0.12);
  --loss:       #FF4757;
  --loss-dim:   rgba(255,71,87,0.12);
  --warn:       #FFB547;
  --warn-dim:   rgba(255,181,71,0.12);
  --info:       #4FC3F7;
  --info-dim:   rgba(79,195,247,0.12);
  --green:      #00D4AA;
  --red:        #FF4757;
  --orange:     #FFB547;
  --blue:       #4FC3F7;
  --text-primary:   #F0F0F8;
  --text-secondary: #8A8AA8;
  --text-muted:     #4A4A68;
  --text-inverse:   #05050A;
  --text:       #F0F0F8;
  --text-dim:   #8A8AA8;
  --zinc-400:   #8A8AA8;
  --zinc-500:   #6A6A88;
  --zinc-600:   #4A4A68;
  --gain-bg:     rgba(16, 185, 129, 0.08);
  --loss-bg:     rgba(239, 68, 68, 0.08);
  --warn-bg:     rgba(245, 158, 11, 0.08);
  --info-bg:     rgba(99, 102, 241, 0.08);
  --accent-muted: rgba(124, 110, 250, 0.15);
  --border-medium: rgba(255, 255, 255, 0.12);
  --radius-card: 16px;
  --radius-btn:  10px;
  --radius-pill: 9999px;
  --radius-xl:   16px;
  --font-sans: 'Inter', 'SF Pro Display', -apple-system, BlinkMacSystemFont, system-ui, sans-serif;
  --font-mono: 'JetBrains Mono', 'Fira Code', monospace;
  --mono: 'JetBrains Mono', 'Fira Code', monospace;
  --sans: 'Inter', 'SF Pro Display', -apple-system, system-ui, sans-serif;
}
html, body, [data-testid="stApp"] {
  background-color: var(--bg-base) !important;
  background-image:
    radial-gradient(1200px 600px at 15% -10%, rgba(124,110,250,0.10), transparent 60%),
    radial-gradient(1000px 500px at 90% 0%, rgba(0,212,170,0.05), transparent 55%);
  background-attachment: fixed;
  font-family: var(--font-sans);
  color: var(--text-primary);
  -webkit-font-smoothing: antialiased;
}
#MainMenu, footer, [data-testid="stToolbar"],
[data-testid="stDecoration"], header, .stDeployButton { display: none !important; }
[data-testid="stSidebar"] { background: var(--bg-surface) !important; }
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.10); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--accent-glow); }
[data-testid="stAppViewContainer"] > .main > .block-container {
  padding: 0.75rem 1.5rem 2.5rem !important;
  max-width: 1600px !important;
}
[data-testid="stTabs"] [role="tablist"] {
  gap: 4px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 5px;
  margin-bottom: 6px;
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  box-shadow: 0 4px 24px rgba(0,0,0,0.35);
}
[data-testid="stTabs"] [role="tab"] {
  font-family: var(--font-sans) !important;
  font-size: 12.5px !important;
  font-weight: 500 !important;
  color: var(--text-muted) !important;
  padding: 8px 16px !important;
  border-radius: 11px !important;
  border-bottom: none !important;
  letter-spacing: 0.02em;
  transition: all 150ms ease;
}
[data-testid="stTabs"] [role="tab"]:hover {
  color: var(--text-primary) !important;
  background: var(--bg-glass-hover) !important;
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  color: var(--accent-bright) !important;
  background: var(--accent-dim) !important;
  border: 1px solid var(--border-accent) !important;
  box-shadow: 0 0 0 1px rgba(124,110,250,0.10), 0 2px 12px rgba(124,110,250,0.15);
}
[data-testid="stTabs"] [data-baseweb="tab-highlight"],
[data-testid="stTabs"] [data-baseweb="tab-border"] { display: none !important; }
.stButton > button {
  font-family: var(--font-sans) !important;
  font-size: 12.5px !important;
  font-weight: 600 !important;
  border-radius: var(--radius-btn) !important;
  border: 1px solid var(--border) !important;
  background: var(--bg-glass) !important;
  color: var(--text-secondary) !important;
  transition: all 150ms ease !important;
  letter-spacing: 0.02em;
  backdrop-filter: blur(12px);
}
.stButton > button:hover {
  border-color: var(--border-accent) !important;
  color: var(--accent-bright) !important;
  background: var(--accent-dim) !important;
  transform: translateY(-1px);
}
.stButton > button[kind="primary"],
.stButton > button[data-testid*="primary"] {
  background: linear-gradient(135deg, var(--accent), var(--accent-bright)) !important;
  color: #fff !important;
  border-color: transparent !important;
  font-weight: 700 !important;
  box-shadow: 0 4px 18px rgba(124,110,250,0.35);
}
.stButton > button[kind="primary"]:hover { filter: brightness(1.08); color: #fff !important; }
[data-testid="metric-container"],
[data-testid="stMetric"] {
  background: var(--bg-surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  padding: 16px 18px !important;
  transition: all 0.2s ease;
}
[data-testid="stMetric"]:hover {
  border-color: var(--border-hover) !important;
  background: var(--bg-elevated) !important;
  transform: translateY(-1px);
  box-shadow: 0 8px 32px rgba(0,0,0,0.40);
}
[data-testid="stMetricLabel"] > div {
  font-family: var(--font-sans) !important;
  font-size: 11px !important;
  font-weight: 600 !important;
  text-transform: uppercase !important;
  letter-spacing: 0.08em !important;
  color: var(--text-muted) !important;
}
[data-testid="stMetricValue"] > div {
  font-family: var(--font-mono) !important;
  font-size: 1.5rem !important;
  font-weight: 700 !important;
  color: var(--text-primary) !important;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}
[data-testid="stMetricDelta"] { font-family: var(--font-mono) !important; font-size: 12px !important; }
[data-testid="stExpander"] {
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  background: var(--bg-surface) !important;
  margin-bottom: 10px !important;
  overflow: hidden;
  transition: all 0.2s ease;
}
[data-testid="stExpander"]:hover {
  border-color: var(--border-hover) !important;
  box-shadow: 0 8px 32px rgba(0,0,0,0.35);
}
[data-testid="stExpander"] summary {
  font-family: var(--font-mono) !important;
  font-size: 13px !important;
  font-weight: 500 !important;
  color: var(--text-primary) !important;
  padding: 14px 18px !important;
}
[data-testid="stExpander"] summary:hover { color: var(--accent-bright) !important; }
[data-testid="stExpander"] .streamlit-expanderContent {
  border-top: 1px solid var(--border) !important;
  padding: 16px 18px !important;
}
[data-testid="stDataFrame"] {
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  overflow: hidden;
}
[data-testid="stDataFrame"] * { font-family: var(--font-mono) !important; font-size: 12px !important; }
[data-testid="stSlider"] [role="slider"] { background: var(--accent) !important; }
[data-baseweb="input"], [data-baseweb="select"] > div {
  background: var(--bg-glass) !important;
  border-color: var(--border) !important;
  border-radius: var(--radius-btn) !important;
}
[data-testid="stTextInput"] input,
[data-testid="stSelectbox"] select {
  background: var(--bg-glass) !important;
  border-color: var(--border) !important;
  color: var(--text-primary) !important;
  font-family: var(--font-sans) !important;
}
[data-testid="stProgress"] > div > div {
  background: linear-gradient(90deg, var(--accent), var(--accent-bright)) !important;
}
[data-testid="stProgress"] > div { background: var(--border) !important; border-radius: 4px !important; }
[data-testid="stAlert"] { border-radius: var(--radius-card) !important; border: 1px solid !important; backdrop-filter: blur(12px); }
[data-testid="stAlert"][kind="info"]    { background: var(--info-dim) !important; border-color: rgba(79,195,247,0.25) !important; }
[data-testid="stAlert"][kind="warning"] { background: var(--warn-dim) !important; border-color: rgba(255,181,71,0.25) !important; }
[data-testid="stAlert"][kind="error"]   { background: var(--loss-dim) !important; border-color: rgba(255,71,87,0.25) !important; }
[data-testid="stAlert"][kind="success"] { background: var(--gain-dim) !important; border-color: rgba(0,212,170,0.25) !important; }
[data-testid="stCode"] pre, .stCode pre {
  background: var(--bg-surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-card) !important;
  font-family: var(--font-mono) !important;
  font-size: 12px !important;
  color: var(--text-secondary) !important;
}
hr { border-color: var(--border) !important; }
.premium-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 20px;
  transition: all 0.2s ease;
}
.premium-card:hover {
  border-color: var(--border-hover);
  background: var(--bg-elevated);
  transform: translateY(-1px);
  box-shadow: 0 8px 32px rgba(0,0,0,0.40);
}
.glass-card {
  background: var(--bg-glass);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border: 1px solid var(--border);
  border-radius: 16px;
}
.app-brand { display:flex; align-items:center; gap:12px; margin: 0 0 2px; }
.app-logo {
  width:34px;height:34px;border-radius:10px;
  background: linear-gradient(135deg, var(--accent), var(--accent-bright));
  display:flex;align-items:center;justify-content:center;
  font-size:18px;color:#fff;font-weight:800;
  box-shadow: 0 4px 18px rgba(124,110,250,0.40);
}
.app-title { font-family: var(--font-sans); font-size: 1.15rem; font-weight: 800; letter-spacing:-0.02em; color: var(--text-primary); margin:0; line-height:1.1; }
.app-sub { font-family: var(--font-mono); font-size: 11px; color: var(--text-muted); letter-spacing: 0.04em; margin: 0; }
.hero-section {
  display:flex; align-items:center; justify-content:space-between; gap:24px; flex-wrap:wrap;
  background: linear-gradient(135deg, rgba(124,110,250,0.10), rgba(0,212,170,0.03)), var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 24px 28px;
  box-shadow: 0 12px 48px rgba(0,0,0,0.35);
}
.hero-label { font-family: var(--font-sans); font-size: 11px; font-weight: 600; letter-spacing: 0.10em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 6px; }
.hero-value { font-family: var(--font-mono); font-size: 48px; font-weight: 700; letter-spacing: -0.03em; color: var(--text-primary); font-variant-numeric: tabular-nums; line-height:1; }
.hero-change { font-family: var(--font-mono); font-size: 14px; margin-top: 8px; font-weight:500; }
.hero-change.positive { color: var(--gain); }
.hero-change.negative { color: var(--loss); }
.hero-kpis { display:flex; gap:14px; flex-wrap:wrap; }
.kpi-item {
  font-family: var(--font-sans); font-size: 10.5px; font-weight:600; letter-spacing:0.06em;
  text-transform:uppercase; color: var(--text-muted);
  background: var(--bg-glass); border:1px solid var(--border);
  border-radius: 14px; padding: 12px 16px; min-width: 92px;
}
.kpi-item span { display:block; margin-top:6px; font-family: var(--font-mono); font-size: 18px; font-weight:700; letter-spacing:-0.01em; color: var(--text-primary); text-transform:none; }
.kpi-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  padding: 16px 20px;
  transition: all 0.2s ease;
  position: relative;
  overflow: hidden;
}
.kpi-card::before {
  content:''; position:absolute; inset:0 0 auto 0; height:2px;
  background: linear-gradient(90deg, transparent, var(--accent-glow), transparent);
  opacity:0; transition:opacity 0.2s ease;
}
.kpi-card:hover {
  border-color: var(--border-hover);
  background: var(--bg-elevated);
  transform: translateY(-1px);
  box-shadow: 0 8px 32px rgba(0,0,0,0.40);
}
.kpi-card:hover::before { opacity:1; }
.kpi-label { font-family: var(--font-sans); font-size: 10.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-muted); margin-bottom: 6px; }
.kpi-value { font-family: var(--font-mono); font-size: 1.5rem; font-weight: 700; color: var(--text-primary); font-variant-numeric: tabular-nums; line-height: 1.15; letter-spacing:-0.02em; }
.section-header {
  font-family: var(--font-sans);
  font-size: 11px; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.10em;
  color: var(--text-muted);
  margin: 0 0 14px 0; padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
  display:flex; align-items:center; gap:8px;
}
.section-header::before {
  content:''; width:3px; height:12px; border-radius:2px;
  background: linear-gradient(180deg, var(--accent), var(--accent-bright));
}
.c-amber  { color: var(--warn) !important; }
.c-green  { color: var(--gain) !important; }
.c-red    { color: var(--loss) !important; }
.c-orange { color: var(--warn) !important; }
.c-dim    { color: var(--text-muted) !important; }
.c-text   { color: var(--text-primary) !important; }
.c-blue   { color: var(--info) !important; }
.c-accent { color: var(--accent-bright) !important; }
.value-glow-green { color: var(--gain); filter: drop-shadow(0 0 8px rgba(0,212,170,0.30)); }
.value-glow-red   { color: var(--loss); filter: drop-shadow(0 0 8px rgba(255,71,87,0.30)); }
.regime-bull { color: var(--gain); text-shadow: 0 0 20px rgba(0,212,170,0.40); }
.regime-side { color: var(--warn); text-shadow: 0 0 20px rgba(255,181,71,0.40); }
.regime-bear { color: var(--loss); text-shadow: 0 0 20px rgba(255,71,87,0.40); }
.badge {
  display: inline-flex; align-items: center;
  padding: 3px 11px; border-radius: var(--radius-pill);
  font-family: var(--font-mono);
  font-size: 11px; font-weight: 600; letter-spacing: 0.04em; line-height: 1.5;
}
.badge-buy    { background: var(--gain-dim);  color: var(--gain); border: 1px solid rgba(0,212,170,0.25); }
.badge-watch  { background: var(--warn-dim);  color: var(--warn); border: 1px solid rgba(255,181,71,0.25); }
.badge-skip   { background: var(--loss-dim);  color: var(--loss); border: 1px solid rgba(255,71,87,0.25); }
.badge-zone   { background: var(--info-dim);  color: var(--info); border: 1px solid rgba(79,195,247,0.25); }
.badge-ok     { background: var(--gain-dim);  color: var(--gain); border: 1px solid rgba(0,212,170,0.25); }
.badge-warn   { background: var(--warn-dim);  color: var(--warn); border: 1px solid rgba(255,181,71,0.25); }
.badge-bad    { background: var(--loss-dim);  color: var(--loss); border: 1px solid rgba(255,71,87,0.25); }
.badge-neutral{ background: rgba(138,138,168,0.12); color: var(--text-secondary); border: 1px solid rgba(138,138,168,0.20); }
.badge-entry-ready {
  background: var(--gain-dim); color: var(--gain);
  border: 1px solid rgba(0,212,170,0.20);
  padding: 3px 10px; border-radius: 20px;
  font-size: 11px; font-weight: 600; letter-spacing: 0.05em;
}
.signal-row {
  display: flex; align-items: baseline; gap: 8px;
  padding: 7px 0; border-bottom: 1px solid var(--border);
  font-family: var(--font-mono); font-size: 12px;
}
.signal-row:last-child { border-bottom: none; }
.signal-name { color: var(--text-secondary); flex: 1; }
.signal-val  { font-weight: 600; }
.tbl-header { padding: 6px 14px; border-bottom: 1px solid var(--border); font-family: var(--font-mono); font-size: 10px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.06em; }
.mono { font-family: var(--font-mono) !important; font-variant-numeric: tabular-nums; }
.text-muted { color: var(--text-muted); }
.warn-card {
  background: var(--warn-dim);
  border: 1px solid rgba(255,181,71,0.20);
  border-radius: 12px; padding: 11px 15px; margin-bottom: 8px;
  font-family: var(--font-mono); font-size: 12px; color: var(--text-secondary);
}
.plan-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: 14px; padding: 14px 18px; margin-bottom: 10px;
  font-family: var(--font-sans); font-size: 13px; line-height: 1.7;
}
.ai-card {
  position: relative;
  background: linear-gradient(120deg, rgba(124,110,250,0.10) 0%, rgba(0,212,170,0.03) 60%, transparent 100%), var(--bg-surface);
  border: 1px solid var(--border-accent);
  border-radius: 16px; padding: 18px 22px; margin-bottom: 10px;
  font-family: var(--font-sans); font-size: 13px; line-height: 1.75;
  color: var(--text-primary);
  box-shadow: 0 8px 32px rgba(0,0,0,0.30);
}
.ai-card .ai-card-label { display: block; font-family: var(--font-mono); font-size: 10px; letter-spacing: 0.10em; color: var(--accent-bright); margin-bottom: 8px; text-transform: uppercase; }
.verdict-go      { color: var(--gain); background: var(--gain-dim); border: 1px solid rgba(0,212,170,0.25); }
.verdict-caution { color: var(--warn); background: var(--warn-dim); border: 1px solid rgba(255,181,71,0.25); }
.verdict-nogo    { color: var(--loss); background: var(--loss-dim); border: 1px solid rgba(255,71,87,0.25); }
.trade-card, .position-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 16px; padding: 16px 18px; margin-bottom: 12px;
  transition: all 0.2s ease;
}
.trade-card:hover, .position-card:hover {
  border-color: var(--border-hover);
  background: var(--bg-elevated);
  box-shadow: 0 8px 32px rgba(0,0,0,0.40);
}
.tc-head { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.tc-symbol { font-family: var(--font-mono); font-size: 17px; font-weight: 700; color: var(--text-primary); letter-spacing:-0.01em; }
.tc-company { font-family: var(--font-sans); font-size: 11px; color: var(--text-muted); margin-top:2px; }
.ai-narrative {
  background: var(--bg-glass);
  border: 1px solid var(--border);
  border-left: 2px solid var(--accent);
  border-radius: 12px; padding: 11px 14px; margin-top: 12px;
}
.ai-narrative .ai-label { font-family: var(--font-mono); font-size: 9.5px; letter-spacing: 0.08em; color: var(--accent-bright); text-transform: uppercase; margin-bottom: 5px; }
.ai-narrative .ai-text { font-family: var(--font-sans); font-size: 12px; color: var(--text-secondary); line-height: 1.6; }
.holdings-strip { display:flex; gap:12px; overflow-x:auto; padding: 4px 2px 12px; }
.holding-chip {
  flex: 0 0 auto; min-width: 132px;
  background: var(--bg-surface); border:1px solid var(--border);
  border-radius: 14px; padding: 12px 14px; transition: all 0.2s ease;
}
.holding-chip:hover { border-color: var(--border-hover); transform: translateY(-1px); background: var(--bg-elevated); }
.holding-chip .hc-sym { font-family: var(--font-mono); font-size: 13px; font-weight: 700; color: var(--text-primary); }
.holding-chip .hc-meta { font-family: var(--font-sans); font-size: 10px; color: var(--text-muted); margin-top:3px; }
@keyframes countUp { from { opacity:0; transform: translateY(8px); } to { opacity:1; transform: translateY(0); } }
.animated-value { animation: countUp 0.5s ease forwards; }
@keyframes pulse { 0%,100% { opacity:1; transform: scale(1); } 50% { opacity:0.45; transform: scale(1.25); } }
.live-dot { width:6px; height:6px; border-radius:50%; background: var(--gain); display:inline-block; animation: pulse 2s infinite; box-shadow:0 0 8px rgba(0,212,170,0.6); }
.closed-dot { width:6px; height:6px; border-radius:50%; background: var(--text-muted); display:inline-block; }
@keyframes shimmer { 0% { background-position:-200% 0; } 100% { background-position:200% 0; } }
.skeleton { background: linear-gradient(90deg, var(--bg-surface) 25%, var(--bg-elevated) 50%, var(--bg-surface) 75%); background-size: 200% 100%; animation: shimmer 1.5s infinite; border-radius: 8px; }
[data-testid="stCaptionContainer"], .stCaption, small { color: var(--text-muted) !important; }

/* ══ HOME PAGE COMPONENTS ══════════════════════════════════════════════════ */

/* Command strip */
.cmd-strip {
  display: flex; align-items: center; gap: 16px; flex-wrap: nowrap;
  background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: 12px; padding: 10px 18px;
  font-family: var(--font-mono); font-size: 12.5px;
  color: var(--text-secondary); margin-bottom: 16px;
  overflow-x: auto; white-space: nowrap; scrollbar-width: none;
}
.cmd-strip::-webkit-scrollbar { display: none; }
.cmd-regime { font-weight: 700; font-size: 13px; }
.cmd-sep { color: rgba(255,255,255,0.10); user-select: none; padding: 0 4px; }
.cmd-stat { display: inline-flex; align-items: center; gap: 7px; }
.cmd-lbl { font-size: 9px; letter-spacing: 0.10em; text-transform: uppercase; color: var(--text-muted); }
.cmd-time { margin-left: auto; color: var(--text-muted); font-size: 11px; }

/* Today's Directive */
.directive-card {
  background: linear-gradient(135deg, rgba(99,102,241,0.08) 0%, rgba(99,102,241,0.02) 60%, transparent 100%), var(--bg-surface);
  border: 1px solid var(--border); border-left: 3px solid var(--accent);
  border-radius: 16px; padding: 22px; height: 100%;
  box-shadow: 0 4px 24px rgba(0,0,0,0.25);
}
.dc-label { font-family: var(--font-sans); font-size: 10px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 12px; }
.dc-action { font-family: var(--font-sans); font-size: 21px; font-weight: 700; color: var(--text-primary); line-height: 1.25; margin-bottom: 14px; letter-spacing: -0.02em; }
.dc-meta { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin-bottom: 16px; font-family: var(--font-mono); font-size: 12px; }
.dc-regime { font-weight: 700; font-size: 12px; }
.dc-rules { margin-top: 10px; border-top: 1px solid var(--border); padding-top: 12px; }
.dc-rules-label { font-family: var(--font-sans); font-size: 9.5px; font-weight: 600; letter-spacing: 0.12em; color: var(--text-muted); text-transform: uppercase; margin-bottom: 8px; }
.rule-item { font-family: var(--font-mono); font-size: 12px; color: var(--text-secondary); padding: 5px 0; border-bottom: 1px solid var(--border); }
.rule-item:last-child { border-bottom: none; }

/* Capital Status */
.capital-card {
  background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: 16px; padding: 22px; height: 100%;
  box-shadow: 0 4px 24px rgba(0,0,0,0.25);
}
.cc-label { font-family: var(--font-sans); font-size: 10px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 12px; }
.cc-main { font-family: var(--font-mono); font-size: 32px; font-weight: 700; color: var(--text-primary); letter-spacing: -0.03em; line-height: 1; }
.cc-sublabel { font-family: var(--font-sans); font-size: 11px; color: var(--text-muted); margin: 6px 0 16px; }
.cc-bar-track { height: 6px; background: rgba(255,255,255,0.06); border-radius: 3px; overflow: hidden; margin-bottom: 8px; }
.cc-bar-fill { height: 100%; border-radius: 3px; }
.cc-meta { font-family: var(--font-mono); font-size: 11px; color: var(--text-muted); margin-bottom: 16px; }
.cc-pills { display: flex; flex-wrap: wrap; gap: 6px; }
.cc-pill { font-family: var(--font-mono); font-size: 10.5px; background: var(--bg-glass); border: 1px solid var(--border); border-radius: 8px; padding: 4px 10px; color: var(--text-secondary); }

/* Portfolio Health */
.health-card {
  background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: 16px; padding: 22px; height: 100%;
  box-shadow: 0 4px 24px rgba(0,0,0,0.25);
}
.hc-label { font-family: var(--font-sans); font-size: 10px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 12px; }
.hc-heat { display: inline-block; font-family: var(--font-mono); font-size: 13px; font-weight: 700; letter-spacing: 0.08em; padding: 4px 12px; border-radius: 8px; margin-bottom: 16px; }
.hc-stats { display: flex; flex-direction: column; gap: 10px; }
.hc-row { display: flex; align-items: center; gap: 8px; font-family: var(--font-mono); font-size: 12px; }
.hc-stat-lbl { color: var(--text-muted); font-size: 10.5px; min-width: 82px; flex-shrink: 0; }
.hc-stat-bar-wrap { flex: 1; height: 4px; background: rgba(255,255,255,0.06); border-radius: 2px; overflow: hidden; }
.hc-stat-bar { height: 100%; border-radius: 2px; }
.hc-stat-val { font-weight: 600; color: var(--text-primary); text-align: right; min-width: 52px; font-size: 12px; }
.hc-corr { font-family: var(--font-sans); font-size: 11px; color: var(--warn); background: var(--warn-dim); border-radius: 8px; padding: 6px 10px; margin-top: 12px; }

/* Open Positions Strip */
.pos-strip { display: flex; gap: 12px; overflow-x: auto; padding: 4px 2px 8px; scrollbar-width: thin; }
.pos-mini-card {
  flex: 0 0 154px; background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: 14px; padding: 14px 16px; transition: all 0.2s ease;
}
.pos-mini-card:hover { border-color: var(--border-hover); background: var(--bg-elevated); transform: translateY(-2px); box-shadow: 0 8px 24px rgba(0,0,0,0.35); }
.pmc-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.pmc-sym { font-family: var(--font-mono); font-size: 13px; font-weight: 700; color: var(--text-primary); }
.pos-verdict { font-family: var(--font-mono); font-size: 9px; font-weight: 600; padding: 2px 7px; border-radius: 6px; letter-spacing: 0.05em; }
.pmc-pnl { font-family: var(--font-mono); font-size: 16px; font-weight: 700; margin-bottom: 2px; line-height: 1.2; }
.pmc-pct { font-size: 12px; font-weight: 500; }
.pmc-meta { display: flex; flex-direction: column; gap: 2px; font-family: var(--font-mono); font-size: 10px; color: var(--text-muted); margin: 8px 0 6px; }
.pmc-bar-track { height: 3px; background: rgba(255,255,255,0.06); border-radius: 2px; overflow: hidden; }
.pmc-bar-fill { height: 100%; border-radius: 2px; background: linear-gradient(90deg, var(--loss) 0%, var(--warn) 50%, var(--gain) 100%); }

/* Featured Opportunity */
.opp-featured-card {
  background: linear-gradient(135deg, rgba(16,185,129,0.06) 0%, rgba(16,185,129,0.01) 50%, var(--bg-surface) 100%);
  border: 1px solid rgba(16,185,129,0.18);
  border-radius: 16px; padding: 20px;
  box-shadow: 0 4px 24px rgba(0,0,0,0.25);
}
.ofc-header { display: flex; align-items: center; gap: 14px; margin-bottom: 18px; }
.ofc-score-ring {
  width: 52px; height: 52px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0; position: relative;
}
.ofc-score-inner {
  position: absolute; inset: 5px; border-radius: 50%;
  background: var(--bg-surface);
  display: flex; align-items: center; justify-content: center;
  font-family: var(--font-mono); font-size: 15px; font-weight: 700; color: var(--text-primary);
}
.ofc-title { flex: 1; min-width: 0; }
.ofc-sym { font-family: var(--font-mono); font-size: 18px; font-weight: 700; color: var(--text-primary); letter-spacing: -0.01em; }
.ofc-name { font-family: var(--font-sans); font-size: 11px; color: var(--text-muted); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ofc-journey { margin-bottom: 16px; }
.ofc-journey-labels { display: flex; justify-content: space-between; font-family: var(--font-mono); font-size: 11px; color: var(--text-secondary); margin-bottom: 10px; }
.ojl { display: block; font-size: 9px; letter-spacing: 0.10em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 2px; }
.ofc-journey-track { height: 6px; background: rgba(255,255,255,0.06); border-radius: 3px; position: relative; }
.ofc-journey-fill { height: 100%; background: linear-gradient(90deg, var(--gain), rgba(16,185,129,0.35)); border-radius: 3px; }
.ofc-journey-dot { position: absolute; top: 50%; transform: translate(-50%, -50%); width: 12px; height: 12px; border-radius: 50%; background: var(--gain); border: 2px solid var(--bg-surface); box-shadow: 0 0 8px rgba(16,185,129,0.7); }
.ofc-stats { display: grid; grid-template-columns: repeat(3,1fr); gap: 0; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; margin-bottom: 14px; }
.ofc-stat { padding: 10px 12px; border-right: 1px solid var(--border); background: var(--bg-glass); }
.ofc-stat:last-child { border-right: none; }
.ofc-stat-l { display: block; font-family: var(--font-sans); font-size: 9px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 4px; }
.ofc-stat strong { font-family: var(--font-mono); font-size: 13px; font-weight: 700; color: var(--text-primary); }
.ofc-reason { font-family: var(--font-sans); font-size: 12px; color: var(--text-secondary); line-height: 1.6; background: var(--bg-glass); border: 1px solid var(--border); border-left: 2px solid var(--gain); border-radius: 10px; padding: 10px 14px; }

/* Today's Lesson */
.lesson-card {
  background: linear-gradient(135deg, rgba(99,102,241,0.07) 0%, var(--bg-surface) 100%);
  border: 1px solid rgba(99,102,241,0.15);
  border-radius: 16px; padding: 22px; height: 100%;
  box-shadow: 0 4px 24px rgba(0,0,0,0.25);
}
.lc-label { font-family: var(--font-sans); font-size: 10px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--accent-bright); margin-bottom: 10px; }
.lc-title { font-family: var(--font-sans); font-size: 15px; font-weight: 700; color: var(--text-primary); margin-bottom: 12px; line-height: 1.3; }
.lc-body { font-family: var(--font-sans); font-size: 13px; color: var(--text-secondary); line-height: 1.75; margin-bottom: 14px; }
.lc-application { font-family: var(--font-mono); font-size: 11.5px; color: var(--accent-bright); background: var(--accent-dim); border-radius: 8px; padding: 8px 12px; line-height: 1.5; }

/* Empty state */
.empty-state { font-family: var(--font-mono); font-size: 12px; color: var(--text-muted); background: var(--bg-glass); border: 1px dashed var(--border); border-radius: 12px; padding: 20px 24px; text-align: center; }

/* ── Sprint 1.5: Hero Opportunity Card ──────────────────────────────── */
.opp-hero-card {
  background: linear-gradient(160deg, rgba(16,185,129,.08) 0%, rgba(16,185,129,.02) 40%, var(--bg-surface) 80%);
  border: 1px solid rgba(16,185,129,.20); border-radius: 20px; padding: 22px;
  box-shadow: 0 8px 40px rgba(0,0,0,.30), 0 0 0 1px rgba(16,185,129,.04);
}
.ohc-header { display:flex; align-items:flex-start; gap:16px; margin-bottom:16px; }
.ohc-ring-wrap { flex-shrink:0; }
.ohc-title-group { flex:1; min-width:0; }
.ohc-sym { font-family:var(--font-mono); font-size:20px; font-weight:800; color:var(--text-primary); letter-spacing:-0.02em; }
.ohc-name { font-family:var(--font-sans); font-size:11.5px; color:var(--text-muted); margin:3px 0 8px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.ohc-tags { display:flex; gap:5px; flex-wrap:wrap; }
.tag-pill { font-family:var(--font-mono); font-size:10px; font-weight:600; padding:2px 9px; border-radius:6px; letter-spacing:.04em; background:var(--bg-glass); border:1px solid var(--border); color:var(--text-secondary); }
.tag-sector  { background:rgba(99,102,241,.12); border-color:rgba(99,102,241,.25); color:var(--accent-bright); }
.tag-pattern { background:rgba(16,185,129,.10); border-color:rgba(16,185,129,.25); color:var(--gain); }
.tag-risk-medium { background:rgba(251,191,36,.10); border-color:rgba(251,191,36,.25); color:var(--warn); }
.tag-risk-low    { background:rgba(16,185,129,.10); border-color:rgba(16,185,129,.25); color:var(--gain); }
.tag-risk-high   { background:rgba(244,63,94,.10);  border-color:rgba(244,63,94,.25);  color:var(--loss); }
.ohc-sparkline { margin:0 0 16px; opacity:.85; overflow:hidden; border-radius:8px; }
.ohc-journey { margin-bottom:16px; }
.ohc-journey-track { display:flex; height:9px; border-radius:6px; overflow:hidden; gap:1px; margin-bottom:10px; }
.ohc-j-seg   { height:100%; }
.ohc-j-stop  { background:rgba(244,63,94,.25); flex:2; }
.ohc-j-entry { background:rgba(99,102,241,.35); flex:2; }
.ohc-j-t1    { background:rgba(16,185,129,.30); flex:2; }
.ohc-j-t2    { background:rgba(16,185,129,.50); flex:2; }
.ohc-j-t3    { background:rgba(16,185,129,.70); flex:2; }
.ohc-journey-lbls { display:grid; grid-template-columns:repeat(5,1fr); gap:2px; }
.ojl2 { display:flex; flex-direction:column; gap:1px; }
.ojl2-top { font-family:var(--font-mono); font-size:9px; letter-spacing:.09em; text-transform:uppercase; color:var(--text-muted); }
.ojl2-val { font-family:var(--font-mono); font-size:11.5px; font-weight:700; }
.ohc-stats-row { display:grid; grid-template-columns:repeat(4,1fr); background:var(--border); border:1px solid var(--border); border-radius:12px; overflow:hidden; margin-bottom:14px; gap:1px; }
.ohc-stat-cell { background:var(--bg-surface); padding:10px 12px; }
.osc-l { font-family:var(--font-sans); font-size:9px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); display:block; margin-bottom:3px; }
.osc-v { font-family:var(--font-mono); font-size:13px; font-weight:700; color:var(--text-primary); }
.tech-badge-row { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:14px; }
.tech-badge { font-family:var(--font-mono); font-size:11px; font-weight:600; padding:4px 10px; border-radius:8px; background:var(--bg-glass); border:1px solid var(--border); color:var(--text-secondary); }
.score-breakdown { margin-bottom:14px; border:1px solid var(--border); border-radius:12px; overflow:hidden; }
.sbd-title { font-family:var(--font-sans); font-size:9.5px; font-weight:600; letter-spacing:.10em; text-transform:uppercase; color:var(--text-muted); padding:8px 14px; border-bottom:1px solid var(--border); background:var(--bg-glass); }
.sbd-grid  { display:grid; grid-template-columns:repeat(5,1fr); gap:1px; background:var(--border); }
.sbd-cell  { background:var(--bg-surface); padding:10px; }
.sbd-lbl   { font-family:var(--font-sans); font-size:9px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); margin-bottom:5px; }
.sbd-bar-track { height:4px; background:rgba(255,255,255,.05); border-radius:2px; overflow:hidden; margin-bottom:4px; }
.sbd-bar-fill  { height:100%; border-radius:2px; }
.sbd-val   { font-family:var(--font-mono); font-size:12px; font-weight:700; }
.ohc-why { background:var(--bg-glass); border:1px solid var(--border); border-left:2px solid var(--gain); border-radius:12px; padding:12px 14px; margin-bottom:8px; }
.ohc-why-title { font-family:var(--font-mono); font-size:9px; letter-spacing:.10em; text-transform:uppercase; color:var(--gain); margin-bottom:8px; }
.ohc-why-list { list-style:none; padding:0; margin:0; display:flex; flex-direction:column; gap:5px; }
.ohc-why-list li { font-family:var(--font-sans); font-size:12px; color:var(--text-secondary); line-height:1.55; padding-left:14px; position:relative; }
.ohc-why-list li::before { content:"→"; position:absolute; left:0; color:var(--gain); font-size:10px; top:1px; }
.ohc-fail-list li::before { content:"!"; color:var(--warn); font-weight:700; }

/* ── Sector Breadth ─────────────────────────────────────────────────── */
.breadth-card { background:var(--bg-surface); border:1px solid var(--border); border-radius:16px; padding:20px; }
.bc-header { display:flex; align-items:center; justify-content:space-between; margin-bottom:16px; }
.bc-score-big { font-family:var(--font-mono); font-size:36px; font-weight:700; letter-spacing:-0.03em; }
.bc-score-lbl { font-family:var(--font-sans); font-size:10px; letter-spacing:.10em; text-transform:uppercase; color:var(--text-muted); margin-top:2px; }
.bc-meta { font-family:var(--font-mono); font-size:11px; color:var(--text-muted); margin-top:4px; }
.sector-row { display:flex; align-items:center; gap:10px; margin-bottom:9px; }
.sr-name { min-width:90px; font-family:var(--font-sans); font-size:11px; color:var(--text-secondary); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; flex-shrink:0; }
.sr-bar-track { flex:1; height:5px; background:rgba(255,255,255,.05); border-radius:3px; overflow:hidden; }
.sr-bar-fill { height:100%; border-radius:3px; }
.sr-pct { min-width:48px; text-align:right; font-family:var(--font-mono); font-size:11px; font-weight:700; flex-shrink:0; }

/* BUY CTA */
.buy-cta { display:flex; flex-direction:column; align-items:flex-end; gap:4px; flex-shrink:0; }
.buy-cta-label { font-family:var(--font-sans); font-size:16px; font-weight:800; color:var(--gain); letter-spacing:.02em; }
.buy-cta-entry { font-family:var(--font-mono); font-size:11px; color:var(--text-muted); }
/* Icon pills */
.icon-pill-row { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:14px; }
.icon-pill { font-family:var(--font-mono); font-size:11.5px; font-weight:600; padding:5px 12px; border-radius:20px; background:var(--bg-glass); border:1px solid var(--border); color:var(--text-secondary); }
/* Confidence bar */
.conf-bar-section { margin-bottom:14px; }
.conf-bar-header { display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; }
.conf-bar-label { font-family:var(--font-sans); font-size:10px; font-weight:600; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); }
.conf-bar-pct { font-family:var(--font-mono); font-size:12px; font-weight:700; }
.conf-bar-track { height:8px; background:rgba(255,255,255,.06); border-radius:4px; overflow:hidden; }
.conf-bar-fill { height:100%; border-radius:4px; }
/* Scan bullets */
.scan-list { display:flex; flex-direction:column; gap:0; }
.scan-item { display:flex; align-items:flex-start; gap:8px; padding:6px 0; border-bottom:1px solid var(--border); }
.scan-item:last-child { border-bottom:none; }
.scan-icon { font-size:12px; font-weight:700; flex-shrink:0; margin-top:1px; line-height:1.4; }
.scan-good .scan-icon { color:var(--gain); }
.scan-warn .scan-icon { color:var(--warn); }
.scan-text { font-family:var(--font-sans); font-size:12px; color:var(--text-secondary); line-height:1.5; }
/* Advance/Decline */
.adv-dec-row { display:flex; align-items:center; gap:10px; margin-bottom:9px; }
.adv-dec-lbl { font-family:var(--font-sans); font-size:10px; font-weight:600; letter-spacing:.06em; text-transform:uppercase; min-width:58px; }
.adv-dec-ct { font-family:var(--font-mono); font-size:12px; font-weight:700; min-width:22px; text-align:right; }

/* ── Sprint 2: Trade Card Grid ──────────────────────────────────────────── */
.trade-card-v2 {
  background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: 16px; padding: 18px 18px 14px; transition: all 0.2s ease;
}
.trade-card-v2:hover { border-color:var(--border-hover); background:var(--bg-elevated); transform:translateY(-1px); box-shadow:0 8px 32px rgba(0,0,0,.35); }
.tc2-head { display:flex; align-items:flex-start; gap:12px; margin-bottom:12px; }
.tc2-ring { flex-shrink:0; }
.tc2-info { flex:1; min-width:0; }
.tc2-sym { font-family:var(--font-mono); font-size:16px; font-weight:800; color:var(--text-primary); letter-spacing:-0.01em; }
.tc2-company { font-family:var(--font-sans); font-size:11px; color:var(--text-muted); margin:2px 0 6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.tc2-tags { display:flex; gap:4px; flex-wrap:wrap; }
.tc2-cta { display:flex; flex-direction:column; align-items:flex-end; gap:3px; flex-shrink:0; }
.tc2-cta-lbl { font-family:var(--font-sans); font-size:14px; font-weight:800; color:var(--gain); }
.tc2-cta-entry { font-family:var(--font-mono); font-size:10px; color:var(--text-muted); }
.tc2-spark { margin:0 0 12px; border-radius:6px; overflow:hidden; opacity:.8; }
.tc2-metrics { display:grid; grid-template-columns:repeat(4,1fr); gap:1px; background:var(--border); border:1px solid var(--border); border-radius:10px; overflow:hidden; margin-bottom:12px; }
.tc2-metric { background:var(--bg-surface); padding:8px 10px; }
.tc2-ml { display:block; font-family:var(--font-sans); font-size:9px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); margin-bottom:2px; }
.tc2-metric strong { font-family:var(--font-mono); font-size:12.5px; font-weight:700; color:var(--text-primary); }
.tc2-journey { margin-bottom:12px; }
.tc2-jlabels { display:grid; grid-template-columns:repeat(5,1fr); margin-top:7px; }
.tc2-jl { display:flex; flex-direction:column; gap:1px; }
.tc2-jlt { font-family:var(--font-mono); font-size:8px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); }
.tc2-jlv { font-family:var(--font-mono); font-size:10.5px; font-weight:700; }
.tc2-pills { display:flex; gap:5px; flex-wrap:wrap; margin-bottom:12px; }
.tc2-pill { font-family:var(--font-mono); font-size:10.5px; font-weight:600; padding:3px 9px; border-radius:16px; background:var(--bg-glass); border:1px solid var(--border); color:var(--text-secondary); }
.tc2-breakdown { display:grid; grid-template-columns:repeat(5,1fr); gap:1px; background:var(--border); border:1px solid var(--border); border-radius:8px; overflow:hidden; margin-bottom:10px; }
.tc2-sbd-cell { background:var(--bg-surface); padding:7px 8px; }
.tc2-sbd-lbl { font-family:var(--font-sans); font-size:8.5px; letter-spacing:.07em; text-transform:uppercase; color:var(--text-muted); margin-bottom:4px; }
.tc2-sbd-val { font-family:var(--font-mono); font-size:11px; font-weight:700; margin-top:3px; }
.tc2-scan { display:flex; flex-direction:column; }
.tc2-scan-item { display:flex; align-items:flex-start; gap:6px; padding:4px 0; border-bottom:1px solid rgba(255,255,255,.04); }
.tc2-scan-item:last-child { border-bottom:none; }
.tc2-scan-icon { font-size:11px; font-weight:700; flex-shrink:0; line-height:1.4; }
.tc2-scan-good .tc2-scan-icon { color:var(--gain); }
.tc2-scan-warn .tc2-scan-icon { color:var(--warn); }
.tc2-scan-text { font-family:var(--font-sans); font-size:11px; color:var(--text-muted); line-height:1.45; }
/* Screener stats bar */
.screener-stats-bar { display:flex; align-items:center; gap:12px; padding:9px 16px; background:var(--bg-surface); border:1px solid var(--border); border-radius:10px; font-family:var(--font-mono); font-size:12px; color:var(--text-secondary); margin-bottom:12px; flex-wrap:wrap; }
.ssb-item { display:inline-flex; align-items:center; gap:7px; }
.ssb-lbl { font-size:9px; letter-spacing:.10em; text-transform:uppercase; color:var(--text-muted); }
.ssb-sep { color:rgba(255,255,255,.12); }
/* Scan age strip */
.scan-strip { display:flex; align-items:center; gap:10px; font-family:var(--font-mono); font-size:11.5px; color:var(--text-secondary); padding:6px 0 2px; }
.ss-sep { color:rgba(255,255,255,.12); }

/* ── Sprint 3: Entry Confirmation Tab ───────────────────────────────────── */
.ec-hero { background:rgba(16,185,129,.05); border:1px solid rgba(16,185,129,.2); border-radius:16px; padding:22px 24px; margin-bottom:4px; }
.ec-hero-cautious { background:rgba(245,158,11,.05); border-color:rgba(245,158,11,.25); }
.ec-hero-nogo { background:rgba(239,68,68,.05); border-color:rgba(239,68,68,.25); }
.ec-sig-main { display:flex; align-items:flex-start; justify-content:space-between; margin-bottom:14px; }
.ec-sig-badge { display:flex; align-items:center; gap:10px; }
.ec-sig-icon { font-size:24px; line-height:1; }
.ec-sig-label { font-family:var(--font-mono); font-size:20px; font-weight:800; letter-spacing:-0.02em; }
.ec-sig-meta { font-family:var(--font-sans); font-size:11px; color:var(--text-muted); margin-top:3px; }
.ec-sig-nifty { text-align:right; }
.ec-sig-nifty-price { font-family:var(--font-mono); font-size:15px; font-weight:700; color:var(--text-secondary); }
.ec-sig-nifty-chg { font-family:var(--font-mono); font-size:12px; margin-top:2px; }
.ec-reasons { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:12px; }
.ec-reason-pill { font-family:var(--font-sans); font-size:11px; padding:4px 11px; border-radius:20px; background:rgba(255,255,255,.05); border:1px solid var(--border); color:var(--text-secondary); }
.ec-reason-pill.pill-ok { border-color:rgba(16,185,129,.3); color:#10B981; background:rgba(16,185,129,.07); }
.ec-reason-pill.pill-warn { border-color:rgba(245,158,11,.3); color:#F59E0B; background:rgba(245,158,11,.07); }
.ec-reason-pill.pill-bad { border-color:rgba(239,68,68,.3); color:#EF4444; background:rgba(239,68,68,.07); }
.ec-sizing-bar { display:flex; align-items:center; gap:10px; }
.ec-group-hdr { display:flex; align-items:center; gap:10px; padding:10px 0 8px; margin:8px 0; border-bottom:1px solid var(--border); }
.ec-group-badge { font-family:var(--font-mono); font-size:10.5px; font-weight:700; padding:3px 10px; border-radius:20px; }
.ec-group-badge-ready { background:rgba(16,185,129,.15); color:#10B981; }
.ec-group-badge-wait  { background:rgba(245,158,11,.15); color:#F59E0B; }
.ec-group-badge-watch { background:rgba(124,110,250,.15); color:#9D90FF; }
.ec-group-badge-exp   { background:rgba(107,114,128,.15); color:#6B7280; }
.ec-group-title { font-family:var(--font-sans); font-size:13px; font-weight:600; color:var(--text-primary); flex:1; }
.ec-group-count { font-family:var(--font-mono); font-size:11px; color:var(--text-muted); }
.ec-stock-card { background:var(--bg-surface); border:1px solid var(--border); border-radius:14px; padding:16px 18px; margin-bottom:8px; transition:all .15s; }
.ec-stock-card:hover { border-color:var(--border-hover); transform:translateY(-1px); }
.ec-card-head { display:flex; align-items:flex-start; gap:10px; margin-bottom:10px; }
.ec-card-sym { font-family:var(--font-mono); font-size:15px; font-weight:800; color:var(--text-primary); }
.ec-card-co { font-family:var(--font-sans); font-size:10.5px; color:var(--text-muted); margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.ec-card-metrics { display:grid; grid-template-columns:repeat(4,1fr); gap:1px; background:var(--border); border:1px solid var(--border); border-radius:8px; overflow:hidden; margin-bottom:10px; }
.ec-card-met { background:var(--bg-surface); padding:7px 10px; }
.ec-card-met-lbl { display:block; font-family:var(--font-sans); font-size:9px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); margin-bottom:2px; }
.ec-card-met strong { font-family:var(--font-mono); font-size:12px; font-weight:700; }
.ec-zone-row { display:flex; align-items:flex-start; gap:16px; flex-wrap:wrap; padding-top:2px; }
.ec-zone-item { display:flex; flex-direction:column; gap:1px; }
.ec-zone-lbl { font-family:var(--font-mono); font-size:8.5px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); }
.ec-zone-val { font-family:var(--font-mono); font-size:11.5px; font-weight:700; }

/* ── Sprint 4: Portfolio Tab ─────────────────────────────────────────────── */
.pf-hero { background:var(--bg-surface); border:1px solid var(--border); border-radius:16px; padding:20px 24px; margin-bottom:14px; }
.pf-hero-grid { display:grid; grid-template-columns:2fr repeat(4,1fr); gap:1px; background:var(--border); border:1px solid var(--border); border-radius:12px; overflow:hidden; margin-top:12px; }
.pf-hero-cell { background:var(--bg-surface); padding:12px 16px; }
.pf-hero-lbl { display:block; font-family:var(--font-sans); font-size:9px; letter-spacing:.10em; text-transform:uppercase; color:var(--text-muted); margin-bottom:3px; }
.pf-hero-val { font-family:var(--font-mono); font-size:18px; font-weight:800; }
.pf-hero-sub { font-family:var(--font-sans); font-size:10px; color:var(--text-muted); margin-top:2px; }
.pf-section { display:flex; align-items:center; gap:10px; padding:12px 0 8px; margin:12px 0; border-bottom:1px solid var(--border); }
.pf-section-title { font-family:var(--font-sans); font-size:12px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--text-muted); flex:1; }
.pf-section-count { font-family:var(--font-mono); font-size:11px; color:var(--text-muted); }
.pf-pos-card { background:var(--bg-surface); border:1px solid var(--border); border-radius:14px; padding:18px 18px 14px; margin-bottom:10px; transition:all .15s; }
.pf-pos-card:hover { border-color:var(--border-hover); transform:translateY(-1px); }
.pf-pos-head { display:flex; align-items:flex-start; gap:12px; margin-bottom:12px; }
.pf-pos-sym { font-family:var(--font-mono); font-size:16px; font-weight:800; color:var(--text-primary); }
.pf-pos-meta { font-family:var(--font-sans); font-size:10.5px; color:var(--text-muted); margin-top:3px; }
.pf-pos-metrics { display:grid; grid-template-columns:repeat(4,1fr); gap:1px; background:var(--border); border:1px solid var(--border); border-radius:8px; overflow:hidden; margin:10px 0; }
.pf-pos-met { background:var(--bg-surface); padding:7px 10px; }
.pf-pos-met-lbl { display:block; font-family:var(--font-sans); font-size:9px; letter-spacing:.08em; text-transform:uppercase; color:var(--text-muted); margin-bottom:2px; }
.pf-pos-met strong { font-family:var(--font-mono); font-size:12.5px; font-weight:700; }
.pf-journey-wrap { margin:10px 0; }
.pf-journey-track { height:6px; background:rgba(255,255,255,.05); border-radius:6px; position:relative; overflow:visible; display:flex; margin-bottom:6px; }
.pf-j-danger { height:100%; background:rgba(239,68,68,.3); border-radius:6px 0 0 6px; }
.pf-j-safe   { height:100%; background:rgba(16,185,129,.2); border-radius:0 6px 6px 0; }
.pf-journey-labels { display:flex; justify-content:space-between; }
.pf-jl-item { font-family:var(--font-mono); font-size:9px; color:var(--text-muted); }
.pf-jl-item strong { display:block; font-size:10.5px; font-weight:700; }
.pf-cap-row { display:flex; align-items:center; gap:10px; padding:8px 0; border-bottom:1px solid rgba(255,255,255,.04); }
.pf-cap-row:last-child { border-bottom:none; }
.pf-cap-sym { font-family:var(--font-mono); font-size:12px; font-weight:700; min-width:80px; color:var(--text-primary); }
.pf-cap-bar { flex:1; }
.pf-cap-val { font-family:var(--font-mono); font-size:11px; color:var(--text-secondary); min-width:52px; text-align:right; }
.pf-hold-card { background:var(--bg-surface); border:1px solid var(--border); border-radius:12px; padding:14px 16px; margin-bottom:8px; }
.pf-hold-head { display:flex; align-items:center; gap:8px; margin-bottom:8px; }
.pf-hold-sym { font-family:var(--font-mono); font-size:14px; font-weight:800; color:var(--text-primary); flex:1; }
.pf-hold-pnl { font-family:var(--font-mono); font-size:13px; font-weight:700; }
.pf-hold-meta { font-family:var(--font-sans); font-size:10px; color:var(--text-muted); }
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

@st.cache_data(ttl=60, show_spinner=False)
def _load_real_trades():
    from broker_import import get_real_trades
    return get_real_trades()

@st.cache_data(ttl=3600, show_spinner=False)  # 60 min — IPO data is slow-moving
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

@st.cache_data(ttl=60, show_spinner=False)
def _load_eod():
    from eod_report import get_eod_data
    return get_eod_data()


@st.cache_data(ttl=60, show_spinner=False)
def _load_live_prices():
    """Fetch live prices for all open journal trades via exit_signals (60s TTL)."""
    from exit_signals import run_exit_signals
    results = run_exit_signals(verbose=False)
    return {
        (e.get("trade") or {}).get("symbol", ""): e.get("price")
        for e in results
        if e.get("price") is not None
    }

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

@st.cache_data(ttl=120, show_spinner=False)   # 2 min — entry is time-sensitive but not sub-minute
def _load_entry():
    from journal import get_open_trades
    from entry_report import get_entry_confirmation
    trades = get_open_trades()
    # Reuse screener cache so entry tab only fetches live prices (fast)
    # Call underlying function directly — do NOT call _load_opportunities() here
    # because calling a @st.cache_data fn from inside another @st.cache_data fn
    # can cause a Streamlit cache lock deadlock.
    from opportunity_finder import get_top_opportunities_from_snapshot
    cached_opps = get_top_opportunities_from_snapshot() or []
    return get_entry_confirmation(open_trades=trades, opportunities=cached_opps)

@st.cache_data(ttl=3600, show_spinner=False)
def _load_weekly():
    from weekly_review import get_weekly_stats
    return get_weekly_stats()


# ── Paper Trading Loaders ──────────────────────────────────────────────────────

@st.cache_data(ttl=30, show_spinner=False)
def _load_paper_portfolio():
    """Live paper portfolio state — positions + P&L (30s TTL)."""
    from paper_engine import (
        get_portfolio_state,
        get_open_positions,
        get_recent_exits,
        refresh_open_position_prices,
    )
    refresh_open_position_prices()
    return {
        "state":     get_portfolio_state(),
        "positions": get_open_positions(),
        "exits":     get_recent_exits(limit=30),
    }

@st.cache_data(ttl=300, show_spinner=False)   # 5 min — signals computed by scheduler, not per-minute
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

@st.cache_data(ttl=300, show_spinner=False)   # 5 min — analytics don't change per-minute
def _load_paper_analytics():
    """Performance analytics (60s TTL)."""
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


# ── Options Paper Trading Loaders ──────────────────────────────────────────────

@st.cache_data(ttl=60, show_spinner=False)
def _load_options_book():
    """Local options paper book (SQLite only, no broker quote calls)."""
    from options_paper_engine import (
        get_portfolio_state,
        get_open_positions,
        get_closed_trades,
    )
    return {
        "state": get_portfolio_state(),
        "positions": get_open_positions(),
        "closed": get_closed_trades(limit=50),
    }


@st.cache_data(ttl=300, show_spinner=False)
def _load_options_price_map(contracts_key):
    """Live option premiums for current open legs (broker-quoted, cached 5 min)."""
    from options_chain import get_quotes
    contracts = [
        {"tradingsymbol": sym, "token": token}
        for sym, token in (contracts_key or ())
        if sym or token
    ]
    try:
        quotes = get_quotes(contracts) or {}
    except Exception as exc:
        return {"prices": {}, "error": str(exc)}

    prices = {}
    for contract in contracts:
        token = str(contract.get("token") or "")
        sym = contract.get("tradingsymbol")
        quote = quotes.get(token) or (quotes.get(sym) if sym else None) or {}
        ltp = quote.get("ltp")
        if ltp is None:
            continue
        try:
            px = float(ltp)
        except (TypeError, ValueError):
            continue
        if token:
            prices[token] = px
        if sym:
            prices[sym] = px
    return {"prices": prices, "error": None}


@st.cache_data(ttl=300, show_spinner=False)
def _load_options_book_mtm(price_items):
    """Mark options paper book to quoted premiums when all legs are priced."""
    from options_paper_engine import get_portfolio_state, mark_to_market
    price_map = dict(price_items or ())
    return {
        "state": get_portfolio_state(price_map=price_map),
        "mtm": mark_to_market(price_map),
    }


@st.cache_data(ttl=600, show_spinner=False)
def _load_options_surface(symbols_key=("NIFTY", "BANKNIFTY"), wall_symbol="NIFTY"):
    """
    Cached OI confluence surface. Kept in one loader so first-load broker calls
    are rate-spaced instead of being fired by independent widgets.
    """
    import time
    from options_oi_scanner import scan_symbol, oi_walls

    scans = []
    calls_made = 0
    for symbol in (symbols_key or ("NIFTY", "BANKNIFTY")):
        if calls_made:
            time.sleep(1.1)
        try:
            scans.append(scan_symbol(symbol) or {
                "symbol": symbol,
                "error": "data unavailable",
            })
        except Exception as exc:
            scans.append({"symbol": symbol, "error": str(exc)})
        calls_made += 1

    walls = {}
    if wall_symbol:
        if calls_made:
            time.sleep(1.1)
        try:
            walls = oi_walls(wall_symbol) or {}
        except Exception as exc:
            walls = {"underlying": wall_symbol, "error": str(exc), "strikes": []}

    return {"scans": scans, "walls": walls}


@st.cache_data(ttl=900, show_spinner=False)
def _load_options_wide_scan(kind="stock", limit=20):
    """Explicit wider F&O scan; never runs on initial tab load."""
    from options_oi_scanner import scan
    try:
        return scan(symbols=None, limit=int(limit), kind=kind) or []
    except Exception as exc:
        return [{"symbol": "F&O", "error": str(exc)}]


def _options_contract_key(positions):
    contracts = set()
    for pos in positions or []:
        for leg in pos.get("legs") or []:
            sym = leg.get("tradingsymbol") or ""
            token = str(leg.get("token") or "")
            if sym or token:
                contracts.add((sym, token))
    return tuple(sorted(contracts))


def _options_leg_summary(legs):
    parts = []
    for leg in legs or []:
        side = (leg.get("side") or "").upper()
        strike = leg.get("strike")
        opt_type = leg.get("option_type") or ""
        premium = leg.get("entry_premium")
        qty = leg.get("qty")
        strike_txt = f"{float(strike):.0f}" if strike is not None else "—"
        prem_txt = f"@ {float(premium):.2f}" if premium is not None else ""
        qty_txt = f" × {int(qty)}" if qty else ""
        parts.append(f"{side} {strike_txt}{opt_type} {prem_txt}{qty_txt}".strip())
    return " · ".join(parts) if parts else "—"


def _options_positions_rows(positions, mtm_by_id=None):
    rows = []
    mtm_by_id = mtm_by_id or {}
    today = datetime.date.today()
    for pos in positions or []:
        expiry = pos.get("expiry")
        dte = None
        if expiry:
            try:
                dte = (datetime.date.fromisoformat(str(expiry)[:10]) - today).days
            except Exception:
                dte = None
        mtm = mtm_by_id.get(pos.get("id")) or {}
        rows.append({
            "Strategy": pos.get("strategy") or "—",
            "Underlying": pos.get("underlying") or "—",
            "Expiry": expiry or "—",
            "DTE": dte,
            "Legs": _options_leg_summary(pos.get("legs")),
            "Debit Paid": pos.get("net_debit_total"),
            "Current Value": mtm.get("current_value"),
            "Unrealized P&L": mtm.get("unrealized_pnl"),
            "Unrealized %": mtm.get("unrealized_pct"),
            "Max Profit": pos.get("max_profit"),
            "Breakeven": pos.get("breakeven"),
            "Target": pos.get("target_premium"),
            "Stop": pos.get("stop_premium"),
        })
    return rows


def _options_history_rows(trades):
    rows = []
    for trade in trades or []:
        rows.append({
            "Strategy": trade.get("strategy") or "—",
            "Underlying": trade.get("underlying") or "—",
            "Opened": str(trade.get("opened_at") or "")[:16] or "—",
            "Closed": str(trade.get("closed_at") or trade.get("exit_time") or "")[:16] or "—",
            "Exit Reason": trade.get("exit_reason") or "—",
            "Gross P&L": trade.get("gross_pnl"),
            "Net P&L": trade.get("net_pnl"),
            "Charges": trade.get("charges_total"),
            "Status": trade.get("status") or "—",
        })
    return rows


def _options_scan_summary_rows(scans):
    rows = []
    for scan in scans or []:
        call_wall = scan.get("call_wall") or {}
        put_wall = scan.get("put_wall") or {}
        rows.append({
            "Symbol": scan.get("symbol") or "—",
            "Spot": scan.get("spot"),
            "ATM": scan.get("atm"),
            "PCR": scan.get("pcr"),
            "Bias": scan.get("bias") or "—",
            "Watchlist": bool(scan.get("watchlist")),
            "Call Wall": call_wall.get("strike"),
            "Call OI": call_wall.get("oi"),
            "Call Ratio": call_wall.get("ratio"),
            "Real Call Wall": bool(call_wall.get("is_wall")) if call_wall else False,
            "Put Wall": put_wall.get("strike"),
            "Put OI": put_wall.get("oi"),
            "Put Ratio": put_wall.get("ratio"),
            "Real Put Wall": bool(put_wall.get("is_wall")) if put_wall else False,
        })
    return rows


def _options_match_rows(scans):
    rows = []
    for scan in scans or []:
        if scan.get("error"):
            continue
        for match in scan.get("matches") or []:
            rows.append({
                "Symbol": scan.get("symbol") or "—",
                "Kind": match.get("kind") or "—",
                "Bias": match.get("bias") or "—",
                "Level": match.get("level"),
                "Strike": match.get("strike"),
                "OI": match.get("oi"),
                "OI Ratio": match.get("oi_ratio"),
                "Gap %": match.get("gap_pct"),
                "Touches": match.get("touches"),
                "Real Wall": bool(match.get("is_wall")),
                "Source": match.get("level_source") or "—",
            })
    return rows


def _options_wall_figure(walls):
    strikes = (walls or {}).get("strikes") or []
    if not strikes:
        return None
    max_oi = max(
        [float(s.get("call_oi") or 0) for s in strikes] +
        [float(s.get("put_oi") or 0) for s in strikes] + [1.0]
    )
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=[s.get("strike") for s in strikes],
        x=[s.get("call_oi") for s in strikes],
        name="Call OI",
        orientation="h",
        marker_color="#FF4757",
        opacity=0.72,
        hovertemplate="Call %{y}: %{x:,.0f}<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        y=[s.get("strike") for s in strikes],
        x=[s.get("put_oi") for s in strikes],
        name="Put OI",
        orientation="h",
        marker_color="#00D4AA",
        opacity=0.72,
        hovertemplate="Put %{y}: %{x:,.0f}<extra></extra>",
    ))
    spot = (walls or {}).get("spot")
    if spot:
        fig.add_hline(y=spot, line_dash="dot", line_color="#F59E0B",
                      annotation_text="Spot", annotation_position="top left")
    for wall, color, label in (
        ((walls or {}).get("call_wall"), "#FF4757", "Call wall"),
        ((walls or {}).get("put_wall"), "#00D4AA", "Put wall"),
    ):
        if wall and wall.get("strike") is not None:
            fig.add_trace(go.Scatter(
                x=[max_oi * 1.03],
                y=[wall.get("strike")],
                mode="markers+text",
                marker=dict(color=color, size=11, symbol="diamond"),
                text=[label],
                textposition="middle right",
                showlegend=False,
                hovertemplate=f"{label}: %{{y}}<extra></extra>",
            ))
    fig.update_layout(
        **plotly_layout(),
        height=420,
        barmode="group",
        xaxis_title="Open Interest",
        yaxis_title="Strike",
        margin=dict(l=0, r=30, t=10, b=0),
    )
    return fig


@st.cache_data(ttl=60, show_spinner=False)   # 60s — exit signals need fresh prices
def _load_exit_signals_fresh():
    """
    Fetches exit signals with a short TTL so stale cached prices never
    trigger false EXIT NOW alerts. Kept on the same 60s cadence as other
    price-sensitive loaders.
    """
    from exit_signals import run_exit_signals
    return run_exit_signals(verbose=False)


@st.cache_data(ttl=300, show_spinner=False)   # 5 min — heavy: market decision, holdings, breadth, AI summary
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
    from drawdown import get_drawdown_stats
    from plan_engine import get_todays_plan, get_risk_warnings
    from journal import get_stats

    # Fast synchronous calls first (SQLite / no network)
    dd          = get_drawdown_stats()
    stats       = get_stats()
    open_trades = get_open_trades()

    # Parallelise all slow network calls including exit signals.
    # IMPORTANT: use shutdown(wait=False) — the `with` form calls shutdown(wait=True)
    # which blocks until every thread finishes even after we've already timed out.
    from exit_signals import run_exit_signals
    _ex = ThreadPoolExecutor(max_workers=5)
    f_md     = _ex.submit(get_market_decision, drawdown_stats=dd)
    f_hold   = _ex.submit(get_all_holdings_actions, skip_fundamentals=True)
    f_breath = _ex.submit(get_breadth_data)
    f_lesson = _ex.submit(get_todays_lesson)
    f_exits  = _ex.submit(run_exit_signals, False)

    def _safe(future, default, secs=45):
        try: return future.result(timeout=secs)
        except Exception: return default

    md           = _safe(f_md,     {})
    holdings     = _safe(f_hold,   [])
    breadth_data = _safe(f_breath, {})
    lesson       = _safe(f_lesson, {})
    exit_results = _safe(f_exits,  [])
    _ex.shutdown(wait=False)   # release threads without blocking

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

def _score_ring(score, size=56):
    """Return an SVG progress-ring HTML string for a 0-100 score."""
    try:
        score = int(round(float(score)))
    except Exception:
        score = 0
    score = max(0, min(100, score))
    r = size * 0.43
    c = size / 2
    circumference = 2 * 3.14159 * r
    offset = circumference - (score / 100) * circumference
    color = "#00D4AA" if score >= 80 else ("#FFB547" if score >= 60 else "#8A8AA8")
    return (
        f'<div style="width:{size}px;height:{size}px;position:relative;display:inline-flex;'
        f'align-items:center;justify-content:center;flex:0 0 auto;">'
        f'<svg width="{size}" height="{size}" style="position:absolute;top:0;left:0;transform:rotate(-90deg)">'
        f'<circle cx="{c}" cy="{c}" r="{r:.1f}" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="3.5"/>'
        f'<circle cx="{c}" cy="{c}" r="{r:.1f}" fill="none" stroke="{color}" stroke-width="3.5" '
        f'stroke-dasharray="{circumference:.1f}" stroke-dashoffset="{offset:.1f}" stroke-linecap="round"/>'
        f'</svg>'
        f'<span style="font-size:{size//4}px;font-weight:700;color:{color};'
        f'font-family:var(--font-mono);letter-spacing:-0.02em;">{score}</span>'
        f'</div>'
    )

def _price_journey_bar(entry_low, entry_high, t1, t2, stop, current=None):
    """Return an HTML gradient bar showing stop to targets, plus a live marker."""
    try:
        lo = float(stop)
        hi = float(t2 if t2 else t1)
        if hi <= lo:
            return ""
        span = hi - lo
        def _p(p):
            if p is None:
                return None
            return max(0.0, min(100.0, (float(p) - lo) / span * 100.0))
        ez = None
        if entry_low and entry_high:
            ez = _p((float(entry_low) + float(entry_high)) / 2)
        elif entry_low:
            ez = _p(entry_low)
        sp, t1p, t2p = _p(stop), _p(t1), _p(t2)
        cp = _p(current) if current else None
    except Exception:
        return ""

    def _mark(p, glyph, col, title):
        if p is None:
            return ""
        return (f'<div style="position:absolute;left:{p:.1f}%;top:-4px;font-size:9px;color:{col};'
                f'transform:translateX(-50%);" title="{title}">{glyph}</div>')

    current_bar = ""
    if cp is not None:
        current_bar = (f'<div style="position:absolute;left:{cp:.1f}%;top:-5px;width:2px;'
                       f'height:16px;background:#F0F0F8;border-radius:1px;transform:translateX(-50%);'
                       f'box-shadow:0 0 6px rgba(240,240,248,0.6);" title="Current"></div>')
    return (
        '<div style="position:relative;height:6px;background:rgba(255,255,255,0.06);'
        'border-radius:3px;margin:16px 0 6px;">'
        '<div style="position:absolute;inset:0;border-radius:3px;background:'
        'linear-gradient(90deg,rgba(255,71,87,0.35),rgba(124,110,250,0.45),rgba(0,212,170,0.65));"></div>'
        + _mark(sp, "&#9660;", "#FF4757", "Stop")
        + _mark(ez, "&#9670;", "#7C6EFA", "Entry")
        + _mark(t1p, "&#9650;", "#00D4AA", "T1")
        + _mark(t2p, "&#9650;", "#00D4AA", "T2")
        + current_bar
        + '</div>'
    )

def _animated_stat_hero(items, height=140):
    """Render a premium animated-counter stat hero via an isolated iframe."""
    import json
    cells = []
    payload = []
    for i, it in enumerate(items):
        eid = "stat%d" % i
        color = it.get("color", "#F0F0F8")
        shown = it.get("static") if it.get("static") is not None else "0"
        cells.append(
            '<div class="cell"><div class="lbl">%s</div>'
            '<div class="val" id="%s" style="color:%s">%s</div></div>'
            % (it["label"], eid, color, shown)
        )
        if it.get("static") is None:
            payload.append({
                "id": eid,
                "target": float(it.get("value") or 0),
                "prefix": it.get("prefix", ""),
                "suffix": it.get("suffix", ""),
                "decimals": int(it.get("decimals", 0)),
            })
    grid = ''.join(cells)
    data_json = json.dumps(payload)
    css = (
        "*{box-sizing:border-box;margin:0}"
        "body{background:transparent;font-family:'Inter',sans-serif}"
        ".grid{display:grid;grid-template-columns:repeat(%d,1fr);gap:12px}" % len(items)
        + ".cell{background:linear-gradient(135deg,rgba(124,110,250,0.08),rgba(255,255,255,0.02));"
          "border:1px solid rgba(255,255,255,0.07);border-radius:16px;padding:18px 16px}"
          ".lbl{font-size:10.5px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;"
          "color:#4A4A68;margin-bottom:10px}"
          ".val{font-family:'JetBrains Mono',monospace;font-size:26px;font-weight:700;"
          "letter-spacing:-0.02em;font-variant-numeric:tabular-nums}"
    )
    js = (
        "const data=%s;" % data_json
        + "function fmt(n,d){return n.toFixed(d).replace(/\\B(?=(\\d{3})+(?!\\d))/g,',');}"
          "function animate(o){var el=document.getElementById(o.id);if(!el)return;"
          "var dur=900,start=performance.now();"
          "function step(t){var p=Math.min((t-start)/dur,1);var e=1-Math.pow(1-p,3);"
          "el.textContent=o.prefix+fmt(o.target*e,o.decimals)+o.suffix;"
          "if(p<1)requestAnimationFrame(step);}requestAnimationFrame(step);}"
          "data.forEach(animate);"
    )
    html = (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@600;700&family=JetBrains+Mono:wght@700&display=swap" rel="stylesheet">'
        '<style>' + css + '</style></head><body>'
        '<div class="grid">' + grid + '</div>'
        '<script>' + js + '</script>'
        '</body></html>'
    )
    components.html(html, height=height)


def _fmt_real_trade_money(value, signed=False):
    if value is None:
        return "—"
    value = float(value)
    sign = "+" if signed and value >= 0 else ""
    return "{0}₹{1:,.2f}".format(sign, value)


def _fmt_real_trade_pct(value):
    if value is None:
        return "—"
    value = float(value)
    sign = "+" if value >= 0 else ""
    return "{0}{1:.2f}%".format(sign, value)


def _status_badge_for_real_trade(trade):
    _status = str(trade.get("status") or "").upper()
    _pnl = trade.get("pnl")
    if _status == "OPEN":
        return status_badge("OPEN", "#33BBFF")
    if _pnl is not None and float(_pnl) < 0:
        return status_badge("CLOSED", "#FF4757")
    return status_badge("CLOSED", "#00D4AA")


def _real_trades_table_html(trades):
    _headers = [
        "Symbol", "Entry Date", "Entry Price", "Exit Date", "Exit Price",
        "Shares", "P&amp;L", "P&amp;L%", "Status",
    ]
    _head_cells = "".join(
        '<th style="padding:12px 14px;text-align:left;border-bottom:1px solid var(--border);'
        'color:var(--text-muted);font-size:10px;letter-spacing:.08em;text-transform:uppercase;">'
        + _header + '</th>'
        for _header in _headers
    )
    _rows = []
    for trade in trades:
        _pnl = trade.get("pnl")
        _pnl_pct = trade.get("pnl_pct")
        _pnl_color = "var(--gain)" if (_pnl or 0) >= 0 else "var(--loss)"
        _rows.append(
            '<tr>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);font-weight:700;'
            'color:var(--text-primary);">{symbol}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:var(--text-secondary);">{entry_date}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:var(--text-primary);">{entry_price}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:var(--text-secondary);">{exit_date}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:var(--text-primary);">{exit_price}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:var(--text-primary);">{shares}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:{pnl_color};font-weight:700;">{pnl}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);'
            'color:{pnl_color};font-weight:700;">{pnl_pct}</td>'
            '<td style="padding:12px 14px;border-bottom:1px solid var(--border);">{status}</td>'
            '</tr>'.format(
                symbol=html.escape(str(trade.get("symbol") or "—")),
                entry_date=html.escape(str(trade.get("entry_date") or "—")),
                entry_price=html.escape(_fmt_real_trade_money(trade.get("entry_price"))),
                exit_date=html.escape(str(trade.get("exit_date") or "—")),
                exit_price=html.escape(_fmt_real_trade_money(trade.get("exit_price"))),
                shares=html.escape(str(int(trade.get("shares") or 0))),
                pnl_color=_pnl_color,
                pnl=html.escape(_fmt_real_trade_money(_pnl, signed=True)),
                pnl_pct=html.escape(_fmt_real_trade_pct(_pnl_pct)),
                status=_status_badge_for_real_trade(trade),
            )
        )
    return (
        '<div style="overflow-x:auto;border:1px solid var(--border);border-radius:16px;'
        'background:var(--bg-surface);">'
        '<table style="width:100%;border-collapse:collapse;'
        'font-family:var(--font-mono),monospace;font-size:12px;">'
        '<thead><tr>{0}</tr></thead><tbody>{1}</tbody></table></div>'
    ).format(_head_cells, "".join(_rows))



# ── Title bar ──────────────────────────────────────────────────────────────────

if _STREAMLIT_MOCKED:
    _load_market = lambda: ({}, {}, {})
    _load_breadth = lambda: {}
    _load_opportunities = lambda: []
    _load_snapshot_meta = lambda: {}
    _load_portfolio = lambda: []
    _load_stats = lambda: ({}, [])
    _load_real_trades = lambda: []
    _load_ipo = lambda: {}
    _load_health = lambda: {}
    _load_mf = lambda: {}
    _load_holdings = lambda: []
    _load_eod = lambda: {}
    _load_live_prices = lambda: {}
    _load_crontab = lambda: []
    _load_log_tail = lambda path, n=20: []
    _load_entry = lambda: {}
    _load_weekly = lambda: {}
    _load_paper_portfolio = lambda: {"state": {}, "positions": [], "exits": []}
    _load_paper_signals = lambda: []
    _load_rotation_advice = lambda: ([], [])
    _load_paper_analytics = lambda: {
        "stats": {}, "equity": [], "monthly": {}, "sectors": [],
        "setups": [], "learning": [], "exits_by_reason": {}, "signal_acc": {}, "risk": {},
    }
    _load_exit_signals_fresh = lambda: []
    _load_home = lambda: {
        "plan": {}, "warnings": [], "ai_summary": "", "lesson": {},
        "capital_alloc": {}, "portfolio_health": {}, "holdings": [], "exit_results": [],
    }

# Determine market status badge — fast (no network, pure datetime + holiday check)
try:
    from market_status import get_market_status as _get_market_status
    _title_badge = (_get_market_status() or {}).get("label") or "⚫ Market Closed"
except Exception:
    _title_badge = "⚫ Market Closed"

st.markdown(
    '<div style="display:flex;align-items:center;justify-content:space-between;'
    'flex-wrap:wrap;gap:12px;margin:0 0 18px 0;">'
    '<div class="app-brand">'
    '<div class="app-logo">▲</div>'
    '<div>'
    '<p class="app-title">Swing Screener</p>'
    f'<p class="app-sub">{datetime.datetime.now().strftime("%A, %d %b %Y · %H:%M")}</p>'
    '</div></div>'
    '<div style="display:flex;align-items:center;gap:8px;font-family:var(--font-mono);'
    'font-size:11px;color:var(--text-secondary);background:var(--bg-glass);'
    'border:1px solid var(--border);border-radius:9999px;padding:6px 14px;">'
    + _title_badge + '</div>'
    '</div>',
    unsafe_allow_html=True,
)

# ── Load market data for KPI bar ───────────────────────────────────────────────

with st.spinner("Loading market data…"):
    try:
        market, dd, cap_alloc = _load_market()
    except Exception:
        market, dd, cap_alloc = {}, {}, {}
        st.warning("Market data is temporarily unavailable.")

try:
    open_trades = _load_portfolio()
except Exception:
    open_trades = []

regime     = market.get("regime", "—")
deploy_pct = market.get("capital_deploy_pct", 0) or 0
alert      = dd.get("alert_level", "NORMAL") or "NORMAL"
# Use capital allocation's authoritative cash figure (accounts for holdings + journal trades)
cash       = cap_alloc.get("cash_available")

rc  = regime_css(regime)
ac  = "c-green" if alert == "NORMAL" else ("c-amber" if alert == "CAUTION" else "c-red")

# ── Slim command strip (replaces the 5-column KPI bar) ────────────────────────
_reg_u    = (regime or "").upper()
_rc_cls   = "regime-bull" if "BULL" in _reg_u else ("regime-bear" if "BEAR" in _reg_u else "regime-side")
_ac_style = "color:var(--gain)" if alert == "NORMAL" else ("color:var(--warn)" if alert == "CAUTION" else "color:var(--loss)")
_nifty_p  = market.get("nifty_price")
_vix_v    = market.get("vix")
_nifty_f  = f"{_nifty_p:,.0f}" if _nifty_p else "—"
_vix_f    = f"{_vix_v:.1f}"    if _vix_v   else "—"
_vix_style= "color:var(--loss)" if (_vix_v or 0) > 20 else ("color:var(--warn)" if (_vix_v or 0) > 15 else "color:var(--text-secondary)")
st.markdown(f'''
<div class="cmd-strip">
  <span class="cmd-regime {_rc_cls}">◉ {regime}</span>
  <span class="cmd-sep">│</span>
  <span class="cmd-stat"><span class="cmd-lbl">NIFTY</span>{_nifty_f}</span>
  <span class="cmd-stat"><span class="cmd-lbl">VIX</span><span style="{_vix_style}">{_vix_f}</span></span>
  <span class="cmd-sep">│</span>
  <span class="cmd-stat"><span class="cmd-lbl">CASH</span>{inr(cash)}</span>
  <span class="cmd-stat"><span class="cmd-lbl">SLOTS</span>{len(open_trades)}/{MAX_POSITIONS}</span>
  <span class="cmd-stat"><span class="cmd-lbl">DEPLOY</span>{deploy_pct:.0f}%</span>
  <span class="cmd-stat"><span class="cmd-lbl">RISK</span><span style="{_ac_style}">{alert}</span></span>
  <span class="cmd-time">{datetime.datetime.now().strftime("%H:%M")}</span>
</div>
''', unsafe_allow_html=True)

spacer(4)

# ── Global alert banner (NEW or CRITICAL alerts today) ────────────────────────
try:
    import json as _json, datetime as _dt
    _alert_log = os.path.join(_DIR, "..", "swing_screener",
                              f'intraday_log_{_dt.date.today().isoformat()}.json')
    if os.path.exists(_alert_log):
        with open(_alert_log) as _af:
            _all_alerts = _json.load(_af)
        _now = _dt.datetime.now()
        _new_alerts = []
        for a in _all_alerts:
            if a.get("tier") not in ("CRITICAL", "HIGH"):
                continue
            logged_at_str = a.get("logged_at", "")
            try:
                logged_at = _dt.datetime.fromisoformat(logged_at_str) if logged_at_str else None
            except (ValueError, TypeError):
                logged_at = None
            if logged_at and (_now - logged_at).total_seconds() < 900:
                _new_alerts.append(a)
        if _new_alerts:
            _n = len(_new_alerts)
            _syms = ", ".join(a["symbol"] for a in _new_alerts[:4])
            _extra = f" +{_n - 4} more" if _n > 4 else ""
            st.markdown(
                f'<div style="background:rgba(239,68,68,.12);border:1px solid var(--loss);'
                f'border-radius:8px;padding:10px 16px;margin-bottom:8px;'
                f'display:flex;align-items:center;gap:12px">'
                f'<span style="font-size:16px">🚨</span>'
                f'<span style="color:var(--loss);font-weight:700;font-family:var(--font-mono)">'
                f'{_n} NEW ALERT{"S" if _n>1 else ""} (last 15 min)</span>'
                f'<span style="color:var(--text-secondary);font-size:12px">'
                f'{_syms}{_extra}</span>'
                f'<span style="margin-left:auto;color:var(--text-muted);font-size:11px">'
                f'→ go to 🚨 Alerts tab</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
except Exception:
    pass



_TAB_LABELS = [
    "Home", "Market", "Screener", "Entry",
    "Portfolio", "MF", "Journal", "IPO", "Paper", "Options", "Intel", "Intraday", "Alerts", "System",
    "Research", "Strategy Center", "Radar", "Research Agent", "52W Levels",
]
_tabs = st.tabs(_TAB_LABELS)
if not isinstance(_tabs, (list, tuple)) or len(_tabs) != len(_TAB_LABELS):
    _tabs = tuple(st.container() for _ in _TAB_LABELS)

(tab_home, tab_market, tab_screener, tab_entry,
 tab_portfolio, tab_mf, tab_journal, tab_ipo, tab_paper, tab_options, tab_intel, tab_intraday, tab_alerts, tab_system,
 tab_research, tab_strategy, tab_radar, tab_research_agent, tab_52w) = _tabs

# ════════════════════════════════════════════════════════════════════════════════
# TAB 1 — HOME  (Sprint 1 premium redesign)
# ════════════════════════════════════════════════════════════════════════════════
with tab_home:
    with st.spinner("Loading home dashboard…"):
        try:
            home = _load_home()
        except Exception:
            home = {}
            st.warning("Home data is temporarily unavailable. Retry in a moment.")

    plan           = home.get("plan") or {}
    overall_action = plan.get("overall_action") or ""
    avoid_rules    = plan.get("avoid_rules") or []
    regime_lbl     = plan.get("regime") or regime
    top_sym        = plan.get("top_sym") or ""
    deploy_amt     = plan.get("deploy_amt")
    cap            = home.get("capital_alloc") or {}
    ph             = home.get("portfolio_health") or {}
    ai_txt         = home.get("ai_summary") or ""
    lesson         = home.get("lesson") or {}
    warnings       = home.get("warnings") or []
    exits          = _load_exit_signals_fresh()   # always fresh (60s TTL, not 5-min)

    # derived values
    cash_avail    = cap.get("cash_available") or 0
    max_risk      = cap.get("max_risk_per_trade")
    max_deploy    = cap.get("max_capital_to_deploy")
    open_risk_pct = cap.get("open_risk_pct") or 0.0
    deployed_pct  = round((CAPITAL - cash_avail) / CAPITAL * 100) if cash_avail and CAPITAL else 0
    heat          = ph.get("portfolio_heat") or "COOL"
    div_score     = ph.get("diversification_score") or 0
    cash_pct      = ph.get("cash_pct") or 0.0
    ph_risk_pct   = ph.get("open_risk_pct") or 0.0
    concentration = ph.get("sector_concentration") or "—"
    corr_warn     = ph.get("correlation_warning") or ""
    slots_open    = MAX_POSITIONS - len(open_trades)

    # ── Urgent exit alerts ────────────────────────────────────────────
    # Hard guard: cross-check EXIT NOW against live LTP to prevent stale-cache
    # false alerts when OHLCV data was briefly wrong at market open.
    # Rule: never suppress if live price genuinely ≤ stop × 1.01.
    def _is_genuine_exit(e):
        verdict = (e.get("verdict") or "").upper()
        if verdict not in ("EXIT NOW", "EXIT"):
            return False
        stop = None
        try:
            stop = float((e.get("trade") or {}).get("stop_loss") or 0) or None
        except (TypeError, ValueError):
            pass
        if not stop:
            return True  # no stop known — show the alert
        # Cross-check against live LTP (bypasses the 5-min OHLCV cache)
        try:
            from market_data import get_ltp
            sym   = e.get("symbol") or (e.get("trade") or {}).get("symbol") or ""
            live  = get_ltp(sym) if sym else None
            if live and float(live) > stop * 1.01:
                # Live price is clearly above stop — cached exit was stale/wrong
                return False
        except Exception:
            pass  # if LTP fails, fall through and show alert (conservative)
        return True

    urgent_exits = [e for e in exits if _is_genuine_exit(e)]
    for e in urgent_exits:
        sym_e = e.get("symbol") or (e.get("trade") or {}).get("symbol") or "?"
        rsn_e = e.get("exit_signals") or []
        rsn_s = " · ".join(rsn_e) if isinstance(rsn_e, list) else str(rsn_e)
        st.error(f"🚨 EXIT NOW — **{sym_e}** · {rsn_s}")

    # ── ROW 1: Directive · Capital · Portfolio Health ─────────────────
    _reg_u2   = (regime_lbl or "").upper()
    _rc2      = "regime-bull" if "BULL" in _reg_u2 else ("regime-bear" if "BEAR" in _reg_u2 else "regime-side")
    # clean HTML entities from overall_action
    action_clean = (overall_action
                    .replace("&#9888;", "⚠").replace("&#9989;", "✅")
                    .replace("&#128308;", "🔴").replace("&#128994;", "🟢"))
    rules_html  = "".join(
        f'<div class="rule-item">{r}</div>' for r in avoid_rules[:6]
    )
    deploy_line = (f'<span class="cmd-stat"><span class="cmd-lbl">Deploy</span>{inr(deploy_amt)}</span>'
                   if deploy_amt else "")
    top_watch   = (f'<span class="cmd-stat"><span class="cmd-lbl">Watch</span>'
                   f'<span style="color:var(--text-primary)">{top_sym}</span></span>'
                   if top_sym else "")

    d_col, c_col, h_col = st.columns([5, 3, 4], gap="large")

    with d_col:
        st.markdown(f'''
<div class="directive-card">
  <div class="dc-label">Today's Directive</div>
  <div class="dc-action">{action_clean}</div>
  <div class="dc-meta">
    <span class="dc-regime {_rc2}">◉ {regime_lbl}</span>
    {deploy_line}
    {top_watch}
  </div>
  {'<div class="dc-rules"><div class="dc-rules-label">Avoid Rules</div>' + rules_html + '</div>' if avoid_rules else ''}
</div>''', unsafe_allow_html=True)

        for w in (warnings or [])[:2]:
            if isinstance(w, tuple):   txt = w[1] if len(w) > 1 else str(w[0])
            elif isinstance(w, str):   txt = w
            else:                      txt = w.get("message", str(w))
            warn_card(txt)

    with c_col:
        bar_pct   = min(deployed_pct, 100)
        bar_color = ("var(--gain)" if bar_pct < 60
                     else "var(--warn)" if bar_pct < 85 else "var(--loss)")
        st.markdown(f'''
<div class="capital-card">
  <div class="cc-label">Capital Status</div>
  <div class="cc-main">{inr(cash_avail)}</div>
  <div class="cc-sublabel">Cash Available</div>
  <div class="cc-bar-track">
    <div class="cc-bar-fill" style="width:{bar_pct}%;background:{bar_color}"></div>
  </div>
  <div class="cc-meta">{bar_pct}% deployed &nbsp;·&nbsp; {slots_open} slot{"s" if slots_open != 1 else ""} open</div>
  <div class="cc-pills">
    <span class="cc-pill">Risk {inr(max_risk)}/trade</span>
    <span class="cc-pill">Deploy {inr(max_deploy)} max</span>
  </div>
</div>''', unsafe_allow_html=True)

    with h_col:
        heat_color = ("var(--loss)"   if heat == "HOT"
                      else "var(--warn)"  if heat == "WARM" else "var(--gain)")
        heat_bg    = ("var(--loss-dim)"  if heat == "HOT"
                      else "var(--warn-dim)" if heat == "WARM" else "var(--gain-dim)")
        div_bar_w  = min(int(div_score), 100)
        div_color  = ("var(--gain)" if div_score >= 60
                      else "var(--warn)" if div_score >= 40 else "var(--loss)")
        risk_color = ("var(--loss)" if ph_risk_pct > 4
                      else "var(--warn)" if ph_risk_pct > 2 else "var(--gain)")
        st.markdown(f'''
<div class="health-card">
  <div class="hc-label">Portfolio Pulse</div>
  <div class="hc-heat" style="color:{heat_color};background:{heat_bg}">{heat}</div>
  <div class="hc-stats">
    <div class="hc-row">
      <span class="hc-stat-lbl">Div Score</span>
      <div class="hc-stat-bar-wrap">
        <div class="hc-stat-bar" style="width:{div_bar_w}%;background:{div_color}"></div>
      </div>
      <span class="hc-stat-val" style="color:{div_color}">{div_score}/100</span>
    </div>
    <div class="hc-row">
      <span class="hc-stat-lbl">Open Risk</span>
      <span class="hc-stat-val" style="color:{risk_color}">{ph_risk_pct:.2f}%</span>
    </div>
    <div class="hc-row">
      <span class="hc-stat-lbl">Cash</span>
      <span class="hc-stat-val">{cash_pct:.1f}%</span>
    </div>
    <div class="hc-row">
      <span class="hc-stat-lbl">Concentration</span>
      <span class="hc-stat-val" style="color:var(--text-secondary);font-size:11px">{concentration}</span>
    </div>
  </div>
  {'<div class="hc-corr">⚠ ' + corr_warn + '</div>' if corr_warn else ''}
</div>''', unsafe_allow_html=True)

    spacer(20)

    # ── ROW 2: Top Opportunity HERO (7/12) · Positions / Breadth (5/12) ──
    opp_col, right_col = st.columns([7, 5], gap="large")

    with opp_col:
        st.markdown(section_header("Top Opportunity"), unsafe_allow_html=True)
        try:
            opps = _load_opportunities()
        except Exception:
            opps = []

        if not opps:
            st.markdown(
                empty_state("🔍", "No opportunities", "Run morning scan first."),
                unsafe_allow_html=True,
            )
        else:
            top      = opps[0]
            sym_t    = top.get("symbol", "—")
            sc       = int(top.get("score") or 0)
            conf_t   = float(top.get("confidence_pct") or top.get("confidence") or 0)
            entry_lo = float(top.get("entry_zone_low")  or top.get("entry") or 0)
            entry_hi = float(top.get("entry_zone_high") or entry_lo)
            stop_t   = float(top.get("stop") or 0)
            t1_t     = float(top.get("target_1") or 0)
            t2_t     = float(top.get("target_2") or 0)
            t3_t     = float(top.get("target_3") or 0)
            rr_t     = float(top.get("rr_ratio") or top.get("rr_t2") or 0)
            name_t   = top.get("company_name") or ""
            setup_t  = top.get("setup_type") or ""
            sector_t = top.get("sector") or ""
            risk_lv  = top.get("risk_level") or ""
            why_lst  = top.get("why_narrative") or []
            fail_lst = top.get("why_fail") or []
            holding  = top.get("expected_holding_days") or ""
            rsi_t    = float(top.get("rsi") or 0)
            adx_t    = float(top.get("adx") or 0)
            vol_r    = float(top.get("vol_ratio") or 0)
            ret_1m   = float(top.get("ret_1m") or 0)
            patterns = top.get("patterns") or []
            cs_pats  = top.get("candlestick_patterns") or []
            close30  = top.get("close_30d") or []
            s_ema    = int(top.get("score_ema") or 0)
            s_rsi    = int(top.get("score_rsi") or 0)
            s_vol    = int(top.get("score_vol") or 0)
            s_adx    = int(top.get("score_adx") or 0)
            s_rs     = int(top.get("score_rs")  or 0)
            pos_val  = float(top.get("position_value") or 0)

            # Large SVG score ring (96px)
            sc_color = "var(--gain)" if sc >= 80 else ("var(--warn)" if sc >= 65 else "var(--text-muted)")
            ring_svg = (
                f'<svg width="96" height="96" viewBox="0 0 80 80">'
                f'<circle cx="40" cy="40" r="34" fill="none" stroke="rgba(255,255,255,0.07)" stroke-width="6"/>'
                f'<circle cx="40" cy="40" r="34" fill="none" stroke="{sc_color}" stroke-width="6"'
                f' stroke-dasharray="213.6" stroke-dashoffset="{213.6*(1-sc/100):.1f}"'
                f' stroke-linecap="round" transform="rotate(-90 40 40)"/>'
                f'<text x="40" y="46" font-family="\'JetBrains Mono\',monospace" font-size="20"'
                f' font-weight="800" fill="var(--text-primary)" text-anchor="middle">{sc}</text>'
                f'<text x="40" y="57" font-family="\'JetBrains Mono\',monospace" font-size="8"'
                f' fill="var(--text-muted)" text-anchor="middle">/100</text>'
                f'</svg>'
            )

            # 30-day inline sparkline
            spark_html = ""
            if len(close30) >= 5:
                mn = min(close30); mx = max(close30); rng = mx - mn or 1
                pts  = [f"{i/(len(close30)-1)*400:.1f},{50-(p-mn)/rng*46:.1f}" for i, p in enumerate(close30)]
                path = "M" + " L".join(pts)
                spk_c = "var(--gain)" if close30[-1] >= close30[0] else "var(--loss)"
                spark_html = (
                    f'<div class="ohc-sparkline">'
                    f'<svg width="100%" height="50" viewBox="0 0 400 50" preserveAspectRatio="none">'
                    f'<defs><linearGradient id="sg_{sym_t}" x1="0" y1="0" x2="0" y2="1">'
                    f'<stop offset="0%" stop-color="{spk_c}" stop-opacity="0.25"/>'
                    f'<stop offset="100%" stop-color="{spk_c}" stop-opacity="0.00"/>'
                    f'</linearGradient></defs>'
                    f'<path d="{path} L400,50 L0,50 Z" fill="url(#sg_{sym_t})"/>'
                    f'<path d="{path}" fill="none" stroke="{spk_c}" stroke-width="1.8"'
                    f' stroke-linecap="round" stroke-linejoin="round"/>'
                    f'</svg></div>'
                )

            # Tags
            tags_html = ""
            if sector_t:
                tags_html += f'<span class="tag-pill tag-sector">{sector_t}</span>'
            pat_label = (patterns + cs_pats)[:1]
            if pat_label:
                tags_html += f'<span class="tag-pill tag-pattern">{pat_label[0]}</span>'
            if risk_lv:
                rc_tag = "tag-risk-" + risk_lv.lower().replace(" ", "-")
                tags_html += f'<span class="tag-pill {rc_tag}">{risk_lv} Risk</span>'

            def _pf(p):
                return f"₹{p:,.0f}" if p else "—"

            # BUY CTA (replaces small badge)
            entry_range = _pf(entry_lo) + (f"–{entry_hi:,.0f}" if entry_hi and entry_hi != entry_lo else "")
            buy_cta = (f'<div class="buy-cta">'
                       f'<span class="buy-cta-label">🟢 BUY</span>'
                       f'<span class="buy-cta-entry">{entry_range}</span>'
                       f'</div>')

            # Journey labels
            entry_lbl = _pf(entry_lo) + ("–" + _pf(entry_hi) if entry_hi and entry_hi != entry_lo else "")
            j_data = [
                ("SL",    _pf(stop_t),  "var(--loss)"),
                ("ENTRY", entry_lbl,    "var(--accent-bright)"),
                ("T1",    _pf(t1_t),    "var(--gain)"),
                ("T2",    _pf(t2_t),    "var(--gain)" if t2_t else "var(--text-muted)"),
                ("T3",    _pf(t3_t),    "var(--gain)" if t3_t else "var(--text-muted)"),
            ]
            jlabels_html = "".join(
                f'<div class="ojl2"><span class="ojl2-top">{lbl}</span>'
                f'<span class="ojl2-val" style="color:{clr}">{val}</span></div>'
                for lbl, val, clr in j_data
            )

            # Confidence bar with tier label
            conf_tier  = "High Conviction" if conf_t >= 75 else ("Medium Conviction" if conf_t >= 55 else "Low Conviction")
            conf_color = "var(--gain)" if conf_t >= 75 else ("var(--warn)" if conf_t >= 55 else "var(--loss)")
            conf_html  = (
                f'<div class="conf-bar-section">'
                f'<div class="conf-bar-header">'
                f'<span class="conf-bar-label">Conviction</span>'
                f'<span class="conf-bar-pct" style="color:{conf_color}">{conf_t:.0f}% · {conf_tier}</span>'
                f'</div>'
                f'<div class="conf-bar-track">'
                f'<div class="conf-bar-fill" style="width:{conf_t}%;background:{conf_color}"></div>'
                f'</div></div>'
            )

            # Stats row
            rr_color  = "var(--gain)"  if rr_t >= 2  else "var(--warn)"
            r1m_color = "var(--gain)"  if ret_1m >= 0 else "var(--loss)"
            r1m_sign  = "+"            if ret_1m >= 0 else ""
            stats_html = (
                f'<div class="ohc-stats-row">'
                f'<div class="ohc-stat-cell"><span class="osc-l">Best R:R</span>'
                f'<span class="osc-v" style="color:{rr_color}">{rr_t:.1f}×</span></div>'
                f'<div class="ohc-stat-cell"><span class="osc-l">Position</span>'
                f'<span class="osc-v" style="font-size:11px">{inr(pos_val)}</span></div>'
                f'<div class="ohc-stat-cell"><span class="osc-l">Holding</span>'
                f'<span class="osc-v" style="font-size:10px;line-height:1.4">{holding or "—"}</span></div>'
                f'<div class="ohc-stat-cell"><span class="osc-l">1M Return</span>'
                f'<span class="osc-v" style="color:{r1m_color}">{r1m_sign}{ret_1m:.1f}%</span></div>'
                f'</div>'
            )

            # Icon pills (parse faster than text)
            icon_parts = []
            if rsi_t:
                ri = "🔴" if rsi_t > 70 else ("🟡" if rsi_t > 60 else "🟢")
                rc2 = "var(--loss)" if rsi_t > 70 else ("var(--warn)" if rsi_t > 60 else "var(--text-secondary)")
                icon_parts.append(f'<span class="icon-pill" style="color:{rc2}">{ri} RSI {rsi_t:.0f}</span>')
            if adx_t:
                ai2 = "🔥" if adx_t > 35 else ("⚡" if adx_t > 25 else "💤")
                ac2 = "var(--gain)" if adx_t > 25 else "var(--text-muted)"
                icon_parts.append(f'<span class="icon-pill" style="color:{ac2}">{ai2} ADX {adx_t:.0f}</span>')
            if vol_r:
                vi2 = "📈" if vol_r >= 2 else "📊"
                vc2 = "var(--gain)" if vol_r >= 2 else "var(--text-secondary)"
                icon_parts.append(f'<span class="icon-pill" style="color:{vc2}">{vi2} {vol_r:.1f}× Vol</span>')
            icon_row = (f'<div class="icon-pill-row">{"".join(icon_parts)}</div>'
                        if icon_parts else "")

            # Score breakdown bars
            sbd_items = [("EMA", s_ema, 25), ("RSI", s_rsi, 20), ("VOL", s_vol, 20), ("ADX", s_adx, 20), ("RS", s_rs, 15)]
            sbd_cells = "".join(
                f'<div class="sbd-cell"><div class="sbd-lbl">{lbl}</div>'
                f'<div class="sbd-bar-track"><div class="sbd-bar-fill"'
                f' style="width:{(val/mx_v*100) if mx_v else 0:.0f}%;background:{sc_color}"></div></div>'
                f'<div class="sbd-val" style="color:{sc_color}">{val}</div></div>'
                for lbl, val, mx_v in sbd_items
            )
            breakdown_html = (f'<div class="score-breakdown"><div class="sbd-title">Score Breakdown</div>'
                              f'<div class="sbd-grid">{sbd_cells}</div></div>')

            # Scannable bullets (icons parsed faster than paragraphs)
            scan_items = []
            if adx_t and adx_t > 25:
                scan_items.append(("good", f"Strong trend — ADX {adx_t:.0f}"))
            if rsi_t:
                if rsi_t < 65:
                    scan_items.append(("good", f"RSI {rsi_t:.0f} — room for continuation"))
                else:
                    scan_items.append(("warn", f"RSI {rsi_t:.0f} — elevated, watch for fade"))
            if vol_r and vol_r >= 1.5:
                scan_items.append(("good", f"Volume {vol_r:.1f}× average — institutional signal"))
            if ret_1m and ret_1m > 1:
                scan_items.append(("good", f"Sector outperforming Nifty by {ret_1m:.1f}% this month"))
            for item in (why_lst or [])[:2]:
                kind = "warn" if any(kw in item.lower() for kw in ["risk", "resist", "weak", "sell", "pull"]) else "good"
                scan_items.append((kind, item[:90] + ("…" if len(item) > 90 else "")))
            for item in (fail_lst or [])[:1]:
                scan_items.append(("warn", item[:90] + ("…" if len(item) > 90 else "")))

            scan_rows = "".join(
                f'<div class="scan-item scan-{k}">'
                f'<span class="scan-icon">{"✓" if k=="good" else "⚠"}</span>'
                f'<span class="scan-text">{txt}</span></div>'
                for k, txt in scan_items[:7]
            )
            scan_html = f'<div class="scan-list">{scan_rows}</div>' if scan_rows else ""

            st.markdown(f'''<div class="opp-hero-card">
  <div class="ohc-header">
    <div class="ohc-ring-wrap">{ring_svg}</div>
    <div class="ohc-title-group">
      <div class="ohc-sym">{sym_t}</div>
      <div class="ohc-name">{name_t}</div>
      <div class="ohc-tags">{tags_html}</div>
    </div>
    {buy_cta}
  </div>
  {spark_html}
  <div class="ohc-journey">
    <div class="ohc-journey-track">
      <div class="ohc-j-seg ohc-j-stop"></div>
      <div class="ohc-j-seg ohc-j-entry"></div>
      <div class="ohc-j-seg ohc-j-t1"></div>
      <div class="ohc-j-seg ohc-j-t2"></div>
      <div class="ohc-j-seg ohc-j-t3"></div>
    </div>
    <div class="ohc-journey-lbls">{jlabels_html}</div>
  </div>
  {conf_html}
  {stats_html}
  {icon_row}
  {breakdown_html}
  {scan_html}
</div>''', unsafe_allow_html=True)

            if len(opps) > 1:
                spacer(8)
                st.markdown(
                    f'<p style="font-family:var(--font-mono);font-size:11px;'
                    f'color:var(--text-muted);text-align:center">'
                    f'+{len(opps)-1} more in Screener tab</p>',
                    unsafe_allow_html=True,
                )

    with right_col:
        if open_trades:
            st.markdown(section_header("Open Positions"), unsafe_allow_html=True)
            exit_map = {}
            for _e in exits:
                _sk = ((_e.get("symbol") or (_e.get("trade") or {}).get("symbol") or "")).upper()
                exit_map[_sk] = _e

            pos_cards = []
            for t in open_trades:
                sym    = t.get("symbol", "?")
                entry  = t.get("entry_price") or t.get("entry") or 0
                stop   = t.get("stop_loss")   or t.get("stop")  or 0
                t1     = t.get("target_1")    or t.get("target1") or 0
                ex     = exit_map.get(sym.upper(), {})
                price  = ex.get("price") or entry
                # sanitise NaN from yfinance history gaps
                try:
                    price = float(price)
                    if price != price:  # NaN check
                        price = entry
                except (TypeError, ValueError):
                    price = entry
                upnl   = ex.get("unrealised_pnl")
                upct   = ex.get("unrealised_pct")
                # sanitise NaN floats
                if upnl is not None and upnl != upnl: upnl = None
                if upct is not None and upct != upct: upct = None
                verd   = ex.get("verdict") or "HOLD"

                pnl_fmt = inr(upnl) if (upnl is not None and upnl == upnl) else "—"
                pct_fmt = pct(upct) if (upct is not None and upct == upct) else "—"
                pnl_cls = "c-green"  if (upnl or 0) >= 0 else "c-red"

                if price and stop and float(price) > 0:
                    to_stop  = (float(price) - float(stop)) / float(price) * 100
                    bar_fill = max(5, min(95, 100 - to_stop / 0.25))
                else:
                    to_stop = None; bar_fill = 50
                if price and t1 and float(price) > 0:
                    to_t1 = (float(t1) - float(price)) / float(price) * 100
                else:
                    to_t1 = None

                to_stop_txt = f"{to_stop:.1f}% to SL" if to_stop is not None else "—"
                to_t1_txt   = f"+{to_t1:.1f}% to T1"  if to_t1  is not None else "—"
                v_color     = ("var(--loss)"  if "EXIT"  in verd.upper()
                               else "var(--warn)" if "WATCH" in verd.upper()
                               else "var(--text-muted)")

                pos_cards.append(
                    f'<div class="pos-mini-card">'
                    f'<div class="pmc-header"><span class="pmc-sym">{sym}</span>'
                    f'<span class="pos-verdict" style="background:{v_color}20;color:{v_color}">{verd}</span></div>'
                    f'<div class="pmc-pnl {pnl_cls}">{pnl_fmt}<span class="pmc-pct"> {pct_fmt}</span></div>'
                    f'<div class="pmc-meta"><span style="color:var(--loss)">{to_stop_txt}</span>'
                    f'<span style="color:var(--gain)">{to_t1_txt}</span></div>'
                    f'<div class="pmc-bar-track"><div class="pmc-bar-fill" style="width:{bar_fill:.0f}%"></div></div>'
                    f'</div>'
                )
            st.markdown('<div class="pos-strip">' + ''.join(pos_cards) + '</div>', unsafe_allow_html=True)

        else:
            # ── No positions → Advance / Decline breadth widget ──────────
            st.markdown(section_header("Market Breadth"), unsafe_allow_html=True)
            try:
                breadth  = _load_breadth()
                b_score  = float(breadth.get("breadth_score") or 0)
                b_label  = breadth.get("breadth_label") or "—"
                b_pos    = int(breadth.get("positive_sectors") or 0)
                b_total  = int(breadth.get("total_sectors") or 0)
                b_neg    = b_total - b_pos
                sectors  = breadth.get("sector_returns") or {}
                b_color  = "var(--gain)" if b_score > 60 else ("var(--warn)" if b_score > 40 else "var(--loss)")
                b_badge  = "buy" if b_score > 60 else ("watch" if b_score > 40 else "skip")
                sentiment = ("🟢 Bullish" if b_score > 60
                             else "🔴 Bearish" if b_score < 40 else "⚪ Neutral")
                adv_pct  = (b_pos / b_total * 100) if b_total else 50.0

                sorted_s = sorted(sectors.items(), key=lambda x: x[1], reverse=True)[:8]
                max_abs  = max((abs(v) for _, v in sorted_s), default=1)
                rows_html = "".join(
                    f'<div class="sector-row">'
                    f'<span class="sr-name">{s_name[:12]}</span>'
                    f'<div class="sr-bar-track"><div class="sr-bar-fill"'
                    f' style="width:{min(abs(pct)/max(max_abs,.01)*100,100):.0f}%;'
                    f'background:{"var(--gain)" if pct >= 0 else "var(--loss)"}"></div></div>'
                    f'<span class="sr-pct" style="color:{"var(--gain)" if pct >= 0 else "var(--loss)"}">'
                    f'{"+" if pct >= 0 else ""}{pct:.1f}%</span></div>'
                    for s_name, pct in sorted_s
                )

                st.markdown(f'''<div class="breadth-card">
  <div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:16px">
    <div>
      <div class="bc-score-big" style="color:{b_color}">{b_score:.0f}</div>
      <div class="bc-score-lbl">Breadth Score</div>
    </div>
    <div style="text-align:right">
      <div style="font-family:var(--font-sans);font-size:18px;font-weight:700;color:var(--text-primary)">{sentiment}</div>
      <div class="bc-meta" style="margin-top:4px">{b_pos} advance · {b_neg} decline</div>
    </div>
  </div>
  <div style="margin-bottom:16px">
    <div class="adv-dec-row">
      <span class="adv-dec-lbl" style="color:var(--gain)">Advance</span>
      <div class="sr-bar-track"><div class="sr-bar-fill" style="width:{adv_pct:.0f}%;background:var(--gain)"></div></div>
      <span class="adv-dec-ct" style="color:var(--gain)">{b_pos}</span>
    </div>
    <div class="adv-dec-row">
      <span class="adv-dec-lbl" style="color:var(--loss)">Decline</span>
      <div class="sr-bar-track"><div class="sr-bar-fill" style="width:{100-adv_pct:.0f}%;background:var(--loss)"></div></div>
      <span class="adv-dec-ct" style="color:var(--loss)">{b_neg}</span>
    </div>
  </div>
  {rows_html}
</div>''', unsafe_allow_html=True)
            except Exception:
                st.markdown(
                    empty_state("📊", "Breadth data unavailable", "Check data connection and retry."),
                    unsafe_allow_html=True,
                )

    spacer(20)

    # ── ROW 3: AI Brief · Today's Lesson ─────────────────────────────
    brief_col, lesson_col = st.columns([3, 2], gap="large")

    with brief_col:
        if ai_txt:
            st.markdown(
                f'<div class="ai-card">'
                f'<span class="ai-card-label">◈ AI Morning Brief</span>'
                f'{ai_txt}'
                f'</div>',
                unsafe_allow_html=True,
            )

    with lesson_col:
        lesson_title = (lesson.get("title") or lesson.get("source")
                        or lesson.get("category") or "Trading Insight")
        lesson_body  = (lesson.get("body") or lesson.get("lesson")
                        or lesson.get("text") or "")
        lesson_app   = lesson.get("application") or ""
        if lesson_body:
            st.markdown(f'''
<div class="lesson-card">
  <div class="lc-label">Today's Lesson</div>
  <div class="lc-title">{lesson_title}</div>
  <div class="lc-body">{lesson_body}</div>
  {'<div class="lc-application">↳ ' + lesson_app + '</div>' if lesson_app else ''}
</div>''', unsafe_allow_html=True)

    # ── Watch/Hold exit signals (collapsed) ──────────────────────────
    non_urgent = [e for e in exits
                  if (e.get("verdict") or "").upper() not in ("EXIT NOW", "EXIT")]
    if non_urgent:
        spacer(8)
        with st.expander(f"Exit Signal Monitor — {len(non_urgent)} position{'s' if len(non_urgent) != 1 else ''}", expanded=False):
            for e in non_urgent:
                sym_e  = e.get("symbol") or (e.get("trade") or {}).get("symbol") or "—"
                verd_e = e.get("verdict") or "HOLD"
                rsn_e  = e.get("exit_signals") or e.get("watch_signals") or []
                rsn_s  = " · ".join(rsn_e) if isinstance(rsn_e, list) else str(rsn_e)
                v_cls  = ("c-red"   if "EXIT"  in verd_e.upper()
                          else "c-amber" if "WATCH" in verd_e.upper() else "c-green")
                signal_row(f"{sym_e}  {rsn_s}", verd_e, v_cls)
# ════════════════════════════════════════════════════════════════════════════════
with tab_market:
    col_main, col_side = st.columns([2, 1], gap="large")

    with col_main:
        st.markdown(section_header("Market Regime"), unsafe_allow_html=True)
        nifty_price = market.get("nifty_price")
        vix         = market.get("vix")
        rs          = market.get("regime_score")

        _r1, _r2, _r3 = st.columns(3)
        kpi(_r1, "Nifty 50",     f"{nifty_price:,.0f}" if nifty_price else "—", "c-text")
        _vix_css = "c-red" if (vix or 0) > 20 else ("c-green" if (vix or 0) < 12 else "c-amber")
        kpi(_r2, "India VIX",    f"{vix:.1f}" if vix else "—", _vix_css)
        kpi(_r3, "Regime Score", f"{rs:.0f}" if isinstance(rs, (int, float)) else (rs or "—"), "c-text")

        deploy_reasons = market.get("deploy_reasons") or []
        if deploy_reasons:
            spacer(8)
            st.markdown(section_header("Deployment Reasoning"), unsafe_allow_html=True)
            for _reason in deploy_reasons:
                signal_row(f"→ {_reason}", "")

        signals = market.get("regime_signals") or market.get("signals") or []
        if signals:
            spacer(8)
            st.markdown(section_header("Regime Signals"), unsafe_allow_html=True)
            for _s in signals:
                if isinstance(_s, dict):
                    _lbl  = _s.get("label") or _s.get("name", "Signal")
                    _sc   = _s.get("score", 0)
                    _css  = "c-green" if _sc > 0 else ("c-red" if _sc < 0 else "c-dim")
                    _sign = "+" if _sc > 0 else ""
                    signal_row(_lbl, f"{_sign}{_sc}", _css)
                else:
                    signal_row(str(_s), "")

        spacer(8)
        try:
            holdings = _load_holdings() or []
            if holdings:
                st.markdown(section_header("Long-Term Holdings"), unsafe_allow_html=True)
                h_rows = [{
                    "Symbol": h.get("symbol", "—"),
                    "Action": h.get("action", "—"),
                    "Score":  str(h.get("score", "—")),
                    "Reason": str(h.get("reason") or h.get("why") or "—"),
                } for h in holdings]
                try:
                    st.dataframe(pd.DataFrame(h_rows), use_container_width=True, hide_index=True)
                except Exception:
                    st.warning("Holdings table could not be rendered right now.")
            else:
                st.markdown(
                    empty_state("🏦", "No holdings loaded", "Add HOLDINGS to config.py to enable."),
                    unsafe_allow_html=True,
                )
        except Exception:
            st.warning("Long-term holdings are temporarily unavailable.")

    with col_side:
        st.markdown(section_header("Market Breadth"), unsafe_allow_html=True)
        try:
            breadth = _load_breadth()
            bscore  = breadth.get("breadth_score", 0)
            bgrade  = breadth.get("breadth_label") or breadth.get("grade", "—")
            pos_sec = breadth.get("positive_sectors", 0)
            tot_sec = breadth.get("total_sectors", 0)
            _b_css  = "c-green" if bscore > 60 else ("c-amber" if bscore > 40 else "c-red")

            _bk1, _bk2, _bk3 = st.columns(3)
            kpi(_bk1, "Breadth",   f"{bscore:.0f}/100", _b_css)
            kpi(_bk2, "Grade",     bgrade, _b_css)
            kpi(_bk3, "Sectors +", f"{pos_sec}/{tot_sec}", "c-text")

            sec_ret = breadth.get("sector_returns") or {}
            if sec_ret:
                sec_df = pd.DataFrame(
                    [{"Sector": k, "Return %": round(v, 2)} for k, v in sec_ret.items()]
                ).sort_values("Return %", ascending=True)
                fig = px.bar(
                    sec_df, x="Return %", y="Sector", orientation="h",
                    color="Return %",
                    color_continuous_scale=["#FF4757", "#1A1A2E", "#00D4AA"],
                    height=300,
                )
                fig.update_layout(**plotly_layout(), coloraxis_showscale=False,
                    margin=dict(l=0, r=0, t=20, b=0))
                fig.update_traces(marker_line_width=0,
                                  hovertemplate="%{y}<br>%{x:+.2f}%<extra></extra>")
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        except Exception:
            st.markdown(
                empty_state("📊", "Breadth data unavailable", "Market breadth could not be loaded right now."),
                unsafe_allow_html=True,
            )

        spacer(8)
        st.markdown(section_header("Drawdown"), unsafe_allow_html=True)
        ddpct    = dd.get("drawdown_pct", 0) or 0
        max_dd   = dd.get("max_drawdown_pct")
        size_mul = dd.get("size_multiplier", 1.0) or 1.0

        _dd1, _dd2, _dd3 = st.columns(3)
        kpi(_dd1, "Current DD",     pct(ddpct),                                   "c-red" if ddpct < -2 else "c-text")
        kpi(_dd2, "Max DD",         pct(max_dd) if max_dd is not None else "—",   "c-red")
        kpi(_dd3, "Size Multiplier",f"{size_mul:.2f}×",                            "c-amber" if size_mul < 1 else "c-text")

        consec = dd.get("consecutive_losses", 0) or 0
        if consec >= 2:
            spacer(4)
            warn_card(f"{consec} consecutive losses — reduce size.")

with tab_screener:
    # ── Scan status strip ─────────────────────────────────────────────────────
    _meta = _load_snapshot_meta()
    _ss_l, _ss_r = st.columns([6, 1])
    with _ss_l:
        if _meta.get("scan_time"):
            _age_label = _meta.get("freshness", "unknown")
            _sym_count = _meta.get("symbol_count", "—")
            _scan_ts   = _meta["scan_time"][:16].replace("T", " ")
            _fc = (
                "var(--gain)" if _age_label == "fresh"
                else ("var(--warn)" if _age_label == "warning" else "var(--loss)")
            )
            st.markdown(
                f'<div class="scan-strip">'
                f'<span>📸 Last scan: <strong style="color:var(--text-primary)">{_scan_ts}</strong></span>'
                f'<span class="ss-sep">·</span>'
                f'<span>{_sym_count} symbols</span>'
                f'<span class="ss-sep">·</span>'
                f'<span style="color:{_fc};font-weight:700;text-transform:uppercase;font-size:10px">{_age_label}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="scan-strip"><span style="color:var(--warn)">⚠ No snapshot found — run morning scan first</span></div>',
                unsafe_allow_html=True,
            )
    with _ss_r:
        if st.button("🔄", key="btn_run_scan", use_container_width=True, help="Refresh snapshot"):
            _load_opportunities.clear()
            _load_snapshot_meta.clear()
            st.rerun()

    try:
        opps = _load_opportunities() or []
    except Exception:
        opps = []
        st.warning("Screener data is temporarily unavailable.")

    if not opps:
        st.markdown(
            empty_state("📊", "No opportunities loaded", "Run morning scan first"),
            unsafe_allow_html=True,
        )
    else:
        # ── Compact filter bar: Row 1 ──────────────────────────────────────
        _sf1, _sf2, _sf3, _sf4, _sf5, _sf6 = st.columns([2, 2, 2, 2, 2, 3], gap="small")
        with _sf1:
            min_score = st.slider("Min Score", 40, 100, 50, key="scr_min_score")
        with _sf2:
            setup_types = sorted({o.get("setup_type", "—") for o in opps if o.get("setup_type")})
            sel_setup   = st.selectbox("Setup", ["All"] + setup_types, key="scr_setup_type")
        with _sf3:
            from config import SECTOR_MAP as _SM
            all_sectors = ["All"] + sorted(_SM.keys())
            sector_filter = st.selectbox("Sector", all_sectors, key="scr_sector")
        with _sf4:
            risk_filter = st.selectbox("Risk", ["All", "Low", "Medium", "High"], key="scr_risk")
        with _sf5:
            sort_by = st.selectbox("Sort", ["Score ↓", "R:R ↓", "Confidence ↓"], key="scr_sort_by")
        with _sf6:
            search = st.text_input(
                "Search", value="", key="screener_sym_search",
                placeholder="RELIANCE or Amara Raja…"
            ).strip().upper()

        # ── Row 2 ─────────────────────────────────────────────────────────
        _sg1, _sg2, _sg3, _sg4 = st.columns([2, 2, 2, 2], gap="small")
        with _sg1:
            min_conf = st.slider("Min Confidence", 0, 90, 0, 5, key="scr_conf")
        with _sg2:
            min_vol = st.selectbox("Min Volume", ["Any", ">1.3×", ">2.0×", ">3.0×"], key="scr_vol")
        with _sg3:
            ipo_age_filter = st.selectbox(
                "IPO Age", ["All", ">90d (established)", "30–90d", "<30d (new)"], key="scr_ipo_age"
            )
        with _sg4:
            pattern_filter = st.selectbox(
                "Pattern",
                ["All", "🔺 Ascending Triangle", "📈 Stoch Crossover",
                 "🔨 Hammer", "🌅 Morning Star", "🪖 Three White Soldiers", "🕯 Bullish Engulfing"],
                key="scr_pattern",
            )

        # ── Apply filters ─────────────────────────────────────────────────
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
        _vol_thresh = {"Any": 0.0, ">1.3×": 1.3, ">2.0×": 2.0, ">3.0×": 3.0}
        if _vol_thresh.get(min_vol, 0.0) > 0:
            filtered = [o for o in filtered if (o.get("vol_ratio") or 0) >= _vol_thresh[min_vol]]
        if ipo_age_filter == ">90d (established)":
            filtered = [o for o in filtered if (o.get("ipo_age_days") or 0) >= 90]
        elif ipo_age_filter == "30–90d":
            filtered = [o for o in filtered if 30 <= (o.get("ipo_age_days") or 0) < 90]
        elif ipo_age_filter == "<30d (new)":
            filtered = [o for o in filtered if (o.get("ipo_age_days") or 0) < 30]
        _pattern_map = {
            "🔺 Ascending Triangle": "Ascending Triangle",
            "📈 Stoch Crossover": "Stoch Crossover",
        }
        _candle_map = {
            "🔨 Hammer": "hammer", "🌅 Morning Star": "morning_star",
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
        sort_key = {
            "Score ↓":      lambda x: -(x.get("score", 0) or 0),
            "R:R ↓":        lambda x: -(x.get("rr_ratio", 0) or 0),
            "Confidence ↓": lambda x: -(x.get("confidence_pct", 0) or 0),
        }.get(sort_by, lambda x: -(x.get("score", 0) or 0))
        filtered = sorted(filtered, key=sort_key)

        # ── Summary stats bar ─────────────────────────────────────────────
        if filtered:
            _avg_sc = sum(o.get("score", 0) or 0 for o in filtered) / len(filtered)
            _avg_rr = sum(o.get("rr_ratio", 0) or 0 for o in filtered) / len(filtered)
            _avg_cf = sum(o.get("confidence_pct", 0) or 0 for o in filtered) / len(filtered)
            st.markdown(
                f'<div class="screener-stats-bar">'
                f'<span class="ssb-item"><span class="ssb-lbl">SHOWING</span>{len(filtered)} / {len(opps)}</span>'
                f'<span class="ssb-sep">&middot;</span>'
                f'<span class="ssb-item"><span class="ssb-lbl">AVG SCORE</span>{_avg_sc:.0f}</span>'
                f'<span class="ssb-sep">&middot;</span>'
                f'<span class="ssb-item"><span class="ssb-lbl">AVG R:R</span>{_avg_rr:.1f}&times;</span>'
                f'<span class="ssb-sep">&middot;</span>'
                f'<span class="ssb-item"><span class="ssb-lbl">AVG CONF</span>{_avg_cf:.0f}%</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="screener-stats-bar" style="color:var(--text-muted);justify-content:center">'
                '&#x26A0;&#xFE0F; No stocks match your filters — try relaxing the criteria'
                '</div>',
                unsafe_allow_html=True,
            )

        # ── Trade card builder ────────────────────────────────────────────
        def _build_card_v2(opp):
            _sym     = opp.get("symbol", "—")
            _sc_v    = int(opp.get("score") or 0)
            _conf_v  = float(opp.get("confidence_pct") or 0)
            _elo     = float(opp.get("entry_zone_low") or 0)
            _ehi     = float(opp.get("entry_zone_high") or _elo)
            _stop_v  = float(opp.get("stop") or 0)
            _t1_v    = float(opp.get("target_1") or 0)
            _t2_v    = float(opp.get("target_2") or 0)
            _t3_v    = float(opp.get("target_3") or 0)
            _rr_v    = float(opp.get("rr_ratio") or 0)
            _name_v  = opp.get("company_name") or ""
            _sector  = opp.get("sector") or "Other"
            _risk_v  = opp.get("risk_level") or "Medium"
            _rsi_v   = float(opp.get("rsi") or 0)
            _adx_v   = float(opp.get("adx") or 0)
            _vol_v   = float(opp.get("vol_ratio") or 0)
            _ret_v   = float(opp.get("ret_1m") or 0)
            _hold_v  = opp.get("expected_holding_days") or ""
            _hold_s  = _hold_v.split(" ")[0] if _hold_v else "—"
            _ipo_age = opp.get("ipo_age_days")
            _s_ema   = int(opp.get("score_ema") or 0)
            _s_rsi   = int(opp.get("score_rsi") or 0)
            _s_vol   = int(opp.get("score_vol") or 0)
            _s_adx   = int(opp.get("score_adx") or 0)
            _s_rs    = int(opp.get("score_rs") or 0)
            _why     = opp.get("why_narrative") or []
            _fail    = opp.get("why_fail") or []
            _cl30    = opp.get("close_30d") or []

            ring_svg = score_ring(_sc_v)

            _rbg  = ("rgba(16,185,129,.15)" if _risk_v == "Low"
                     else ("rgba(239,68,68,.15)" if _risk_v == "High" else "rgba(245,158,11,.15)"))
            _rclr = "var(--gain)" if _risk_v == "Low" else ("var(--loss)" if _risk_v == "High" else "var(--warn)")
            _ipo_html = ""
            if _ipo_age is not None and _ipo_age < 75:
                _ipo_lbl = "🆕" if _ipo_age < 30 else "📅"
                _ipo_html = (
                    f'<span style="background:rgba(124,110,250,.15);color:#9D90FF;'
                    f'padding:1px 7px;border-radius:10px;font-size:9.5px;font-weight:600;">'
                    f'{_ipo_lbl} IPO ~{_ipo_age}d</span>'
                )
            tags_html = (
                f'<span style="background:rgba(255,255,255,.07);color:var(--text-muted);'
                f'padding:1px 7px;border-radius:10px;font-size:9.5px;">{_sector}</span>'
                f'<span style="background:{_rbg};color:{_rclr};'
                f'padding:1px 7px;border-radius:10px;font-size:9.5px;font-weight:600;">{_risk_v}</span>'
                f'{_ipo_html}'
            )

            _snap_close = float(opp.get("snapshot_close") or 0)
            _zone_warn  = ""
            if _snap_close > 0 and _ehi > 0:
                _above_pct = (_snap_close - _ehi) / _ehi * 100
                if _above_pct > 3:
                    _zone_warn = (f'<span style="background:rgba(239,68,68,.15);color:var(--loss);'
                                  f'padding:1px 8px;border-radius:10px;font-size:9px;font-weight:600;'
                                  f'margin-left:6px;">⚠ +{_above_pct:.1f}% above zone</span>')
                elif _above_pct > 0:
                    _zone_warn = (f'<span style="background:rgba(245,158,11,.15);color:var(--warn);'
                                  f'padding:1px 8px;border-radius:10px;font-size:9px;font-weight:600;'
                                  f'margin-left:6px;">↑ +{_above_pct:.1f}% above zone</span>')
            e_fmt   = f"&#8377;{_elo:,.0f}" + (f"&ndash;{_ehi:,.0f}" if _ehi > _elo else "")
            rr_col  = "var(--gain)" if _rr_v >= 2 else "var(--warn)"
            cf_col  = "var(--gain)" if _conf_v >= 75 else ("var(--warn)" if _conf_v >= 55 else "var(--loss)")
            r1m_col = "var(--gain)" if _ret_v >= 0 else "var(--loss)"
            r1m_s   = "+" if _ret_v >= 0 else ""
            metrics_html = (
                f'<div class="tc2-metrics">'
                f'<div class="tc2-metric"><span class="tc2-ml">Conf</span>'
                f'<strong style="color:{cf_col}">{_conf_v:.0f}%</strong></div>'
                f'<div class="tc2-metric"><span class="tc2-ml">R:R</span>'
                f'<strong style="color:{rr_col}">{_rr_v:.1f}&times;</strong></div>'
                f'<div class="tc2-metric"><span class="tc2-ml">Hold</span>'
                f'<strong>{_hold_s}</strong></div>'
                f'<div class="tc2-metric"><span class="tc2-ml">1M</span>'
                f'<strong style="color:{r1m_col}">{r1m_s}{_ret_v:.1f}%</strong></div>'
                f'</div>'
            )

            def _pv(v):
                return f"&#8377;{v:,.0f}" if v else "&mdash;"

            j_items = [
                ("SL", _pv(_stop_v),    "var(--loss)"),
                ("E",  e_fmt,            "var(--accent-bright)"),
                ("T1", _pv(_t1_v),       "var(--gain)"),
                ("T2", _pv(_t2_v) if _t2_v else "&mdash;",
                 "var(--gain)" if _t2_v else "rgba(255,255,255,.2)"),
                ("T3", _pv(_t3_v) if _t3_v else "&mdash;",
                 "var(--gain)" if _t3_v else "rgba(255,255,255,.2)"),
            ]
            jl_html = "".join(
                f'<div class="tc2-jl"><span class="tc2-jlt">{lb}</span>'
                f'<span class="tc2-jlv" style="color:{cl};font-size:9.5px">{vl}</span></div>'
                for lb, vl, cl in j_items
            )
            journey_html = (
                '<div class="tc2-journey">'
                '<div class="ohc-journey-track">'
                '<div class="ohc-j-seg ohc-j-stop"></div>'
                '<div class="ohc-j-seg ohc-j-entry"></div>'
                '<div class="ohc-j-seg ohc-j-t1"></div>'
                '<div class="ohc-j-seg ohc-j-t2"></div>'
                '<div class="ohc-j-seg ohc-j-t3"></div>'
                '</div>'
                f'<div class="tc2-jlabels">{jl_html}</div>'
                '</div>'
            )

            pills = []
            if _rsi_v:
                ri = "🔴" if _rsi_v > 70 else ("🟡" if _rsi_v > 60 else "🟢")
                pills.append(f'<span class="tc2-pill">{ri} RSI {_rsi_v:.0f}</span>')
            if _adx_v:
                ai2 = "🔥" if _adx_v > 35 else ("⚡" if _adx_v > 25 else "💤")
                ac2 = "color:var(--gain)" if _adx_v > 25 else "color:var(--text-muted)"
                pills.append(f'<span class="tc2-pill" style="{ac2}">{ai2} ADX {_adx_v:.0f}</span>')
            if _vol_v:
                vi2 = "📈" if _vol_v >= 2 else "📊"
                vc2 = "color:var(--gain)" if _vol_v >= 2 else "color:var(--text-secondary)"
                pills.append(f'<span class="tc2-pill" style="{vc2}">{vi2} {_vol_v:.1f}&times;</span>')
            pills_html = f'<div class="tc2-pills">{"".join(pills)}</div>' if pills else ""

            sbd_items = [
                ("EMA", _s_ema, 25), ("RSI", _s_rsi, 20),
                ("VOL", _s_vol, 20), ("ADX", _s_adx, 20), ("RS", _s_rs, 15),
            ]
            sc_col = "var(--gain)" if _sc_v >= 80 else ("var(--warn)" if _sc_v >= 65 else "var(--text-muted)")
            sbd_html = "".join(
                f'<div class="tc2-sbd-cell"><div class="tc2-sbd-lbl">{lb}</div>'
                f'<div class="sbd-bar-track"><div class="sbd-bar-fill" style="width:{(v/mx*100) if mx else 0:.0f}%;'
                f'background:{sc_col}"></div></div>'
                f'<div class="tc2-sbd-val" style="color:{sc_col}">{v}</div></div>'
                for lb, v, mx in sbd_items
            )
            breakdown_html = f'<div class="tc2-breakdown">{sbd_html}</div>'

            scan_items = []
            if _adx_v > 25:
                scan_items.append(("good", f"ADX {_adx_v:.0f} — strong established trend"))
            if _rsi_v and _rsi_v < 65:
                scan_items.append(("good", f"RSI {_rsi_v:.0f} — momentum with room to run"))
            elif _rsi_v and _rsi_v >= 65:
                scan_items.append(("warn", f"RSI {_rsi_v:.0f} — elevated, watch for reversal"))
            if _vol_v and _vol_v >= 1.5:
                scan_items.append(("good", f"Volume {_vol_v:.1f}× — institutional footprint"))
            for item in (_why or [])[:1]:
                kw = ["risk", "resist", "weak", "sell", "pull"]
                kind = "warn" if any(k in str(item).lower() for k in kw) else "good"
                scan_items.append((kind, str(item)[:72]))
            for item in (_fail or [])[:1]:
                scan_items.append(("warn", str(item)[:72]))

            scan_rows = "".join(
                f'<div class="tc2-scan-item tc2-scan-{k}">'
                f'<span class="tc2-scan-icon">{"✓" if k == "good" else "⚠"}</span>'
                f'<span class="tc2-scan-text">{txt}</span></div>'
                for k, txt in scan_items[:4]
            )
            scan_html = f'<div class="tc2-scan">{scan_rows}</div>' if scan_rows else ""

            spark_html = ""
            if len(_cl30) >= 5:
                mn = min(_cl30); mx2 = max(_cl30); rng = mx2 - mn or 1
                pts  = [
                    f"{i/(len(_cl30)-1)*300:.1f},{40-(p-mn)/rng*36:.1f}"
                    for i, p in enumerate(_cl30)
                ]
                path = "M" + " L".join(pts)
                spk_c   = "var(--gain)" if _cl30[-1] >= _cl30[0] else "var(--loss)"
                spk_rgb = "16,185,129" if spk_c == "var(--gain)" else "244,63,94"
                spark_html = (
                    f'<div class="tc2-spark">'
                    f'<svg width="100%" height="36" viewBox="0 0 300 40" preserveAspectRatio="none">'
                    f'<defs><linearGradient id="tc2sg_{_sym}" x1="0" y1="0" x2="0" y2="1">'
                    f'<stop offset="0%" stop-color="{spk_c}" stop-opacity="0.2"/>'
                    f'<stop offset="100%" stop-color="{spk_c}" stop-opacity="0"/>'
                    f'</linearGradient></defs>'
                    f'<path d="{path} L300,40 L0,40 Z" fill="url(#tc2sg_{_sym})"/>'
                    f'<path d="{path}" fill="none" stroke="{spk_c}" stroke-width="1.5" stroke-linecap="round"/>'
                    f'</svg></div>'
                )

            return (
                f'<div class="trade-card-v2">'
                f'<div class="tc2-head">'
                f'<div class="tc2-ring">{ring_svg}</div>'
                f'<div class="tc2-info">'
                f'<div class="tc2-sym">{_sym}{_zone_warn}</div>'
                f'<div class="tc2-company">{_name_v or _sector}</div>'
                f'<div class="tc2-tags">{tags_html}</div>'
                f'</div>'
                f'<div class="tc2-cta">'
                f'<span class="tc2-cta-lbl">🟢 BUY</span>'
                f'<span class="tc2-cta-entry">{e_fmt}</span>'
                f'</div>'
                f'</div>'
                f'{spark_html}'
                f'{metrics_html}'
                f'{journey_html}'
                f'{pills_html}'
                f'{breakdown_html}'
                f'{scan_html}'
                f'</div>'
            )

        # ── 2-column card grid ────────────────────────────────────────────
        for _ci in range(0, len(filtered), 2):
            _pair  = filtered[_ci:_ci + 2]
            _gcols = st.columns(2, gap="medium")
            for _gcol, _opp in zip(_gcols, _pair):
                with _gcol:
                    st.markdown(_build_card_v2(_opp), unsafe_allow_html=True)
                    _t1_p   = _opp.get("target_1")
                    _t2_p   = _opp.get("target_2")
                    _t3_p   = _opp.get("target_3")
                    _elo_e  = _opp.get("entry_zone_low")
                    _rr_t1  = _opp.get("rr_t1") or _opp.get("rr_ratio")
                    _rr_t2  = _opp.get("rr_t2") or _opp.get("rr_ratio")
                    _rr_t3  = _opp.get("rr_t3")
                    _risk_u = _opp.get("risk_per_unit")
                    _why_e  = _opp.get("why_narrative") or []
                    _fail_e = _opp.get("why_fail") or []
                    _c30    = _opp.get("close_30d") or []
                    _c30d   = _opp.get("close_30d_dates") or []
                    _ipo_e  = _opp.get("ipo_age_days")

                    with st.expander("📊 Full Analysis", expanded=False):
                        if _ipo_e is not None and _ipo_e < 90:
                            st.warning(
                                f"⚠️ {'New listing' if _ipo_e < 30 else 'Young stock'} "
                                f"(~{_ipo_e}d old) — treat indicators with caution.",
                                icon=None,
                            )
                        _fa1, _fa2, _fa3, _fa4 = st.columns(4)
                        with _fa1:
                            st.metric("Risk/Unit", f"₹{_risk_u:,.0f}" if _risk_u else "—")
                        with _fa2:
                            _t1pct = ((_t1_p / _elo_e) - 1) * 100 if (_t1_p and _elo_e) else None
                            st.metric(
                                f"T1 · {_rr_t1:.1f}×" if _rr_t1 else "T1",
                                f"₹{_t1_p:,.0f} (+{_t1pct:.1f}%)" if _t1pct
                                else (f"₹{_t1_p:,.0f}" if _t1_p else "—"),
                            )
                        with _fa3:
                            _t2pct = ((_t2_p / _elo_e) - 1) * 100 if (_t2_p and _elo_e) else None
                            st.metric(
                                f"T2 · {_rr_t2:.1f}×" if _rr_t2 else "T2",
                                f"₹{_t2_p:,.0f} (+{_t2pct:.1f}%)" if _t2pct
                                else (f"₹{_t2_p:,.0f}" if _t2_p else "—"),
                            )
                        with _fa4:
                            _t3pct = ((_t3_p / _elo_e) - 1) * 100 if (_t3_p and _elo_e) else None
                            st.metric(
                                f"T3 · {_rr_t3:.1f}×" if _rr_t3 else "T3",
                                f"₹{_t3_p:,.0f} (+{_t3pct:.1f}%)" if _t3pct else "—",
                            )

                        if len(_c30) >= 5:
                            _sc2  = "var(--gain)" if _c30[-1] >= _c30[0] else "var(--loss)"
                            _rgb2 = "16,185,129" if _sc2 == "var(--gain)" else "244,63,94"
                            _xv2  = _c30d if len(_c30d) == len(_c30) else list(range(len(_c30)))
                            _fig2 = go.Figure(go.Scatter(
                                x=_xv2, y=_c30, mode="lines",
                                line=dict(color=_sc2, width=1.5),
                                fill="tozeroy",
                                fillcolor=f"rgba({_rgb2},0.07)",
                                hovertemplate="₹%{y:,.2f}<extra></extra>",
                            ))
                            _fig2.update_layout(
                                template="plotly_dark",
                                height=110, margin=dict(l=0, r=0, t=4, b=0),
                                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                xaxis=dict(visible=False), yaxis=dict(visible=False),
                                showlegend=False,
                            )
                            st.markdown(
                                '<p style="font-family:var(--font-mono);font-size:9.5px;'
                                'color:var(--text-muted);margin:8px 0 2px;letter-spacing:.08em">'
                                '30-DAY PRICE</p>',
                                unsafe_allow_html=True,
                            )
                            st.plotly_chart(_fig2, use_container_width=True, config={"displayModeBar": False})

                        if _why_e or _fail_e:
                            st.markdown(ai_card(_why_e, _fail_e), unsafe_allow_html=True)



# ════════════════════════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════════════════════════
# TAB 4 — ENTRY CONFIRMATION  (Sprint 3: trading console)
# ════════════════════════════════════════════════════════════════════════════════
@st.fragment
def _render_entry_tab():
    # ── Header strip ──────────────────────────────────────────────────────────
    _eh_l, _eh_r = st.columns([5, 1])
    with _eh_l:
        _last_ref = st.session_state.get("entry_last_refreshed")
        if _last_ref:
            _emins = int((datetime.datetime.now() - _last_ref).total_seconds() // 60)
            _eago  = "just now" if _emins <= 0 else f"{_emins}m ago"
            st.markdown(
                f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted)">⏱ {_eago}</span>',
                unsafe_allow_html=True,
            )
    with _eh_r:
        if st.button("🔄 Refresh", key="btn_refresh_entry", use_container_width=True):
            _load_entry.clear()
            st.session_state["entry_last_refreshed"] = datetime.datetime.now()
            st.rerun()

    try:
        with st.spinner("Loading entry data…"):
            entry_data = _load_entry() or {}
        if entry_data and not st.session_state.get("entry_last_refreshed"):
            st.session_state["entry_last_refreshed"] = datetime.datetime.now()
    except Exception:
        entry_data = {}
        st.warning("Entry confirmation data is temporarily unavailable.")

    if not entry_data:
        st.markdown(
            empty_state(
                "⏰",
                "Entry data not loaded yet",
                "Click Refresh or wait for the 9:50 AM automated report.",
            ),
            unsafe_allow_html=True,
        )
        return

    _sig       = (entry_data.get("signal") or entry_data.get("overall_signal") or "—").upper()
    _sizing    = float(entry_data.get("sizing_pct") or 0)
    _reasons   = entry_data.get("reasons") or []
    _nifty_now = entry_data.get("nifty_now") or {}
    _gen_at    = entry_data.get("generated_at", "—")
    _groups    = entry_data.get("groups") or {}
    _en_ready  = _groups.get("entry_ready") or []
    _expired   = _groups.get("expired") or []
    _wait_grp  = _groups.get("wait") or []
    _watch_grp = _groups.get("watch") or []
    _open_alrt = entry_data.get("open_alerts") or []
    _sec_ldr   = entry_data.get("sector_leaders") or []

    # ── Signal Hero ───────────────────────────────────────────────────────────
    if _sig == "GO":
        _sicon, _slabel, _sclr, _hero_cls = "✅", "GO TO MARKET", "var(--gain)", "ec-hero"
    elif _sig == "CAUTIOUS":
        _sicon, _slabel, _sclr, _hero_cls = "⚠️", "TRADE SELECTIVELY", "var(--warn)", "ec-hero ec-hero-cautious"
    else:
        _sicon, _slabel, _sclr, _hero_cls = "🔴", "STAY OUT", "var(--loss)", "ec-hero ec-hero-nogo"

    _nifty_px  = _nifty_now.get("price")
    _nifty_chg = float(_nifty_now.get("chg_from_prev_close") or 0)
    _nifty_clr = "var(--gain)" if _nifty_chg >= 0 else "var(--loss)"
    _nifty_html = (
        f'<div class="ec-sig-nifty">'
        f'<div class="ec-sig-nifty-price">Nifty '
        f'<span style="color:var(--text-primary)">{_nifty_px:,.2f}</span></div>'
        f'<div class="ec-sig-nifty-chg" style="color:{_nifty_clr}">'
        f'{"+" if _nifty_chg >= 0 else ""}{_nifty_chg:.2f}%</div></div>'
    ) if _nifty_px else ""

    _reason_pills = ""
    for _rr in _reasons:
        _rs = str(_rr)
        _kbad  = ["bear", "high vix", "danger", "stop", "no-go", "no go"]
        _kwarn = ["cautious", "warn", "risk", "below", "weak", "elevated"]
        if any(k in _rs.lower() for k in _kbad):
            _pcls = "pill-bad";  _pico = "✗"
        elif any(k in _rs.lower() for k in _kwarn):
            _pcls = "pill-warn"; _pico = "⚠"
        else:
            _pcls = "pill-ok";   _pico = "✓"
        _reason_pills += (
            f'<span class="ec-reason-pill {_pcls}">{_pico} {_rs[:50]}</span>'
        )

    _sz_fill  = min(100, int(_sizing))
    _sz_clr   = "var(--gain)" if _sizing >= 80 else ("var(--warn)" if _sizing >= 50 else "var(--loss)")
    _sz_tier  = "Full size" if _sizing >= 90 else ("Reduced" if _sizing >= 50 else "Minimal")
    _sz_html  = (
        f'<div class="ec-sizing-bar">'
        f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted);min-width:52px">SIZING</span>'
        f'<div class="sbd-bar-track" style="flex:1;max-width:200px">'
        f'<div class="sbd-bar-fill" style="width:{_sz_fill}%;background:{_sz_clr}"></div></div>'
        f'<span style="font-family:var(--font-mono);font-size:12px;color:{_sz_clr};font-weight:700">'
        f'{_sizing:.0f}% &nbsp;·&nbsp; {_sz_tier}</span></div>'
    )
    _n_ready = len(_en_ready)
    _sub_line = (
        f'{_n_ready} stock{"s" if _n_ready != 1 else ""} in entry zone'
        if _n_ready else "No stocks in entry zone yet"
    )

    # Market open/closed badge
    try:
        from nse_holidays import is_market_open as _is_mkt_open
        _mkt_open = _is_mkt_open()
    except Exception:
        _mkt_open = None
    if _mkt_open is True:
        _mkt_badge = '<span style="background:var(--gain-bg);color:var(--gain);border:1px solid var(--gain);border-radius:4px;padding:2px 8px;font-size:10px;font-weight:700;letter-spacing:.05em;font-family:var(--font-mono)">● MARKET OPEN</span>'
    elif _mkt_open is False:
        _mkt_badge = '<span style="background:var(--loss-bg);color:var(--loss);border:1px solid var(--loss);border-radius:4px;padding:2px 8px;font-size:10px;font-weight:700;letter-spacing:.05em;font-family:var(--font-mono)">● MARKET CLOSED</span>'
    else:
        _mkt_badge = ""

    st.markdown(
        f'<div class="{_hero_cls}">'
        f'<div class="ec-sig-main">'
        f'<div class="ec-sig-badge">'
        f'<span class="ec-sig-icon">{_sicon}</span>'
        f'<div><div class="ec-sig-label" style="color:{_sclr}">{_slabel} &nbsp;{_mkt_badge}</div>'
        f'<div class="ec-sig-meta">{_sub_line} &nbsp;·&nbsp; Generated {_gen_at}</div></div>'
        f'</div>'
        f'{_nifty_html}</div>'
        f'<div class="ec-reasons">{_reason_pills}</div>'
        f'{_sz_html}</div>',
        unsafe_allow_html=True,
    )

    # ── Open position alerts ──────────────────────────────────────────────────
    if _open_alrt:
        for _a in _open_alrt:
            _asym  = _a.get("symbol", "—")
            _achg  = float(_a.get("chg_pct") or 0)
            _aflag = _a.get("flag", "—")
            st.markdown(
                f'<div class="warn-card" style="margin:6px 0">⚠ <strong>{_asym}</strong>: {_aflag}'
                f' &nbsp;·&nbsp; <span style="color:{"var(--gain)" if _achg >= 0 else "var(--loss)"}">'
                f'{_achg:+.1f}% from entry</span></div>',
                unsafe_allow_html=True,
            )

    # ── Stats pills row ───────────────────────────────────────────────────────
    spacer(12)
    _sp_items = [
        (len(_en_ready),  "READY",   "var(--gain)"),
        (len(_wait_grp),  "WAIT",    "var(--warn)"),
        (len(_watch_grp), "WATCH",   "var(--accent-bright)"),
        (len(_expired),   "EXPIRED", "var(--text-muted)"),
    ]
    _sp_html = "".join(
        f'<div style="display:flex;flex-direction:column;align-items:center;gap:3px;'
        f'background:var(--bg-elevated);border:1px solid var(--border);border-radius:10px;'
        f'padding:12px 24px;">'
        f'<span style="font-family:var(--font-mono);font-size:22px;font-weight:800;color:{clr}">{cnt}</span>'
        f'<span style="font-family:var(--font-sans);font-size:9px;letter-spacing:.10em;'
        f'text-transform:uppercase;color:var(--text-muted)">{lbl}</span></div>'
        for cnt, lbl, clr in _sp_items
    )
    st.markdown(f'<div style="display:flex;gap:10px;margin-bottom:16px">{_sp_html}</div>', unsafe_allow_html=True)

    # ── Entry stock card builder ──────────────────────────────────────────────
    def _build_entry_card(o, group):
        _ec_sym  = o.get("symbol", "—")
        _ec_sc   = int(o.get("score") or 0)
        _ec_conf = float(o.get("confidence_pct") or 0)
        _ec_px   = float(o.get("current_price") or o.get("live_price") or 0)
        _ec_zlo  = float(o.get("zone_low") or o.get("entry_zone_low") or 0)
        _ec_zhi  = float(o.get("zone_high") or o.get("entry_zone_high") or _ec_zlo)
        _ec_stp  = float(o.get("stop") or 0)
        _ec_t1   = float(o.get("target_1") or 0)
        _ec_t2   = float(o.get("target_2") or 0)
        _ec_t3   = float(o.get("target_3") or 0)
        _ec_rr   = float(o.get("rr_ratio") or 0)
        _ec_rrt1 = float(o.get("rr_t1") or _ec_rr)
        _ec_rrt2 = float(o.get("rr_t2") or _ec_rr)
        _ec_adx  = float(o.get("adx") or 0)
        _ec_vol  = float(o.get("vol_ratio") or 0)
        _ec_rsi  = float(o.get("rsi") or 0)
        _ec_ret  = float(o.get("ret_1m") or 0)
        _ec_hold = o.get("expected_holding_days") or ""
        _ec_hs   = _ec_hold.split(" ")[0] if _ec_hold else "—"
        _ec_setup = o.get("setup_type") or "—"
        _ec_sector = o.get("sector") or "Other"
        _ec_name   = o.get("company_name") or ""
        _ec_risk   = o.get("risk_level") or "Medium"

        _ec_sc_col = "var(--gain)" if _ec_sc >= 80 else ("var(--warn)" if _ec_sc >= 65 else "var(--text-muted)")
        _ec_circ   = 125.7
        _ec_ring = (
            f'<svg width="44" height="44" viewBox="0 0 48 48">'
            f'<circle cx="24" cy="24" r="20" fill="none" stroke="rgba(255,255,255,0.07)" stroke-width="4"/>'
            f'<circle cx="24" cy="24" r="20" fill="none" stroke="{_ec_sc_col}" stroke-width="4"'
            f' stroke-dasharray="{_ec_circ:.1f}" stroke-dashoffset="{_ec_circ*(1-_ec_sc/100):.1f}"'
            f' stroke-linecap="round" transform="rotate(-90 24 24)"/>'
            f'<text x="24" y="28" font-family="JetBrains Mono,monospace" font-size="11"'
            f' font-weight="800" fill="var(--text-primary)" text-anchor="middle">{_ec_sc}</text>'
            f'</svg>'
        )

        _ec_status_map = {
            "ready": ("✅ IN ZONE",    "var(--gain)", "rgba(16,185,129,.15)"),
            "wait":  ("⏳ ABOVE ZONE", "var(--warn)", "rgba(245,158,11,.15)"),
            "watch": ("👁 NOT YET",    "var(--accent-bright)", "rgba(124,110,250,.15)"),
            "exp":   ("⏰ EXPIRED",    "var(--text-muted)", "rgba(107,114,128,.15)"),
        }
        _ec_stxt, _ec_sclr, _ec_sbg = _ec_status_map.get(group, _ec_status_map["watch"])
        _ec_sbadge = (
            f'<span style="font-family:var(--font-mono);font-size:10px;font-weight:700;'
            f'padding:2px 9px;border-radius:20px;background:{_ec_sbg};color:{_ec_sclr}">'
            f'{_ec_stxt}</span>'
        )

        if _ec_px and _ec_zlo:
            if _ec_zlo <= _ec_px <= _ec_zhi + 0.01:
                _ec_px_clr, _ec_px_note = "var(--gain)", "IN ZONE"
            elif _ec_px < _ec_zlo:
                _pdiff = (_ec_zlo - _ec_px) / _ec_zlo * 100
                _ec_px_clr, _ec_px_note = "var(--text-secondary)", f"{_pdiff:.1f}% below"
            else:
                _pdiff = (_ec_px - _ec_zhi) / _ec_zhi * 100
                _ec_px_clr, _ec_px_note = "var(--warn)", f"{_pdiff:.1f}% above zone"
        else:
            _ec_px_clr, _ec_px_note = "var(--text-secondary)", ""

        _ec_px_html = (
            f'<span style="font-family:var(--font-mono);font-size:13px;font-weight:700;color:{_ec_px_clr}">'
            f'&#8377;{_ec_px:,.2f}</span>'
            + (f'<span style="font-size:10px;color:var(--text-muted);margin-left:6px">{_ec_px_note}</span>'
               if _ec_px_note else "")
        ) if _ec_px else ""

        _ec_rr_clr = "var(--gain)" if _ec_rr >= 2 else "var(--warn)"
        _ec_cf_clr = "var(--gain)" if _ec_conf >= 75 else ("var(--warn)" if _ec_conf >= 55 else "var(--loss)")
        _ec_metrics = (
            f'<div class="ec-card-metrics">'
            f'<div class="ec-card-met"><span class="ec-card-met-lbl">Score</span>'
            f'<strong style="color:{_ec_sc_col}">{_ec_sc}</strong></div>'
            f'<div class="ec-card-met"><span class="ec-card-met-lbl">Conf</span>'
            f'<strong style="color:{_ec_cf_clr}">{_ec_conf:.0f}%</strong></div>'
            f'<div class="ec-card-met"><span class="ec-card-met-lbl">R:R</span>'
            f'<strong style="color:{_ec_rr_clr}">{_ec_rr:.1f}&times;</strong></div>'
            f'<div class="ec-card-met"><span class="ec-card-met-lbl">Hold</span>'
            f'<strong>{_ec_hs}</strong></div>'
            f'</div>'
        )

        def _epv(v):
            return f"&#8377;{v:,.0f}" if v else "&mdash;"

        _ec_zone_html = (
            f'<div class="ec-zone-row">'
            f'<div class="ec-zone-item"><span class="ec-zone-lbl">Stop</span>'
            f'<span class="ec-zone-val" style="color:var(--loss)">{_epv(_ec_stp)}</span></div>'
            f'<div class="ec-zone-item"><span class="ec-zone-lbl">Zone</span>'
            f'<span class="ec-zone-val" style="color:var(--accent-bright)">'
            f'{_epv(_ec_zlo)}&ndash;{f"{_ec_zhi:,.0f}" if _ec_zhi else "—"}</span></div>'
            f'<div class="ec-zone-item"><span class="ec-zone-lbl">T1 · {_ec_rrt1:.1f}&#215;</span>'
            f'<span class="ec-zone-val" style="color:var(--gain)">{_epv(_ec_t1)}</span></div>'
            f'<div class="ec-zone-item"><span class="ec-zone-lbl">T2 · {_ec_rrt2:.1f}&#215;</span>'
            f'<span class="ec-zone-val" style="color:var(--gain)">{_epv(_ec_t2)}</span></div>'
            + (f'<div class="ec-zone-item"><span class="ec-zone-lbl">T3</span>'
               f'<span class="ec-zone-val" style="color:var(--gain)">{_epv(_ec_t3)}</span></div>'
               if _ec_t3 else "")
            + f'</div>'
        )

        _ec_pills = []
        if _ec_rsi:
            _ri = "🔴" if _ec_rsi > 70 else ("🟡" if _ec_rsi > 60 else "🟢")
            _ec_pills.append(f'<span class="tc2-pill">{_ri} RSI {_ec_rsi:.0f}</span>')
        if _ec_adx:
            _ai = "🔥" if _ec_adx > 35 else ("⚡" if _ec_adx > 25 else "💤")
            _ac = "color:var(--gain)" if _ec_adx > 25 else "color:var(--text-muted)"
            _ec_pills.append(f'<span class="tc2-pill" style="{_ac}">{_ai} ADX {_ec_adx:.0f}</span>')
        if _ec_vol:
            _vi = "📈" if _ec_vol >= 2 else "📊"
            _vc = "color:var(--gain)" if _ec_vol >= 2 else "color:var(--text-secondary)"
            _ec_pills.append(f'<span class="tc2-pill" style="{_vc}">{_vi} {_ec_vol:.1f}&times;</span>')
        _ec_pills_html = (
            f'<div class="tc2-pills" style="margin-top:10px">{"".join(_ec_pills)}</div>'
            if _ec_pills else ""
        )

        _ec_border_map = {
            "ready": "border-left:3px solid #10B981",
            "wait":  "border-left:3px solid #F59E0B",
            "watch": "border-left:3px solid #9D90FF",
            "exp":   "border-left:3px solid #4A4A68",
        }
        return (
            f'<div class="ec-stock-card" style="{_ec_border_map.get(group, "")}">'
            f'<div class="ec-card-head">'
            f'<div style="flex-shrink:0">{_ec_ring}</div>'
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'
            f'<span class="ec-card-sym">{_ec_sym}</span>'
            f'{_ec_sbadge}'
            f'<span style="margin-left:auto;white-space:nowrap">{_ec_px_html}</span>'
            f'</div>'
            f'<div class="ec-card-co">{_ec_name or _ec_sector} &nbsp;·&nbsp; {_ec_setup} &nbsp;·&nbsp; {_ec_risk} Risk</div>'
            f'</div>'
            f'</div>'
            f'{_ec_metrics}'
            f'{_ec_zone_html}'
            f'{_ec_pills_html}'
            f'</div>'
        )

    # ── Entry Ready group ──────────────────────────────────────────────────────
    if _en_ready:
        st.markdown(
            f'<div class="ec-group-hdr">'
            f'<span class="ec-group-badge ec-group-badge-ready">✅ ENTRY READY</span>'
            f'<span class="ec-group-title">In Zone Right Now — Run Pre-Trade Check First</span>'
            f'<span class="ec-group-count">{len(_en_ready)} stock{"s" if len(_en_ready) != 1 else ""}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
        for _ro in _en_ready:
            st.markdown(_build_entry_card(_ro, "ready"), unsafe_allow_html=True)
            _t1e   = _ro.get("target_1"); _t2e = _ro.get("target_2"); _t3e = _ro.get("target_3")
            _zle   = _ro.get("zone_low") or _ro.get("entry_zone_low")
            _rrt1e = _ro.get("rr_t1") or _ro.get("rr_ratio")
            _rrt2e = _ro.get("rr_t2") or _ro.get("rr_ratio")
            _rrt3e = _ro.get("rr_t3")
            _risu  = _ro.get("risk_per_unit")
            _whye  = _ro.get("why_narrative") or []
            _faile = _ro.get("why_fail") or []
            with st.expander("📋 Trade Plan", expanded=False):
                _ec1, _ec2, _ec3, _ec4 = st.columns(4)
                with _ec1:
                    st.metric("Risk/Unit", f"₹{_risu:,.0f}" if _risu else "—")
                with _ec2:
                    _tp1 = ((_t1e / _zle) - 1) * 100 if (_t1e and _zle) else None
                    st.metric(f"T1 · {_rrt1e:.1f}×" if _rrt1e else "T1",
                              f"₹{_t1e:,.0f} (+{_tp1:.1f}%)" if _tp1 else (f"₹{_t1e:,.0f}" if _t1e else "—"))
                with _ec3:
                    _tp2 = ((_t2e / _zle) - 1) * 100 if (_t2e and _zle) else None
                    st.metric(f"T2 · {_rrt2e:.1f}×" if _rrt2e else "T2",
                              f"₹{_t2e:,.0f} (+{_tp2:.1f}%)" if _tp2 else (f"₹{_t2e:,.0f}" if _t2e else "—"))
                with _ec4:
                    _tp3 = ((_t3e / _zle) - 1) * 100 if (_t3e and _zle) else None
                    st.metric(f"T3 · {_rrt3e:.1f}×" if _rrt3e else "T3",
                              f"₹{_t3e:,.0f} (+{_tp3:.1f}%)" if _tp3 else "—")
                if _whye:
                    _li = "".join(f"<li>{item}</li>" for item in _whye)
                    st.markdown(
                        f'<div class="ohc-why"><div class="ohc-why-title">Why This Trade</div>'
                        f'<ul class="ohc-why-list">{_li}</ul></div>',
                        unsafe_allow_html=True,
                    )
                if _faile:
                    _fl = "".join(f"<li>{item}</li>" for item in _faile)
                    st.markdown(
                        f'<div class="ohc-why" style="border-left-color:var(--warn)">'
                        f'<div class="ohc-why-title" style="color:var(--warn)">Key Risks</div>'
                        f'<ul class="ohc-why-list ohc-fail-list">{_fl}</ul></div>',
                        unsafe_allow_html=True,
                    )

    # ── Wait group ───────────────────────────────────────────────────────────
    if _wait_grp:
        with st.expander(f"⏳ Wait — Above Zone ({len(_wait_grp)} stocks)", expanded=False):
            _wcols = st.columns(2, gap="medium")
            for _wi, _wo in enumerate(_wait_grp):
                with _wcols[_wi % 2]:
                    st.markdown(_build_entry_card(_wo, "wait"), unsafe_allow_html=True)

    # ── Watch group ──────────────────────────────────────────────────────────
    if _watch_grp:
        with st.expander(f"👁 Watch — Not Yet In Zone ({len(_watch_grp)} stocks)", expanded=False):
            _vcols = st.columns(2, gap="medium")
            for _vi, _vo in enumerate(_watch_grp):
                with _vcols[_vi % 2]:
                    st.markdown(_build_entry_card(_vo, "watch"), unsafe_allow_html=True)

    # ── Expired group ─────────────────────────────────────────────────────────
    if _expired:
        with st.expander(f"⏰ Expired — Past T1 ({len(_expired)} stocks)", expanded=False):
            _xcols = st.columns(2, gap="medium")
            for _xi, _xo in enumerate(_expired):
                with _xcols[_xi % 2]:
                    st.markdown(_build_entry_card(_xo, "exp"), unsafe_allow_html=True)

    # ── Sector leaders ────────────────────────────────────────────────────────
    if _sec_ldr:
        spacer(16)
        section("Sector Leaders")
        _sl_out = ""
        for _sli in _sec_ldr:
            if isinstance(_sli, (list, tuple)) and len(_sli) >= 2:
                _sl_sec   = _sli[0]
                _sl_cnt   = _sli[1]
                _sl_syms  = ", ".join((_sli[2] if len(_sli) > 2 else [])[:4])
                _sl_out += (
                    f'<div class="signal-row">'
                    f'<span class="signal-name">{_sl_sec}</span>'
                    f'<span class="signal-val">{_sl_cnt} setup{"s" if _sl_cnt != 1 else ""}</span>'
                    f'<span class="signal-name" style="color:var(--text-muted)">{_sl_syms}</span>'
                    f'</div>'
                )
        if _sl_out:
            st.markdown(_sl_out, unsafe_allow_html=True)


with tab_entry:
    _render_entry_tab()


# ════════════════════════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════════════════════════
# TAB 5 — PORTFOLIO  (Sprint 4: trading command center)
# ════════════════════════════════════════════════════════════════════════════════
with tab_portfolio:
    # ── Data ─────────────────────────────────────────────────────────────────
    try:
        _pf_trades = _load_portfolio() or []
    except Exception:
        _pf_trades = []
        st.warning("Portfolio data is temporarily unavailable.")

    try:
        _pf_holdings_adv = _load_holdings() or []
    except Exception:
        _pf_holdings_adv = []

    try:
        from notify import HOLDINGS_META as _HMETA
    except ImportError:
        _HMETA = {}

    # EOD refresh
    _pf_rl, _pf_rr = st.columns([9, 1])
    with _pf_rl:
        _pf_eod_stamp = st.session_state.get("eod_last_loaded")
        if _pf_eod_stamp:
            _pf_eod_ago = int((datetime.datetime.now() - _pf_eod_stamp).total_seconds() // 60)
            st.markdown(
                f'<span style="font-family:var(--font-mono);font-size:10px;'
                f'color:var(--text-muted)">EOD: '
                f'{"just now" if _pf_eod_ago <= 0 else f"{_pf_eod_ago}m ago"}</span>',
                unsafe_allow_html=True,
            )
    with _pf_rr:
        if st.button("⟳ EOD", key="btn_eod_refresh", use_container_width=True,
                     help="Reload closing prices"):
            _load_eod.clear()
            st.session_state["eod_loaded"] = True
            st.session_state["eod_last_loaded"] = datetime.datetime.now()

    _pf_eod = {}
    if st.session_state.get("eod_loaded"):
        try:
            _pf_eod = _load_eod() or {}
        except Exception:
            st.warning("EOD data is temporarily unavailable.")

    # Live price supplement — exit_signals fetches intraday prices (2-min cache)
    try:
        _pf_live_prices = _load_live_prices()
    except Exception:
        _pf_live_prices = {}

    _pf_eod_pos    = _pf_eod.get("positions") or []
    # "Today MTM" headline = true day's mark-to-market (close vs previous close;
    # close vs entry for positions opened today), not lifetime unrealised P&L.
    _pf_total_mtm  = float(_pf_eod.get("total_day_mtm", _pf_eod.get("total_mtm")) or 0)
    _pf_mtm_lookup = {p.get("symbol", ""): p for p in _pf_eod_pos}

    _pf_h_dep     = sum(m.get("allocated", 0) for m in _HMETA.values())
    _pf_j_dep     = sum((t.get("entry_price") or 0) * (t.get("shares") or 0)
                        for t in _pf_trades)
    _pf_total_dep = _pf_h_dep + _pf_j_dep
    _pf_cash      = CAPITAL - _pf_total_dep
    _pf_dep_pct   = int(_pf_total_dep / CAPITAL * 100) if CAPITAL else 0
    _pf_cash_pct  = 100 - _pf_dep_pct
    _pf_ha_lookup = {h.get("symbol", ""): h for h in _pf_holdings_adv}

    # All-time stats for hero
    try:
        _pf_stats, _pf_all_trades = _load_stats()
    except Exception:
        _pf_stats, _pf_all_trades = {}, []
    _pf_wr      = _pf_stats.get("win_rate_pct") or _pf_stats.get("win_rate", 0)
    _pf_tot_pnl = _pf_stats.get("total_pnl", 0)
    _pf_avg_r   = _pf_stats.get("avg_r")
    _pf_tot_tr  = _pf_stats.get("total_trades", 0)

    _pf_mtm_color = "var(--gain)" if _pf_total_mtm >= 0 else "var(--loss)"
    _pf_mtm_sign  = "+" if _pf_total_mtm >= 0 else ""
    _pf_pnl_color = "var(--gain)" if _pf_tot_pnl >= 0 else "var(--loss)"
    _pf_heat_variant = ("gain" if _pf_dep_pct < 60
                        else "warn" if _pf_dep_pct < 80 else "loss")
    _pf_heat_label   = {"gain": "COOL", "warn": "WARM", "loss": "HOT"}[_pf_heat_variant]

    # ── HERO ─────────────────────────────────────────────────────────────────
    _pf_mtm_html = (
        f'<span style="color:{_pf_mtm_color}">'
        f'{_pf_mtm_sign}&#8377;{_pf_total_mtm:,.0f}</span>'
        if _pf_eod else "—"
    )
    _pf_mtm_sub = (
        f"{_pf_total_mtm/CAPITAL*100:+.2f}% of capital" if _pf_eod and CAPITAL
        else "click ⟳ EOD to load"
    )
    _pf_ret_html = (
        f'<span style="color:{_pf_pnl_color}">'
        f'{"+" if _pf_tot_pnl >= 0 else ""}&#8377;{_pf_tot_pnl:,.0f}</span>'
        if _pf_tot_pnl else
        '<span style="color:var(--text-muted)">&#8212;</span>'
    )

    _hero_cells = [
        {"label": "Today MTM",     "value": _pf_mtm_html,
         "sub": _pf_mtm_sub},
        {"label": "Total Return",  "value": _pf_ret_html,
         "sub": f"{_pf_wr:.1f}% win rate · {_pf_tot_tr} trades"},
        {"label": "Deployed",
         "value": f'<span style="color:var(--warn)">&#8377;{_pf_total_dep:,.0f}</span>',
         "sub": f"{_pf_dep_pct}% of &#8377;{CAPITAL:,}"},
        {"label": "Cash",
         "value": f'<span style="color:var(--gain)">&#8377;{_pf_cash:,.0f}</span>',
         "sub": f"{_pf_cash_pct}% free"},
        {"label": "Positions",
         "value": f"{len(_pf_trades)} / {MAX_POSITIONS}",
         "sub": f"{len(_HMETA)} holdings"},
        {"label": "Heat",
         "value": f'<span style="color:var(--{_pf_heat_variant})">{_pf_heat_label}</span>',
         "sub": f"{_pf_dep_pct}% deployed"},
    ]
    if _pf_avg_r is not None:
        _hero_cells.insert(2, {"label": "Avg R", "value": f"{_pf_avg_r:.2f}R", "sub": "realized"})

    st.markdown(glass_panel(
        '<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        'color:var(--text-muted);font-family:var(--font-mono);margin-bottom:12px;'
        'font-weight:600">&#9679; Portfolio Command Center</div>'
        + kpi_strip(_hero_cells),
        glow_color=("rgba(0,212,170,.10)" if _pf_total_mtm >= 0
                    else "rgba(255,71,87,.10)"),
    ), unsafe_allow_html=True)

    spacer(12)

    # ── Three-column layout: positions | analytics | AI coach ─────────────
    _pf_left, _pf_mid, _pf_right = st.columns([5, 3, 3], gap="large")

    # ══════════════════════════════════════════════════════════════════════
    # LEFT — Open Positions (journal trades)
    # ══════════════════════════════════════════════════════════════════════
    with _pf_left:
        st.markdown(
            section_header("Open Positions",
                           count=f"{len(_pf_trades)} / {MAX_POSITIONS}"),
            unsafe_allow_html=True,
        )

        if not _pf_trades:
            st.markdown(skeleton_card(3), unsafe_allow_html=True)
            st.markdown(
                empty_state("📭", "No open positions",
                            "Deploy capital when the regime is bullish.", ""),
                unsafe_allow_html=True,
            )
        else:
            for _pt in _pf_trades:
                _pt_sym    = _pt.get("symbol", "—")
                _pt_entry  = float(_pt.get("entry_price") or 0)
                _pt_stop   = float(_pt.get("stop_loss")  or 0)
                _pt_t1     = float(_pt.get("target_1")   or 0)
                _pt_t2     = float(_pt.get("target_2")   or 0)
                _pt_qty    = int(_pt.get("shares") or 0)
                _pt_risk   = float(_pt.get("risk_taken") or 0)
                _pt_score  = int(_pt.get("score") or 50)
                _pt_setup  = _pt.get("setup_type") or _pt.get("pattern_name") or ""
                _pt_sector = _pt.get("sector") or ""
                _pt_date   = _pt.get("entry_date", "")

                try:
                    _pt_days = (datetime.datetime.now() -
                                datetime.datetime.strptime(str(_pt_date)[:10], "%Y-%m-%d")).days
                except Exception:
                    _pt_days = 0

                _eod_pos   = _pf_mtm_lookup.get(_pt_sym, {})
                _eod_close = float(_eod_pos.get("close") or 0)
                _live_px   = _pf_live_prices.get(_pt_sym)
                # Prefer live price (2-min TTL) over EOD close when available
                if _live_px:
                    _pt_cmp   = float(_live_px)
                    _pt_mtm   = (_pt_cmp - _pt_entry) * _pt_qty if _pt_entry and _pt_qty else 0.0
                    _pt_mtm_p = (_pt_cmp - _pt_entry) / _pt_entry * 100 if _pt_entry else 0.0
                else:
                    _pt_cmp   = _eod_close
                    _pt_mtm   = float(_eod_pos.get("mtm_pnl") or 0)
                    _pt_mtm_p = float(_eod_pos.get("mtm_pct") or 0)
                _pt_near_s = _eod_pos.get("near_stop", False)
                _pt_near_t = _eod_pos.get("near_target", False)

                # Status
                if _pt_near_s:
                    _pt_status = "AT RISK"
                elif _pt_near_t:
                    _pt_status = "NEAR T1"
                elif _pt_cmp:
                    _pt_status = "ACTIVE"
                else:
                    _pt_status = "PENDING"

                # Border
                _pt_border = ("var(--loss)" if _pt_near_s else
                              "var(--gain)" if _pt_near_t else "var(--border-accent)")

                # Holdings advisor: thesis & rotation
                _ha      = _pf_ha_lookup.get(_pt_sym, {})
                _thesis  = _ha.get("reason", "") or _pt.get("holding_notes", "") or ""
                _ha_act  = _ha.get("action", "HOLD")
                # Parse thesis action from holding_notes if ha not available
                if not _ha.get("action") and _pt.get("holding_notes"):
                    _hn = _pt.get("holding_notes", "")
                    if "EXIT" in _hn:     _ha_act = "EXIT"
                    elif "WATCH" in _hn:  _ha_act = "WATCH"
                    elif "REDUCE" in _hn: _ha_act = "REDUCE"
                _rot_score = {"EXIT": 80, "REDUCE": 60, "WATCH": 40,
                              "HOLD": 10}.get(_ha_act.upper(), 10)

                st.markdown(
                    position_card(
                        symbol=_pt_sym,
                        score=_pt_score,
                        entry=_pt_entry,
                        cmp=_pt_cmp,
                        stop=_pt_stop,
                        t1=_pt_t1,
                        t2=_pt_t2,
                        qty=_pt_qty,
                        days_held=_pt_days,
                        pnl=_pt_mtm,
                        pnl_pct=_pt_mtm_p,
                        sector=_pt_sector,
                        setup=_pt_setup,
                        status_text=_pt_status,
                        ai_thesis=_thesis,
                        rotation_score=_rot_score,
                        exit_rec=_ha_act,
                        border_color=_pt_border,
                    ),
                    unsafe_allow_html=True,
                )

        spacer(16)

        # ── Long-term Holdings ────────────────────────────────────────────
        st.markdown(
            section_header("Long-term Holdings", count=f"{len(_HMETA)}"),
            unsafe_allow_html=True,
        )

        if not _HMETA:
            st.markdown(
                empty_state("🏦", "No holdings tracked",
                            "Add positions to notify.HOLDINGS_META.", ""),
                unsafe_allow_html=True,
            )
        else:
            _h_cols = st.columns(2, gap="small")
            for _hi, (_hsym, _hmeta) in enumerate(_HMETA.items()):
                _hshares = _hmeta.get("shares", 0)
                _hentry  = _hmeta.get("entry_price", 0.0)
                _ha2     = _pf_ha_lookup.get(_hsym, {})
                _hprice  = float(_ha2.get("price") or 0)
                _haction = _ha2.get("action", "HOLD")
                _hreason = _ha2.get("reason", "")
                _hpnl    = (_hprice - _hentry) * _hshares if _hprice else 0
                _hpnl_p  = (_hprice / _hentry - 1) * 100 if (_hprice and _hentry) else 0
                with _h_cols[_hi % 2]:
                    st.markdown(
                        holdings_card(
                            symbol=_hsym, shares=_hshares,
                            entry_price=_hentry, current_price=_hprice,
                            pnl=_hpnl, pnl_pct=_hpnl_p,
                            action=_haction, reason=_hreason,
                        ),
                        unsafe_allow_html=True,
                    )

    # ══════════════════════════════════════════════════════════════════════
    # MIDDLE — Analytics
    # ══════════════════════════════════════════════════════════════════════
    with _pf_mid:

        # ── Capital Allocation ────────────────────────────────────────────
        st.markdown(section_header("Capital Allocation"), unsafe_allow_html=True)
        _cap_allocs = {}
        for _csym, _cmeta in _HMETA.items():
            _cap_allocs[_csym] = _cmeta.get("allocated", 0)
        for _jt in _pf_trades:
            _jsym = _jt.get("symbol", "—")
            _cap_allocs[_jsym] = (_jt.get("entry_price") or 0) * (_jt.get("shares") or 0)
        _cap_allocs["CASH"] = max(_pf_cash, 0)
        st.markdown(sector_bars(_cap_allocs), unsafe_allow_html=True)

        spacer(12)

        # ── Risk Gauge ────────────────────────────────────────────────────
        st.markdown(section_header("Risk Deployment"), unsafe_allow_html=True)
        _risk_dep  = sum(t.get("risk_taken", 0) or 0 for t in _pf_trades)
        _risk_max  = MAX_POSITIONS * 3000
        _risk_fill = min(100, int(_risk_dep / _risk_max * 100)) if _risk_max else 0

        _rg_col1, _rg_col2 = st.columns([1, 1])
        with _rg_col1:
            st.markdown(risk_gauge(_risk_fill, "Risk"), unsafe_allow_html=True)
        with _rg_col2:
            st.markdown(risk_gauge(_pf_dep_pct, "Capital"), unsafe_allow_html=True)

        st.markdown(
            f'<div style="display:flex;justify-content:space-between;'
            f'font-size:10px;color:var(--text-muted);font-family:var(--font-mono);'
            f'margin-top:4px">'
            f'<span>&#8377;{_risk_dep:,.0f} / &#8377;{_risk_max:,.0f}</span>'
            f'<span>{len(_pf_trades)} positions</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

        spacer(12)

        # ── Sector Exposure ───────────────────────────────────────────────
        st.markdown(section_header("Sector Exposure"), unsafe_allow_html=True)
        _sec_map: dict = {}
        for _st2 in _pf_trades:
            _s = _st2.get("sector") or "Other"
            _v = (_st2.get("entry_price") or 0) * (_st2.get("shares") or 0)
            _sec_map[_s] = _sec_map.get(_s, 0) + _v
        if _sec_map:
            st.markdown(sector_bars(_sec_map), unsafe_allow_html=True)
        else:
            st.markdown(
                '<p style="font-size:11px;color:var(--text-muted)">No open trades.</p>',
                unsafe_allow_html=True,
            )

        spacer(12)

        # ── Top Winners / Losers (all-time) ───────────────────────────────
        _closed = [t for t in (_pf_all_trades or [])
                   if t.get("pnl_pct") is not None and t.get("status") == "CLOSED"]
        if _closed:
            _winners = sorted([t for t in _closed if (t.get("pnl_pct") or 0) > 0],
                              key=lambda x: x.get("pnl_pct", 0), reverse=True)[:5]
            _losers  = sorted([t for t in _closed if (t.get("pnl_pct") or 0) < 0],
                              key=lambda x: x.get("pnl_pct", 0))[:5]

            if _winners:
                st.markdown(section_header("Top Winners"), unsafe_allow_html=True)
                for _w in _winners:
                    signal_row(_w.get("symbol", "—"),
                               f'+{_w["pnl_pct"]:.1f}%', "c-green")

            if _losers:
                spacer(8)
                st.markdown(section_header("Top Losers"), unsafe_allow_html=True)
                for _l in _losers:
                    signal_row(_l.get("symbol", "—"),
                               f'{_l["pnl_pct"]:.1f}%', "c-red")

        spacer(12)

        # ── Market Movers (if EOD loaded) ─────────────────────────────────
        if _pf_eod:
            _nifty_eod = _pf_eod.get("nifty") or {}
            if _nifty_eod.get("close"):
                st.markdown(section_header("Market Close"), unsafe_allow_html=True)
                _nchg = _nifty_eod.get("day_chg") or 0
                st.markdown(
                    alert_row("Nifty 50",
                              f'{_nifty_eod["close"]:,.0f} ({_nchg:+.2f}%)',
                              "gain" if _nchg >= 0 else "loss"),
                    unsafe_allow_html=True,
                )
                _vix_eod = _pf_eod.get("vix")
                if _vix_eod:
                    st.markdown(
                        alert_row("India VIX", f"{_vix_eod:.1f}",
                                  "loss" if _vix_eod > 18 else
                                  "warn" if _vix_eod > 14 else "gain"),
                        unsafe_allow_html=True,
                    )

            _top_g = _pf_eod.get("top_gainers") or []
            _top_l = _pf_eod.get("top_losers") or []
            if _top_g or _top_l:
                spacer(8)
                st.markdown(section_header("Watchlist Movers"), unsafe_allow_html=True)
                for _mg in (_top_g or [])[:4]:
                    signal_row(_mg.get("symbol", "—"),
                               f'{(_mg.get("day_chg") or 0):+.2f}%', "c-green")
                for _ml in (_top_l or [])[:4]:
                    signal_row(_ml.get("symbol", "—"),
                               f'{(_ml.get("day_chg") or 0):+.2f}%', "c-red")

    # ══════════════════════════════════════════════════════════════════════
    # RIGHT — AI Coach
    # ══════════════════════════════════════════════════════════════════════
    with _pf_right:
        st.markdown(section_header("AI Coach"), unsafe_allow_html=True)

        # Derive coach insights from open trades + holdings data
        _coach_insights = []

        if _pf_trades:
            # Strongest position (highest score)
            _strongest = max(_pf_trades, key=lambda t: t.get("score") or 0)
            _st_score  = _strongest.get("score") or 0
            _st_sector = _strongest.get("sector") or ""
            _st_setup  = _strongest.get("setup_type") or _strongest.get("setup") or ""
            _st_detail_parts = [f"Score {_st_score}"]
            if _st_sector:
                _st_detail_parts.append(_st_sector)
            if _st_setup:
                _st_detail_parts.append(_st_setup)
            _coach_insights.append(coach_card(
                icon="⭐",
                title="Strongest Position",
                symbol=_strongest.get("symbol", "—"),
                detail=" · ".join(_st_detail_parts),
                action="Consider scaling in on pullback",
                variant="gain",
            ))

            # Weakest position (lowest score) — only if different from strongest
            _weakest = min(_pf_trades, key=lambda t: t.get("score") or 100)
            if len(_pf_trades) == 1 or _weakest.get("symbol") != _strongest.get("symbol"):
                _wk_score = _weakest.get("score") or 0
                _coach_insights.append(coach_card(
                    icon="⚠️",
                    title="Weakest Position",
                    symbol=_weakest.get("symbol", "—"),
                    detail=f"Score {_wk_score} · Review stop placement",
                    action="Tighten stop or reduce size",
                    variant="warn",
                ))

            # Rotation candidate (holdings advisor EXIT/REDUCE)
            _rot_cands = [t for t in _pf_trades
                          if _pf_ha_lookup.get(t.get("symbol",""), {}).get("action")
                          in ("EXIT", "REDUCE")]
            if _rot_cands:
                _rc = _rot_cands[0]
                _rc_ha = _pf_ha_lookup.get(_rc.get("symbol",""), {})
                _coach_insights.append(coach_card(
                    icon="🔄",
                    title="Rotation Candidate",
                    symbol=_rc.get("symbol", "—"),
                    detail=_rc_ha.get("reason", "Score has deteriorated")[:80],
                    action=f'Advisor: {_rc_ha.get("action","EXIT")}',
                    variant="loss",
                ))

            # Upcoming exits (positions held > 15 days)
            _aging = [t for t in _pf_trades
                      if (datetime.datetime.now() -
                          datetime.datetime.strptime(
                              str(t.get("entry_date","2026-01-01"))[:10], "%Y-%m-%d"
                          )).days >= 15]
            if _aging:
                _ag = _aging[0]
                try:
                    _ag_days = (datetime.datetime.now() -
                                datetime.datetime.strptime(
                                    str(_ag.get("entry_date",""))[:10], "%Y-%m-%d")).days
                except Exception:
                    _ag_days = 15
                _coach_insights.append(coach_card(
                    icon="⏳",
                    title="Upcoming Time Exit",
                    symbol=_ag.get("symbol", "—"),
                    detail=f'{_ag_days} days held — approaching 20-bar time stop',
                    action="Plan exit or extend thesis",
                    variant="warn",
                ))

        # Capital suggestions
        _free_slots = MAX_POSITIONS - len(_pf_trades)
        if _free_slots > 0 and _pf_dep_pct < 70:
            _coach_insights.append(coach_card(
                icon="💡",
                title="Capital Suggestion",
                symbol=f"{_free_slots} slots free",
                detail=f"&#8377;{_pf_cash:,.0f} available · {_pf_cash_pct}% undeployed",
                action="Screen for ENTRY_READY setups",
                variant="info",
            ))
        elif _pf_dep_pct >= 80:
            _coach_insights.append(coach_card(
                icon="🛑",
                title="Capital Warning",
                symbol="Portfolio HOT",
                detail=f"{_pf_dep_pct}% deployed — near maximum exposure",
                action="No new positions until a trade closes",
                variant="loss",
            ))

        # Sector concentration warning
        _trade_sectors: dict = {}
        for _trd in _pf_trades:
            _ts = _trd.get("sector") or "Other"
            _trade_sectors[_ts] = _trade_sectors.get(_ts, 0) + 1
        _over_conc = [(s, c) for s, c in _trade_sectors.items() if c >= 2]
        for _oc_s, _oc_c in _over_conc[:1]:
            _coach_insights.append(coach_card(
                icon="📊",
                title="Sector Warning",
                symbol=_oc_s,
                detail=f"{_oc_c} positions in same sector — concentration risk",
                action="Avoid adding more in this sector",
                variant="warn",
            ))

        if not _coach_insights:
            st.markdown(
                empty_state("🤖", "AI Coach",
                            "Open positions to receive coaching insights.", ""),
                unsafe_allow_html=True,
            )
        else:
            for _ci in _coach_insights:
                st.markdown(_ci, unsafe_allow_html=True)

        spacer(12)

        # ── Tomorrow's Actions ────────────────────────────────────────────
        st.markdown(section_header("Tomorrow's Actions"), unsafe_allow_html=True)
        _any_actions = False
        for _ap in _pf_eod_pos:
            if _ap.get("near_stop"):
                warn_card(f'&#9888; <b>{_ap.get("symbol","—")}</b>: Near stop — watch for exit')
                _any_actions = True
            elif _ap.get("near_target"):
                warn_card(
                    f'&#9733; <b>{_ap.get("symbol","—")}</b>: Near T1 — consider partial exit',
                    style="border-color:rgba(0,212,170,.3);",
                )
                _any_actions = True
        if not _any_actions:
            if _pf_eod:
                st.markdown(
                    '<p style="font-size:11px;color:var(--text-muted);">'
                    'No urgent actions — hold positions.</p>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<p style="font-size:11px;color:var(--text-muted);">'
                    'Load EOD data for action alerts.</p>',
                    unsafe_allow_html=True,
                )

        spacer(12)

        # ── All-time Stats strip ──────────────────────────────────────────
        if _pf_stats:
            st.markdown(section_header("All-Time Stats"), unsafe_allow_html=True)
            _pf_pnl_clr = "var(--gain)" if _pf_tot_pnl >= 0 else "var(--loss)"
            st.markdown(kpi_strip([
                {"label": "Trades",    "value": str(_pf_tot_tr)},
                {"label": "Win Rate",  "value": f"{_pf_wr:.1f}%"},
                {"label": "P&L",
                 "value": f'<span style="color:{_pf_pnl_clr}">&#8377;{_pf_tot_pnl:+,.0f}</span>'},
                *([{"label": "Avg R", "value": f"{_pf_avg_r:.2f}R"}]
                  if _pf_avg_r is not None else []),
            ]), unsafe_allow_html=True)


# TAB 6 — JOURNAL
# ════════════════════════════════════════════════════════════════════════════════
with tab_journal:
    try:
        _pf_trades = _load_portfolio() or []
    except Exception as _jpe:
        _pf_trades = []
    try:
        _pf_holdings_adv = _load_holdings() or []
    except Exception:
        _pf_holdings_adv = []

    _broker_import_result = st.session_state.get("broker_import_result") or {}
    with st.expander("📥 Import Real Broker Trades", expanded=False):
        if _broker_import_result:
            st.success(
                "{0} trades imported, {1} skipped".format(
                    _broker_import_result.get("imported", 0),
                    _broker_import_result.get("skipped", 0),
                )
            )
            for _err in (_broker_import_result.get("errors") or [])[:10]:
                st.warning(_err)

        uploaded = st.file_uploader(
            "Upload broker tradebook CSV",
            type=["csv"],
            key="broker_csv_upload",
        )

        if uploaded is not None:
            try:
                from broker_import import (
                    detect_broker, parse_trades, match_trades, import_to_journal,
                    get_parse_errors, get_match_errors,
                )

                uploaded.seek(0)
                _broker_df = pd.read_csv(uploaded)
                _broker_detected = detect_broker(_broker_df)
                _broker_trades = parse_trades(_broker_df)
                _broker_matched = match_trades(_broker_trades)

                st.markdown(
                    alert_row(
                        "Detected Broker",
                        (_broker_detected or "generic").replace("_", " ").upper(),
                        "info",
                    ),
                    unsafe_allow_html=True,
                )

                _parse_errors = get_parse_errors()
                _match_errors = get_match_errors()
                if _parse_errors:
                    st.warning(
                        "{0} CSV rows were skipped during parsing.".format(len(_parse_errors))
                    )
                if _match_errors:
                    st.warning(
                        "{0} unmatched SELL rows were skipped during FIFO matching.".format(len(_match_errors))
                    )

                if _broker_trades:
                    st.markdown(section_header("Parsed Rows Preview", count=min(len(_broker_trades), 10)), unsafe_allow_html=True)
                    _parsed_preview = pd.DataFrame(_broker_trades[:10]).rename(columns={
                        "symbol": "Symbol",
                        "trade_date": "Trade Date",
                        "trade_type": "Type",
                        "quantity": "Qty",
                        "price": "Price",
                        "exchange": "Exchange",
                        "broker": "Broker",
                        "raw_row": "CSV Row",
                    })
                    st.dataframe(_parsed_preview, use_container_width=True, hide_index=True)
                else:
                    st.info("No valid trade rows were parsed from this CSV.")

                if _broker_matched:
                    st.markdown(section_header("Matched Trades", count=len(_broker_matched)), unsafe_allow_html=True)
                    _matched_df = pd.DataFrame(_broker_matched).rename(columns={
                        "symbol": "Symbol",
                        "entry_date": "Entry Date",
                        "entry_price": "Entry Price",
                        "exit_date": "Exit Date",
                        "exit_price": "Exit Price",
                        "shares": "Shares",
                        "pnl": "P&L",
                        "pnl_pct": "P&L%",
                        "status": "Status",
                        "broker": "Broker",
                    })
                    st.dataframe(_matched_df, use_container_width=True, hide_index=True)

                    if st.button("Import Real Trades", key="btn_import_broker_trades", type="primary", use_container_width=True):
                        _import_result = import_to_journal(_broker_matched)
                        st.session_state["broker_import_result"] = _import_result
                        _load_stats.clear()
                        _load_portfolio.clear()
                        _load_real_trades.clear()
                        _load_eod.clear()
                        st.rerun()
                elif _broker_trades:
                    st.info("No BUY/SELL pairs were available to import yet.")
            except ValueError as _broker_err:
                st.error(str(_broker_err))
            except Exception as _broker_err:
                st.error("Broker CSV preview failed: {0}".format(_broker_err))

    try:
        _real_trades = _load_real_trades() or []
    except Exception:
        _real_trades = []
        st.warning("Real trades are temporarily unavailable.")

    st.markdown(section_header("Real Trades", count=len(_real_trades)), unsafe_allow_html=True)
    if _real_trades:
        _real_closed = [
            _rt for _rt in _real_trades
            if _rt.get("status") == "CLOSED" and _rt.get("pnl") is not None
        ]
        _real_wins = [
            _rt for _rt in _real_closed
            if float(_rt.get("pnl") or 0) > 0
        ]
        _real_total_pnl = round(sum(float(_rt.get("pnl") or 0) for _rt in _real_closed), 2)
        _real_win_rate = (len(_real_wins) / len(_real_closed) * 100) if _real_closed else None
        _real_pnl_color = "var(--gain)" if _real_total_pnl >= 0 else "var(--loss)"

        st.markdown(kpi_strip([
            ("Total Trades", str(len(_real_trades)), "Imported broker trades"),
            ("Win Rate", "{0:.1f}%".format(_real_win_rate) if _real_win_rate is not None else "—", "Closed trades only"),
            ("Total P&L", '<span style="color:{0}">{1}</span>'.format(_real_pnl_color, _fmt_real_trade_money(_real_total_pnl, signed=True)), "Closed trades only"),
        ]), unsafe_allow_html=True)
        spacer(8)
        st.markdown(_real_trades_table_html(_real_trades), unsafe_allow_html=True)
    else:
        st.info("No real trades imported yet. Upload your broker CSV above.")

    spacer(12)

    _pf_rl, _pf_rr = st.columns([9, 1])
    with _pf_rl:
        _pf_eod_stamp = st.session_state.get("eod_last_loaded")
        if _pf_eod_stamp:
            _pf_eod_ago = int((datetime.datetime.now() - _pf_eod_stamp).total_seconds() // 60)
            st.markdown(
                f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted)">'
                f'EOD data: {"just now" if _pf_eod_ago <= 0 else f"{_pf_eod_ago}m ago"}</span>',
                unsafe_allow_html=True,
            )
    with _pf_rr:
        if st.button("🔄 EOD", key="btn_eod_refresh_jnl", use_container_width=True,
                     help="Reload closing prices"):
            _load_eod.clear()
            st.session_state["journal_eod_loaded"] = True
            st.session_state["eod_last_loaded"] = datetime.datetime.now()

    _pf_eod = {}
    if st.session_state.get("journal_eod_loaded"):
        try:
            _pf_eod = _load_eod() or {}
        except Exception:
            st.warning("EOD data is temporarily unavailable.")

    try:
        _pf_live_prices = _load_live_prices()
    except Exception:
        _pf_live_prices = {}

    _pf_eod_pos    = _pf_eod.get("positions") or []
    # "Today MTM" headline = true day's mark-to-market (close vs previous close;
    # close vs entry for positions opened today), not lifetime unrealised P&L.
    _pf_total_mtm  = float(_pf_eod.get("total_day_mtm", _pf_eod.get("total_mtm")) or 0)
    _pf_mtm_lookup = {p.get("symbol", ""): p for p in _pf_eod_pos}

    try:
        from notify import HOLDINGS_META as _HMETA
    except ImportError:
        _HMETA = {}

    _pf_h_dep     = sum(m.get("allocated", 0) for m in _HMETA.values())
    _pf_j_dep     = sum((t.get("entry_price", 0) or 0) * (t.get("shares", 0) or 0)
                        for t in _pf_trades)
    _pf_total_dep = _pf_h_dep + _pf_j_dep
    _pf_cash      = CAPITAL - _pf_total_dep
    _pf_dep_pct   = (_pf_total_dep / CAPITAL * 100) if CAPITAL else 0
    _pf_cash_pct  = 100 - _pf_dep_pct
    _pf_slots_used = len(_pf_trades)
    _pf_ha_lookup  = {h.get("symbol", ""): h for h in _pf_holdings_adv}

    _pf_heat_label = ("COOL" if _pf_dep_pct < 60
                      else ("WARM" if _pf_dep_pct < 80 else "HOT"))
    _pf_heat_variant = ("gain" if _pf_heat_label == "COOL"
                        else ("warn" if _pf_heat_label == "WARM" else "loss"))

    # ── Hero strip ────────────────────────────────────────────────────────────
    _pf_mtm_sign   = "+" if _pf_total_mtm >= 0 else ""
    _pf_mtm_color  = "var(--gain)" if _pf_total_mtm >= 0 else "var(--loss)"
    _pf_mtm_val    = (
        f'<span style="color:{_pf_mtm_color}">'
        f'{_pf_mtm_sign}&#8377;{_pf_total_mtm:,.0f}</span>'
        if _pf_eod else
        '<span style="color:var(--text-muted)">— load EOD</span>'
    )
    _pf_mtm_sub = (
        f'{_pf_total_mtm / CAPITAL * 100:+.2f}% of capital'
        if (_pf_eod and CAPITAL) else ""
    )

    _pf_hero_html = kpi_strip([
        ("Today MTM",  _pf_mtm_val,    _pf_mtm_sub),
        ("Deployed",   f"&#8377;{_pf_total_dep:,.0f}", f"{_pf_dep_pct:.0f}% of capital"),
        ("Cash",       f'<span style="color:var(--gain)">&#8377;{_pf_cash:,.0f}</span>',
                       f"{_pf_cash_pct:.0f}% free"),
        ("Positions",  f"{_pf_slots_used} / {MAX_POSITIONS}", f"{len(_HMETA)} holdings"),
        ("Heat",
         f'<span style="color:var(--{_pf_heat_variant})">{_pf_heat_label}</span>',
         f"{_pf_dep_pct:.0f}% deployed"),
    ])
    st.markdown(glass_panel(
        f'<div style="font-size:10px;letter-spacing:.08em;text-transform:uppercase;'
        f'color:var(--text-muted);font-family:var(--font-mono);margin-bottom:12px;">'
        f'Portfolio Command Center</div>'
        + _pf_hero_html,
        glow_color="rgba(0,212,170,0.10)" if _pf_total_mtm >= 0 else "rgba(255,71,87,0.10)",
    ), unsafe_allow_html=True)

    spacer(8)

    # ── Main two-column layout ────────────────────────────────────────────────
    _pf_l, _pf_r = st.columns([8, 4], gap="large")

    with _pf_l:
        # ── Journal Positions ─────────────────────────────────────────────────
        st.markdown(
            section_header("Journal Positions",
                           count=f"{_pf_slots_used} / {MAX_POSITIONS}"),
            unsafe_allow_html=True,
        )

        if not _pf_trades:
            st.markdown(
                empty_state("📭", "No open journal trades",
                            "Deploy capital when the regime is bullish.",
                            ""),
                unsafe_allow_html=True,
            )
        else:
            for _pt in _pf_trades:
                _pt_sym   = _pt.get("symbol", "—")
                _pt_entry = float(_pt.get("entry_price") or 0)
                _pt_stop  = float(_pt.get("stop_loss") or 0)
                _pt_t1    = float(_pt.get("target_1") or 0)
                _pt_t2    = float(_pt.get("target_2") or 0) or None
                _pt_qty   = int(_pt.get("shares") or 0)
                _pt_risk  = float(_pt.get("risk_taken") or 0)
                _pt_setup = _pt.get("setup_type") or _pt.get("pattern_name") or "—"
                _pt_date  = _pt.get("entry_date", "—")
                _pt_id    = _pt.get("id", "—")
                _pt_pos_val = _pt_entry * _pt_qty

                # Days held
                try:
                    _pt_dt   = datetime.datetime.strptime(str(_pt_date)[:10], "%Y-%m-%d")
                    _pt_days = (datetime.datetime.now() - _pt_dt).days
                    _pt_days_s = f"{_pt_days}d held"
                except Exception:
                    _pt_days_s = "—"

                # EOD enrichment
                _eod_pos   = _pf_mtm_lookup.get(_pt_sym, {})
                _eod_close = float(_eod_pos.get("close") or 0)
                _live_px   = _pf_live_prices.get(_pt_sym)
                if _live_px:
                    _pt_close = float(_live_px)
                    _pt_mtm   = (_pt_close - _pt_entry) * _pt_qty if _pt_entry and _pt_qty else 0.0
                    _pt_mtm_p = (_pt_close - _pt_entry) / _pt_entry * 100 if _pt_entry else 0.0
                else:
                    _pt_close = _eod_close
                    _pt_mtm   = float(_eod_pos.get("mtm_pnl") or 0)
                    _pt_mtm_p = float(_eod_pos.get("mtm_pct") or 0)
                _pt_near_s = _eod_pos.get("near_stop", False)
                _pt_near_t = _eod_pos.get("near_target", False)
                _pt_pct_s  = _eod_pos.get("pct_to_stop")
                _pt_pct_t  = _eod_pos.get("pct_to_target1") or _eod_pos.get("pct_to_t1")

                # Status badge
                if _pt_near_s:
                    _pt_status = "⚠ AT RISK"
                elif _pt_near_t:
                    _pt_status = "★ NEAR T1"
                elif not _pt_close:
                    _pt_status = "⏳ PENDING"
                else:
                    _pt_status = "✓ ACTIVE"

                _pt_status_html = status_badge(_pt_status)

                # Score ring (risk used as proxy)
                _pt_risk_pct = int(min(100, (_pt_risk / 3000 * 100))) if _pt_risk else 50
                _pt_ring_html = score_ring(_pt_risk_pct, size=44, label="RISK")

                # Metrics grid
                _pt_mtm_clr2  = "var(--gain)" if _pt_mtm >= 0 else "var(--loss)"
                _pt_pct_s_str = f"{_pt_pct_s:.1f}%" if _pt_pct_s is not None else "—"
                _pt_pct_t_str = f"{_pt_pct_t:.1f}%" if _pt_pct_t is not None else "—"

                if _pt_close:
                    _metrics_html = (
                        f'<div class="pf-pos-metrics">'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">MTM P&amp;L</span>'
                        f'<strong style="color:{_pt_mtm_clr2}">'
                        f'{"+" if _pt_mtm >= 0 else ""}&#8377;{_pt_mtm:,.0f}</strong></div>'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">MTM %</span>'
                        f'<strong style="color:{_pt_mtm_clr2}">'
                        f'{"+" if _pt_mtm_p >= 0 else ""}{_pt_mtm_p:.1f}%</strong></div>'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">&#8594; Stop</span>'
                        f'<strong style="color:{"var(--loss)" if (_pt_pct_s or 99) < 5 else "var(--text-primary)"}">'
                        f'{_pt_pct_s_str}</strong></div>'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">&#8594; T1</span>'
                        f'<strong style="color:{"var(--gain)" if (_pt_pct_t or 99) < 5 else "var(--text-primary)"}">'
                        f'{_pt_pct_t_str}</strong></div>'
                        f'</div>'
                    )
                else:
                    _metrics_html = (
                        f'<div class="pf-pos-metrics">'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">Entry</span>'
                        f'<strong>&#8377;{_pt_entry:,.2f}</strong></div>'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">Stop</span>'
                        f'<strong style="color:var(--loss)">&#8377;{_pt_stop:,.0f}</strong></div>'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">Target 1</span>'
                        f'<strong style="color:var(--gain)">&#8377;{_pt_t1:,.0f}</strong></div>'
                        f'<div class="pf-pos-met"><span class="pf-pos-met-lbl">Position</span>'
                        f'<strong>&#8377;{_pt_pos_val:,.0f}</strong></div>'
                        f'</div>'
                    )

                # Journey bar
                _jbar_html = ""
                if _pt_stop and _pt_entry and _pt_t1:
                    _cmp_for_bar = _pt_close if _pt_close else _pt_entry
                    _jbar_html = journey_bar(
                        stop=_pt_stop, entry=_pt_entry,
                        cmp=_cmp_for_bar, t1=_pt_t1, t2=_pt_t2,
                    )

                # Card border colour by status
                _pt_border = ("var(--loss)" if _pt_near_s
                              else ("var(--gain)" if _pt_near_t
                                    else "rgba(124,110,250,.4)"))

                st.markdown(
                    f'<div class="pf-pos-card" style="border-left:3px solid {_pt_border}">'
                    f'<div class="pf-pos-head">'
                    f'<div style="flex-shrink:0">{_pt_ring_html}</div>'
                    f'<div style="flex:1;min-width:0">'
                    f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'
                    f'<span class="pf-pos-sym">{_pt_sym}</span>'
                    f'{_pt_status_html}'
                    f'<span style="margin-left:auto;font-family:var(--font-mono);'
                    f'font-size:10px;color:var(--text-muted)">#{_pt_id} &nbsp;·&nbsp; {_pt_days_s}</span>'
                    f'</div>'
                    f'<div class="pf-pos-meta">{_pt_setup} &nbsp;·&nbsp; {_pt_qty} shares'
                    f' &nbsp;·&nbsp; Risk &#8377;{_pt_risk:,.0f}</div>'
                    f'</div></div>'
                    f'{_metrics_html}'
                    + (f'<div style="margin-top:10px">{_jbar_html}</div>'
                       if _jbar_html else "")
                    + f'</div>',
                    unsafe_allow_html=True,
                )

        spacer(8)

        # ── Long-term Holdings ────────────────────────────────────────────────
        st.markdown(
            section_header("Long-term Holdings",
                           count=f"{len(_HMETA)} positions"),
            unsafe_allow_html=True,
        )

        if not _HMETA:
            st.markdown(
                empty_state("🏦", "No holdings tracked",
                            "Add positions to notify.HOLDINGS_META.", ""),
                unsafe_allow_html=True,
            )
        else:
            _pf_h_cols = st.columns(2, gap="medium")
            for _hi, (_hsym, _hmeta) in enumerate(_HMETA.items()):
                _hshares  = _hmeta.get("shares", 0)
                _hentry   = _hmeta.get("entry_price", 0.0)
                _ha       = _pf_ha_lookup.get(_hsym, {})
                _hprice   = _ha.get("price")
                _haction  = _ha.get("action", "HOLD")
                _hreason  = _ha.get("reason", "")
                _hpnl     = ((_hprice - _hentry) * _hshares) if _hprice else None
                _hpnl_pct = ((_hprice / _hentry - 1) * 100) if (_hprice and _hentry) else None

                _hpnl_str = (
                    f'{"+" if (_hpnl or 0) >= 0 else ""}&#8377;{_hpnl:,.0f}'
                    + (f' ({_hpnl_pct:+.1f}%)' if _hpnl_pct is not None else "")
                ) if _hpnl is not None else "— no price"

                _hpnl_clr = "var(--gain)" if (_hpnl or 0) >= 0 else "var(--loss)"
                _hbadge   = status_badge(_haction)

                _hbar_html = ""
                if _hpnl_pct is not None:
                    _hbar_w = min(100, abs(_hpnl_pct))
                    _hbar_c = ("var(--gain)" if (_hpnl or 0) >= 0 else "var(--loss)")
                    _hbar_html = (
                        f'<div style="height:4px;background:rgba(255,255,255,.06);'
                        f'border-radius:3px;margin:6px 0;">'
                        f'<div style="height:100%;width:{_hbar_w:.1f}%;'
                        f'background:{_hbar_c};border-radius:3px;opacity:.85;"></div>'
                        f'</div>'
                    )

                with _pf_h_cols[_hi % 2]:
                    st.markdown(
                        f'<div class="pf-hold-card">'
                        f'<div class="pf-hold-head">'
                        f'<span class="pf-hold-sym">{_hsym}</span>'
                        f'{_hbadge}'
                        f'</div>'
                        f'<div style="display:flex;justify-content:space-between;'
                        f'align-items:baseline;margin-bottom:4px">'
                        f'<span class="pf-hold-meta">{_hshares} sh · &#8377;{_hentry:,.2f} avg</span>'
                        f'<span class="pf-hold-pnl" style="color:{_hpnl_clr}">'
                        f'{_hpnl_str}</span>'
                        f'</div>'
                        + _hbar_html
                        + (f'<div class="pf-hold-meta" style="margin-top:2px;">'
                           f'{_hreason[:65]}</div>' if _hreason else "")
                        + f'</div>',
                        unsafe_allow_html=True,
                    )

    # ── Right sidebar ─────────────────────────────────────────────────────────
    with _pf_r:

        # ── Capital Map ───────────────────────────────────────────────────────
        st.markdown(section_header("Capital Map"), unsafe_allow_html=True)

        _cap_allocs = {}
        for _csym, _cmeta in _HMETA.items():
            _cap_allocs[_csym] = _cmeta.get("allocated", 0)
        for _jt in _pf_trades:
            _jsym = _jt.get("symbol", "—")
            _cap_allocs[_jsym] = ((_jt.get("entry_price") or 0)
                                  * (_jt.get("shares") or 0))
        _cap_allocs["CASH"] = max(_pf_cash, 0)

        st.markdown(sector_bars(_cap_allocs), unsafe_allow_html=True)

        # ── Risk Meter ────────────────────────────────────────────────────────
        spacer(12)
        st.markdown(section_header("Risk Meter"), unsafe_allow_html=True)

        _risk_deployed = sum(t.get("risk_taken", 0) or 0 for t in _pf_trades)
        _risk_max      = MAX_POSITIONS * 3000
        _risk_pct_fill = (min(100, int(_risk_deployed / _risk_max * 100))
                          if _risk_max else 0)
        _risk_variant  = ("gain" if _risk_pct_fill < 40
                          else ("warn" if _risk_pct_fill < 70 else "loss"))

        st.markdown(
            alert_row(
                f"Risk deployed: &#8377;{_risk_deployed:,.0f}",
                f"{_risk_pct_fill}% of max",
                _risk_variant,
            ),
            unsafe_allow_html=True,
        )
        _risk_bar_clr = {"gain": "var(--gain)", "warn": "var(--warn)", "loss": "var(--loss)"}.get(
            _risk_variant, "var(--text-muted)"
        )
        st.markdown(
            f'<div style="height:5px;background:rgba(255,255,255,.06);'
            f'border-radius:3px;margin:2px 0 8px;">'
            f'<div style="height:100%;width:{_risk_pct_fill}%;'
            f'background:{_risk_bar_clr};border-radius:3px;"></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # ── Market Close ──────────────────────────────────────────────────────
        if _pf_eod:
            _pf_nifty_eod = _pf_eod.get("nifty") or {}
            if _pf_nifty_eod.get("close"):
                spacer(12)
                st.markdown(section_header("Market Close"), unsafe_allow_html=True)
                _nchg = _pf_nifty_eod.get("day_chg") or 0
                _nvar = "gain" if _nchg >= 0 else "loss"
                st.markdown(
                    alert_row("Nifty 50",
                              f'{_pf_nifty_eod["close"]:,.2f} ({_nchg:+.2f}%)',
                              _nvar),
                    unsafe_allow_html=True,
                )
                _vix_eod = _pf_eod.get("vix")
                if _vix_eod:
                    _vvar = ("loss" if _vix_eod > 18
                             else ("warn" if _vix_eod > 14 else "gain"))
                    st.markdown(
                        alert_row("India VIX", f"{_vix_eod:.1f}", _vvar),
                        unsafe_allow_html=True,
                    )

        # ── Watchlist Movers ──────────────────────────────────────────────────
        _top_g = _pf_eod.get("top_gainers") or []
        _top_l = _pf_eod.get("top_losers") or []
        if _top_g or _top_l:
            spacer(12)
            st.markdown(section_header("Watchlist Movers"), unsafe_allow_html=True)
            for _mg in (_top_g or [])[:4]:
                _mgc = _mg.get("day_chg", 0) or 0
                signal_row(_mg.get("symbol", "—"), f"{_mgc:+.2f}%", "c-green")
            for _ml in (_top_l or [])[:4]:
                _mlc = _ml.get("day_chg", 0) or 0
                signal_row(_ml.get("symbol", "—"), f"{_mlc:+.2f}%", "c-red")

        # ── Tomorrow's Actions ────────────────────────────────────────────────
        if _pf_eod_pos:
            spacer(12)
            st.markdown(section_header("Tomorrow's Actions"), unsafe_allow_html=True)
            _any_act = False
            for _ap in _pf_eod_pos:
                if _ap.get("near_stop"):
                    warn_card(
                        f'&#9888; <strong>{_ap.get("symbol", "—")}</strong>: Watch for stop hit'
                    )
                    _any_act = True
                elif _ap.get("near_target"):
                    warn_card(
                        f'&#9733; <strong>{_ap.get("symbol", "—")}</strong>: Consider partial exit at T1',
                        style="border-color:rgba(0,212,170,.3);",
                    )
                    _any_act = True
            if not _any_act:
                st.markdown(
                    '<p style="font-size:11.5px;color:var(--text-muted);padding:4px 0">'
                    'No urgent actions — hold positions.</p>',
                    unsafe_allow_html=True,
                )

        # ── All-time Stats ────────────────────────────────────────────────────
        _at = _pf_eod.get("all_time") or {}
        if _at:
            spacer(12)
            st.markdown(section_header("All-Time Stats"), unsafe_allow_html=True)
            _at_wr  = _at.get("win_rate_pct") or _at.get("win_rate", 0)
            _at_pnl = _at.get("total_pnl", 0)
            _at_r   = _at.get("avg_r")
            _at_n   = _at.get("total_trades", 0)
            _at_pnl_clr = "var(--gain)" if _at_pnl >= 0 else "var(--loss)"
            _at_cells = [
                ("Trades",   str(_at_n),    ""),
                ("Win Rate", f"{_at_wr:.1f}%", ""),
                ("P&L",
                 f'<span style="color:{_at_pnl_clr}">&#8377;{_at_pnl:+,.0f}</span>',
                 ""),
            ]
            if _at_r is not None:
                _at_cells.append(("Avg R", f"{_at_r:.2f}R", ""))
            st.markdown(kpi_strip(_at_cells), unsafe_allow_html=True)

    # ── Journal trade stats ───────────────────────────────────────────────────
    try:
        stats, all_trades = _load_stats()
    except Exception:
        stats, all_trades = {}, []
        st.warning("Journal stats are temporarily unavailable.")

    # ── KPI hero strip ────────────────────────────────────────────────────────
    wr        = stats.get("win_rate_pct", 0) or 0
    ar        = stats.get("avg_r")
    pf        = stats.get("profit_factor")
    total_pnl = stats.get("total_pnl")
    tot_trades= stats.get("total_trades", 0) or 0
    dd_pct    = stats.get("max_drawdown_pct", 0) or 0

    if pf is None:
        _pf_label = "—"
    elif pf == float("inf"):
        _pf_label = "∞"
    else:
        _pf_label = f"{pf:.2f}"

    _pf_css = "c-green" if (pf or 0) >= 1.5 else ("c-amber" if (pf or 0) >= 1 else "c-red")
    _wr_css = "c-green" if wr >= 50 else "c-amber"
    _pnl_css= "c-green" if (total_pnl or 0) >= 0 else "c-red"

    _jnl_strip = kpi_strip([
        {"label": "Win Rate",      "value": f"{wr:.1f}%",                                    "css": _wr_css},
        {"label": "Total P&L",     "value": inr(total_pnl) if total_pnl is not None else "—","css": _pnl_css},
        {"label": "Avg R",         "value": f"{ar:.2f}R" if ar is not None else "—",         "css": ""},
        {"label": "Profit Factor", "value": _pf_label,                                        "css": _pf_css},
        {"label": "Trades",        "value": str(tot_trades),                                  "css": ""},
        {"label": "Max DD",        "value": f"{dd_pct:.1f}%",                                 "css": "c-red"},
    ])
    _jnl_title = (
        '<div style="font-size:11px;font-weight:600;letter-spacing:.08em;'
        'color:var(--text-muted);text-transform:uppercase;margin-bottom:12px;">'
        '📒 Trade Journal</div>'
    )
    st.markdown(glass_panel(_jnl_title + _jnl_strip), unsafe_allow_html=True)

    spacer(20)

    # ── Equity curve ──────────────────────────────────────────────────────────
    closed = [t for t in all_trades if t.get("status") == "CLOSED" and t.get("pnl") is not None]
    if closed:
        closed_sorted = sorted(closed, key=lambda t: t.get("exit_date") or "")
        cum_pnl = 0.0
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

        st.markdown(section_header("Equity Curve"), unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=eq_df["Date"], y=eq_df["Cum PnL"],
            fill="tozeroy", fillcolor="rgba(124,110,250,0.10)",
            mode="none", hoverinfo="skip",
        ))
        fig.add_trace(go.Scatter(
            x=eq_df["Date"], y=eq_df["Cum PnL"],
            mode="lines+markers",
            line=dict(color="#7C6EFA", width=2),
            marker=dict(
                size=6,
                color=["#00D4AA" if p >= 0 else "#FF4757" for p in eq_df["PnL"]],
                line=dict(width=1.5, color="#05050A"),
            ),
            hovertemplate="%{x}<br><b>₹%{y:,.0f}</b><extra></extra>",
        ))
        fig.add_hline(y=0, line_dash="dot", line_color="rgba(255,255,255,0.06)", line_width=1)
        _eq_layout = plotly_layout()
        _eq_layout.update(height=280, yaxis=dict(gridcolor="rgba(255,255,255,0.06)", tickprefix="₹"))
        fig.update_layout(**_eq_layout)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    else:
        st.markdown(
            empty_state("📈", "No closed trades yet", "Equity curve appears once you close your first trade."),
            unsafe_allow_html=True,
        )

    spacer(12)

    # ── Trade log ─────────────────────────────────────────────────────────────
    st.markdown(section_header("Trade Log"), unsafe_allow_html=True)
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
        except Exception:
            st.warning("Trade log could not be rendered right now.")
    else:
        st.markdown(
            empty_state("📋", "No trades yet", "Journal populates as you log entries."),
            unsafe_allow_html=True,
        )

    # ── Setup breakdown ───────────────────────────────────────────────────────
    breakdown = stats.get("setup_breakdown") or {}
    if breakdown:
        spacer(8)
        st.markdown(section_header("By Setup Type"), unsafe_allow_html=True)
        bd_rows = []
        for _sn, _sd in breakdown.items():
            bd_rows.append({
                "Setup":    _sn,
                "Trades":   _sd.get("trades", 0),
                "Wins":     _sd.get("wins", 0),
                "Win Rate": f"{_sd.get('win_rate', 0):.0f}%",
                "Avg R":    f"{_sd.get('expectancy_r', 0):.2f}R" if _sd.get("expectancy_r") is not None else "—",
            })
        try:
            st.dataframe(pd.DataFrame(bd_rows), use_container_width=True, hide_index=True)
        except Exception:
            st.warning("Table rendering is temporarily unavailable.")

    # ── Streaks ───────────────────────────────────────────────────────────────
    max_win_streak  = stats.get("max_win_streak", 0) or 0
    max_loss_streak = stats.get("max_loss_streak", 0) or 0
    cur_streak      = stats.get("current_streak", 0) or 0
    if max_win_streak or max_loss_streak:
        spacer(8)
        st.markdown(section_header("Streaks"), unsafe_allow_html=True)
        _sk1, _sk2, _sk3 = st.columns(3)
        kpi(_sk1, "Max Win Streak",  str(max_win_streak),  "c-green")
        kpi(_sk2, "Max Loss Streak", str(max_loss_streak), "c-red")
        kpi(_sk3, "Current Streak",
            f"{abs(cur_streak)} {'wins' if cur_streak > 0 else 'losses'}",
            "c-green" if cur_streak > 0 else "c-red")

    spacer(20)

    # ── Weekly Review ─────────────────────────────────────────────────────────
    st.markdown(section_header("Weekly Review"), unsafe_allow_html=True)
    spacer(6)
    if st.button("Load Weekly Stats", key="btn_load_weekly", use_container_width=False):
        _load_weekly.clear()
        st.session_state["weekly_loaded"] = True

    if st.session_state.get("weekly_loaded"):
        try:
            wk = _load_weekly() or {}
        except Exception:
            wk = {}
            st.session_state["weekly_loaded"] = False
            st.warning("Weekly stats are temporarily unavailable.")
    else:
        wk = {}

    if wk:
        # Nifty benchmark
        nifty_bench = wk.get("nifty_benchmark") or {}
        if nifty_bench:
            spacer(8)
            st.markdown(section_header("Nifty Benchmark"), unsafe_allow_html=True)
            _nb1, _nb2, _nb3, _nb4 = st.columns(4)
            kpi(_nb1, "Nifty Close",
                f"{nifty_bench.get('latest_close', 0):,.2f}" if nifty_bench.get("latest_close") else "—",
                "c-text")
            _wp = nifty_bench.get("week_pct")
            kpi(_nb2, "Week Return",  f"{_wp:+.2f}%"  if _wp  is not None else "—",
                "c-green" if (_wp or 0) >= 0 else "c-red")
            _mp = nifty_bench.get("month_pct")
            kpi(_nb3, "Month Return", f"{_mp:+.2f}%"  if _mp  is not None else "—",
                "c-green" if (_mp or 0) >= 0 else "c-red")
            _fp = nifty_bench.get("fy_pct")
            kpi(_nb4, "FY Return",    f"{_fp:+.2f}%"  if _fp  is not None else "—",
                "c-green" if (_fp or 0) >= 0 else "c-red")

        # STCG tax estimate
        stcg = wk.get("stcg") or {}
        if stcg:
            spacer(8)
            st.markdown(section_header("Tax Estimate — STCG @ 20%"), unsafe_allow_html=True)
            _t1c, _t2c, _t3c = st.columns(3)
            kpi(_t1c, "FY Gross Profit", inr(stcg.get("gross_profit", 0)),  "c-text")
            kpi(_t2c, "Net STCG",        inr(stcg.get("net_stcg", 0)),       "c-text")
            _tax = stcg.get("estimated_tax", 0) or 0
            kpi(_t3c, "Tax Estimate",    inr(_tax),
                "c-red" if _tax > 0 else "c-green")
            if (stcg.get("net_stcg") or 0) < 0:
                st.info("Net STCG negative — carry forward applicable.")

        # Weekly P&L
        week_pnl        = wk.get("week_pnl")
        _week_trades_raw= wk.get("week_trades", 0)
        week_trade_cnt  = len(_week_trades_raw) if isinstance(_week_trades_raw, list) else (_week_trades_raw or 0)
        week_wins       = wk.get("week_wins", 0)
        if week_trade_cnt:
            spacer(8)
            st.markdown(section_header("This Week"), unsafe_allow_html=True)
            _wc1, _wc2, _wc3 = st.columns(3)
            kpi(_wc1, "Trades", str(week_trade_cnt), "c-text")
            kpi(_wc2, "Wins",   str(week_wins),      "c-green")
            kpi(_wc3, "P&L",    inr(week_pnl) if week_pnl is not None else "—",
                "c-green" if (week_pnl or 0) >= 0 else "c-red")

        # Monthly P&L bar chart
        monthly = wk.get("monthly_pnl") or {}
        if monthly:
            spacer(8)
            st.markdown(section_header("Monthly P&L"), unsafe_allow_html=True)
            months_sorted = sorted(monthly.items())[-6:]
            mo_df = pd.DataFrame([{"Month": k, "P&L (₹)": v} for k, v in months_sorted])
            fig_m = px.bar(
                mo_df, x="Month", y="P&L (₹)",
                color="P&L (₹)",
                color_continuous_scale=["var(--loss)", "var(--border)", "var(--gain)"],
                height=200,
            )
            fig_m.update_layout(**plotly_layout(), coloraxis_showscale=False,
                margin=dict(l=0, r=0, t=20, b=0))
            fig_m.update_traces(marker_line_width=0,
                                hovertemplate="%{x}<br>₹%{y:+,.0f}<extra></extra>")
            st.plotly_chart(fig_m, use_container_width=True, config={"displayModeBar": False})

        # Best / worst trade
        best  = wk.get("best_trade")  or {}
        worst = wk.get("worst_trade") or {}
        if best or worst:
            _bc, _wcc = st.columns(2)
            if best:
                _bc.markdown(
                    f'<p class="mono" style="font-size:12px;color:var(--gain);">'
                    f'★ Best: {best.get("symbol","—")} +₹{best.get("pnl",0):,.0f}</p>',
                    unsafe_allow_html=True,
                )
            if worst:
                _wcc.markdown(
                    f'<p class="mono" style="font-size:12px;color:var(--loss);">'
                    f'✗ Worst: {worst.get("symbol","—")} ₹{worst.get("pnl",0):,.0f}</p>',
                    unsafe_allow_html=True,
                )

        # Lessons
        lessons = wk.get("lessons") or []
        if lessons:
            spacer(8)
            st.markdown(section_header("Journal Lessons"), unsafe_allow_html=True)
            for _item in lessons[:5]:
                if isinstance(_item, dict):
                    _txt = _item.get("lesson") or _item.get("body") or str(_item)
                    _src = _item.get("symbol") or _item.get("source") or ""
                    _display = f'<strong>{_src}</strong>: {_txt}' if _src else _txt
                else:
                    _display = str(_item)
                st.markdown(
                    f'<div class="plan-card" style="border-left-color:var(--info);">'
                    f'{_display}</div>',
                    unsafe_allow_html=True,
                )
    else:
        st.info("Click **Load Weekly Stats** to fetch the weekly review (requires closed trades).")

with tab_ipo:
    st.markdown(section_header("IPO Tracker"), unsafe_allow_html=True)
    spacer(4)

    ipo_data = {}
    with st.spinner("Loading IPO data… (first load ~30s)"):
        try:
            ipo_data = _load_ipo() or {}
        except Exception:
            ipo_data = {}
            st.warning("IPO data is temporarily unavailable.")

    mainboard = [i for i in ipo_data.get("mainboard", [])
                 if i.get("status", "").strip().lower() != "closed"]
    sme       = [i for i in ipo_data.get("sme", [])
                 if i.get("status", "").strip().lower() != "closed"]
    recent    = ipo_data.get("recent", [])

    def _ipo_cards(ipos, label):
        if not ipos:
            st.markdown(
                empty_state("📭", f"No {label} IPOs right now", "Check back during open subscription windows."),
                unsafe_allow_html=True,
            )
            return

        cards_html = '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:4px;">'
        for ipo in ipos:
            gmp_val   = ipo.get("gmp") or 0
            gmp_pct   = ipo.get("gmp_pct")
            pb        = ipo.get("price_band_str") or ipo.get("price_band")
            pb_str    = f"₹{pb}" if pb else "—"
            name_safe = (ipo.get("name") or "—").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            dates     = ipo.get("dates") or "—"
            rec       = (ipo.get("rec") or "—").strip().upper().split()[0]
            status    = (ipo.get("status") or "").strip().upper()
            acc_color = action_color(rec)

            st_bg  = {"OPEN": "rgba(0,212,170,.15)", "UPCOMING": "rgba(255,181,71,.12)", "CLOSING": "rgba(255,71,87,.15)"}.get(status, "rgba(82,82,91,.2)")
            st_col = {"OPEN": "var(--gain)", "UPCOMING": "var(--warn)", "CLOSING": "var(--loss)"}.get(status, "var(--text-muted)")

            if gmp_val and gmp_val != 0:
                gmp_col  = "var(--gain)" if gmp_val >= 0 else "var(--loss)"
                pct_str  = f" ({gmp_pct:+.1f}%)" if gmp_pct is not None else ""
                gmp_chip = (f'<span style="font-family:var(--font-mono);font-size:11px;'
                            f'color:{gmp_col};">₹{gmp_val:.0f}{pct_str}</span>')
            else:
                gmp_chip = '<span style="color:var(--text-muted);font-size:11px;">GMP —</span>'

            cards_html += (
                f'<div style="background:var(--bg-surface);border:1px solid var(--border);'
                f'border-left:3px solid {acc_color};border-radius:var(--radius-md);padding:14px 16px;">'
                f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">'
                f'  <div style="font-weight:600;font-size:13px;line-height:1.3;">{name_safe}</div>'
                f'  <span style="background:{acc_color}22;color:{acc_color};border:1px solid {acc_color}44;'
                f'  border-radius:var(--radius-sm);padding:2px 8px;font-size:10px;'
                f'  font-family:var(--font-mono);white-space:nowrap;flex-shrink:0;">{rec}</span>'
                f'</div>'
                f'<div style="margin-top:8px;display:flex;justify-content:space-between;align-items:center;">'
                f'  <span style="font-size:11px;color:var(--text-muted);font-family:var(--font-mono);">{dates}</span>'
                f'  <span style="font-size:12px;font-family:var(--font-mono);color:var(--text-primary);">{pb_str}</span>'
                f'</div>'
                f'<div style="margin-top:10px;padding-top:8px;border-top:1px solid var(--border);'
                f'display:flex;justify-content:space-between;align-items:center;">'
                f'  <span style="background:{st_bg};color:{st_col};border-radius:var(--radius-sm);'
                f'  padding:2px 7px;font-size:10px;font-family:var(--font-mono);">{status}</span>'
                f'  {gmp_chip}'
                f'</div>'
                f'</div>'
            )
        cards_html += '</div>'
        st.markdown(cards_html, unsafe_allow_html=True)

    if mainboard or sme:
        if mainboard:
            section_pill("Mainboard", len(mainboard))
            _ipo_cards(mainboard, "mainboard")
        if sme:
            spacer(8)
            section_pill("SME", len(sme))
            _ipo_cards(sme, "SME")
    else:
        st.markdown(
            empty_state("🗓️", "No open or upcoming IPOs", "New IPOs will appear here when subscription windows open."),
            unsafe_allow_html=True,
        )

    if recent:
        spacer(12)
        st.markdown(section_header("Recent Listings"), unsafe_allow_html=True)
        spacer(4)
        st.markdown(
            '<div style="display:grid;grid-template-columns:2fr .8fr .9fr .8fr .8fr 1.4fr;'
            'gap:0 10px;padding:6px 14px;border-bottom:1px solid var(--border);'
            'font-family:var(--font-mono);font-size:10px;color:var(--text-muted);'
            'text-transform:uppercase;letter-spacing:.06em;">'
            '<span>Company</span><span>Issue</span><span>Listed @</span>'
            '<span>Day 1</span><span>Now</span><span>Verdict</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        for _ri, r in enumerate(recent[:10]):
            lg        = r.get("listing_gain")
            lp        = r.get("live_price")
            ip        = r.get("ipo_price")
            lisp      = r.get("listing_price")
            verd      = (r.get("verdict") or "").strip()
            name_safe = (r.get("name") or "—").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

            gain_col  = "var(--gain)" if (lg or 0) >= 0 else "var(--loss)"
            gain_html = (f'<span style="font-family:var(--font-mono);color:{gain_col};font-size:12px;">{lg:+.1f}%</span>'
                         if lg is not None else '<span style="color:var(--text-muted);">—</span>')
            cur_html  = (f'<span style="font-family:var(--font-mono);font-size:12px;">₹{lp:,.0f}</span>'
                         if lp  is not None else '<span style="color:var(--text-muted);">—</span>')
            ip_html   = (f'<span style="font-family:var(--font-mono);font-size:12px;">₹{ip:,.0f}</span>'
                         if ip  is not None else '<span style="color:var(--text-muted);">—</span>')
            lisp_html = (f'<span style="font-family:var(--font-mono);font-size:12px;">₹{lisp:,.0f}</span>'
                         if lisp is not None else '<span style="color:var(--text-muted);">—</span>')

            vu = verd.upper()
            if any(k in vu for k in ("STRONG", "APPLY", "BUY")):
                v_bg, v_col, v_icon = "rgba(0,212,170,.12)", "var(--gain)", "↑↑"
            elif any(k in vu for k in ("DECENT", "SMALL", "GAIN")):
                v_bg, v_col, v_icon = "rgba(255,181,71,.12)", "var(--warn)", "↑"
            elif any(k in vu for k in ("FLAT", "ISSUE")):
                v_bg, v_col, v_icon = "rgba(113,113,122,.12)", "var(--text-muted)", "→"
            elif any(k in vu for k in ("POOR", "WEAK", "LOSS")):
                v_bg, v_col, v_icon = "rgba(255,71,87,.12)", "var(--loss)", "↓↓"
            else:
                v_bg, v_col, v_icon = "rgba(113,113,122,.1)", "var(--text-muted)", "→"

            row_bg  = "var(--bg-surface)" if _ri % 2 == 0 else "var(--bg-base)"
            v_label = verd if verd else "—"

            st.markdown(
                f'<div style="display:grid;grid-template-columns:2fr .8fr .9fr .8fr .8fr 1.4fr;'
                f'gap:0 10px;padding:10px 14px;border-bottom:1px solid var(--border);'
                f'background:{row_bg};align-items:center;">'
                f'<span style="font-weight:500;font-size:13px;">{name_safe}</span>'
                f'<span>{ip_html}</span>'
                f'<span>{lisp_html}</span>'
                f'<span>{gain_html}</span>'
                f'<span>{cur_html}</span>'
                f'<span><span style="background:{v_bg};color:{v_col};border-radius:var(--radius-sm);'
                f'padding:3px 8px;font-size:11px;font-family:var(--font-mono);">'
                f'{v_icon} {v_label}</span></span>'
                f'</div>',
                unsafe_allow_html=True,
            )

    if ipo_data.get("error"):
        warn_card(f"Data note: {ipo_data['error']}")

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

        _mode_color = {"PAPER": "var(--gain)", "SEMI_AUTO": "var(--warn)", "LIVE": "var(--loss)"}.get(_exec_mode, "var(--text-muted)")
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
                    f'<p style="font-size:10px;color:#FF4757;margin:3px 0 0;text-align:center;">'
                    f'⛔ {_ks_status.get("reason","")[:30]}</p>',
                    unsafe_allow_html=True,
                )

        # ── Daily risk bar ────────────────────────────────────────────────────
        with _risk_col:
            _dpnl      = _daily_risk.get("daily_pnl", 0)
            _dpnlpct   = _daily_risk.get("daily_pnl_pct", 0)
            _consec    = _daily_risk.get("consecutive_losses", 0)
            _ml_limit  = _daily_risk.get("max_consec_losses", 3)
            _dpnl_col  = "var(--loss)" if _dpnl < 0 else "var(--gain)"
            _cc_col    = "var(--loss)" if _consec >= _ml_limit else (
                         "var(--warn)" if _consec >= _ml_limit - 1 else "var(--text-muted)")
            st.markdown(
                f'<div style="font-size:11px;color:var(--text-secondary);line-height:1.9;">'
                f'Today P&amp;L: <span style="color:{_dpnl_col};font-family:var(--mono);">'
                f'{"+" if _dpnl >= 0 else ""}₹{_dpnl:,.0f} ({_dpnlpct:+.1f}%)</span>'
                f' &nbsp;·&nbsp; Consec losses: '
                f'<span style="color:{_cc_col};font-family:var(--mono);">{_consec}/{_ml_limit}</span>'
                + (f' &nbsp;<span style="color:#FF4757;">⚠ LIMITS HIT</span>' if not _in_lim else '')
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
                except Exception:
                    st.warning("Morning setup could not be completed.")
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
                except Exception:
                    st.warning("Paper scan could not be completed.")
            _rerun_needed = True

        if _do_monitor:
            with st.spinner("Monitoring positions…"):
                try:
                    from paper_scheduler import run_position_monitor
                    _exits = run_position_monitor()
                    _load_paper_portfolio.clear()
                    st.success(f"📊 Monitor done — {len(_exits) if _exits else 0} exit(s).")
                except Exception:
                    st.warning("Paper monitor could not be completed.")
            _rerun_needed = True

        if _do_eod:
            with st.spinner("Taking EOD snapshot…"):
                try:
                    from paper_scheduler import run_eod
                    run_eod()
                    _load_paper_portfolio.clear()
                    _load_paper_analytics.clear()
                    st.success("🌙 EOD snapshot saved.")
                except Exception:
                    st.warning("Paper EOD run could not be completed.")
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
                spacer(8)
                st.markdown(
                    f'<div style="background:#1c1410;border:1px solid #FFB547;border-radius:8px;'
                    f'padding:12px 16px;margin-bottom:4px;">'
                    f'<span style="color:#FFB547;font-size:13px;font-weight:600;">'
                    f'⏳ {len(_pending)} order(s) awaiting your approval</span></div>',
                    unsafe_allow_html=True,
                )
                _approve_id = _reject_id = None
                for _ap in _pending:
                    _apc1, _apc2, _apc3, _apc4, _apc5 = st.columns([1.5, 1, 1, 1, 1.5])
                    _apc1.markdown(
                        f'<span style="font-family:var(--mono);font-size:12px;">'
                        f'<b>{_ap["symbol"]}</b> · {_ap["shares"]} shares<br>'
                        f'<span style="color:var(--text-secondary);">@ ₹{_ap["entry_price"]:.2f} · '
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
    spacer(8)

    # ── TEST MODE banner ──────────────────────────────────────────────────────
    try:
        from paper_risk import is_test_mode
        if is_test_mode():
            warn_card("🧪 TEST MODE — score 84 (prod 88) · conf 70% (prod 75%) · max 10 pos (prod 6)")
    except Exception:
        pass

    # ── Load paper data ───────────────────────────────────────────────────────
    try:
        _pp           = _load_paper_portfolio()
        _pp_state     = _pp.get("state", {})
        _pp_positions = _pp.get("positions", [])
        _pp_exits     = _pp.get("exits", [])
    except Exception:
        _pp_state, _pp_positions, _pp_exits = {}, [], []
        st.warning("Paper portfolio data is temporarily unavailable.")

    try:
        _pa = _load_paper_analytics()
    except Exception:
        _pa = {}

    _total_val  = float(_pp_state.get("total_value") or 1_000_000)
    _pp_cash    = float(_pp_state.get("cash") or 1_000_000)
    _pp_pnl     = float(_pp_state.get("total_pnl") or 0)
    _pp_pnlpct  = float(_pp_state.get("total_pnl_pct") or 0)
    _pp_npos    = int(_pp_state.get("n_positions") or 0)
    _pp_stats   = _pa.get("stats", {})
    _pp_invested   = max(0.0, _total_val - _pp_cash)
    _pp_deploy_pct = round(_pp_invested / _total_val * 100) if _total_val > 0 else 0
    _pp_risk    = _pa.get("risk", {})
    _pp_wr      = float(_pp_stats.get("win_rate") or 0)
    _pp_pf      = _pp_stats.get("profit_factor")
    _pp_sharpe  = float(_pp_stats.get("sharpe") or 0)
    _pp_dd      = float(_pp_stats.get("max_drawdown_pct") or 0)
    _pp_avgr    = float(_pp_stats.get("avg_r") or 0)
    _pp_exp     = float(_pp_stats.get("expectancy") or 0)
    _pp_tot_tr  = int(_pp_stats.get("total_trades") or 0)
    _heat       = _pp_risk.get("portfolio_heat", "COOL")

    _pp_pnl_color  = "var(--gain)" if _pp_pnl >= 0 else "var(--loss)"
    _pp_pnl_sign   = "+" if _pp_pnl >= 0 else ""
    _pp_pf_str     = ("∞" if _pp_pf == float("inf") else
                      f"{_pp_pf:.2f}" if _pp_pf else "—")
    _heat_variant  = {"COOL": "gain", "WARM": "warn", "HOT": "loss"}.get(_heat, "info")

    # ── HERO glass panel ──────────────────────────────────────────────────────
    _pp_hero_cells = [
        {"label": "Portfolio Value",
         "value": f'<span style="font-size:18px;font-weight:900;">'
                  f'&#8377;{_total_val:,.0f}</span>'},
        {"label": "Total P&L",
         "value": f'<span style="color:{_pp_pnl_color}">'
                  f'{_pp_pnl_sign}&#8377;{abs(_pp_pnl):,.0f}</span>',
         "sub":   f"{_pp_pnl_sign}{abs(_pp_pnlpct):.2f}%"},
        {"label": "Win Rate",
         "value": f'<span style="color:{"var(--gain)" if _pp_wr>=50 else "var(--warn)"}">'
                  f'{_pp_wr:.1f}%</span>',
         "sub":   f"{_pp_tot_tr} trades"},
        {"label": "Profit Factor",
         "value": f'<span style="color:{"var(--gain)" if (_pp_pf or 0)>=1.5 else "var(--warn)"}">'
                  f'{_pp_pf_str}</span>'},
        {"label": "Expectancy",
         "value": f'<span style="color:{"var(--gain)" if _pp_exp>=0 else "var(--loss)"}">'
                  f'{_pp_exp:+.2f}%</span>',
         "sub":   "per trade"},
        {"label": "Sharpe",
         "value": f'{_pp_sharpe:.2f}',
         "sub":   f"DD {_pp_dd:.1f}%"},
        {"label": "Open",
         "value": f'{_pp_npos} / {_pp_risk.get("max_positions", 12)}',
         "sub":   f"Heat: {_heat}"},
        {"label": "Deployed",
         "value": f'&#8377;{_pp_invested:,.0f}',
         "sub":   f"{_pp_deploy_pct}% deployed"},
        {"label": "Cash",
         "value": f'&#8377;{_pp_cash:,.0f}',
         "sub":   f"{100 - _pp_deploy_pct}% free"},
    ]

    try:
        from market_data import get_data_source as _gds
        _pp_src = _gds()
    except Exception:
        _pp_src = "yfinance"
    _pp_src_color = "var(--gain)" if _pp_src == "angel" else "var(--warn)"
    _pp_src_label = "Angel One" if _pp_src == "angel" else "Yahoo Finance"

    st.markdown(glass_panel(
        '<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        'color:var(--text-muted);font-family:var(--font-mono);margin-bottom:12px;'
        f'font-weight:600">&#9679; Paper Trading Engine &nbsp;·&nbsp; Virtual &#8377;10,00,000'
        f' &nbsp;<span style="color:{_pp_src_color}">&#9632; {_pp_src_label}</span></div>'
        + kpi_strip(_pp_hero_cells),
        glow_color=("rgba(0,212,170,.08)" if _pp_pnl >= 0 else "rgba(255,71,87,.08)"),
    ), unsafe_allow_html=True)

    spacer(12)

    # ── Sub-tabs ──────────────────────────────────────────────────────────────
    _pt1, _pt2, _pt3, _pt4, _pt5, _pt6, _pt7 = st.tabs(
        ["Overview", "Positions", "Signals", "Analytics", "Risk & Learning", "🔄 Rotation", "⚡ Intraday"]
    )

    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 7 — INTRADAY PAPER (separate ₹1,00,000 pool, isolated DB)
    # ══════════════════════════════════════════════════════════════════════════
    with _pt7:
        st.caption(
            "Separate intraday paper pool — ₹1,00,000, isolated from the swing portfolio above "
            "(own DB · ~/intraday_paper_trading.db). Entries fire on the engine's **BUY NOW** "
            "(ICS ≥ 70) — from the top-N swing snapshot **or** a volume-spike alert that is "
            "re-analysed through the same ICS engine (tagged ⚡ Alert). Every position is "
            "squared off before close (no overnight risk)."
        )
        try:
            import intraday_paper_engine as _ipe
            _ipe.ensure_db()
            _id_state  = _ipe.get_portfolio_state() or {}
            _id_pos    = _ipe.get_open_positions() or []
            _id_closed = _ipe.get_closed_trades(20) or []
        except Exception:
            _id_state, _id_pos, _id_closed = {}, [], []
            st.warning("Intraday paper data is temporarily unavailable.")

        _idc = st.columns(6)
        _idc[0].metric("Pool", f"₹{float(_id_state.get('initial_capital') or 100000):,.0f}")
        _idc[1].metric("Cash", f"₹{float(_id_state.get('cash') or 0):,.0f}")
        _idc[2].metric("Deployed", f"₹{float(_id_state.get('positions_value') or 0):,.0f}")
        _idc[3].metric("Realized P&L", f"₹{float(_id_state.get('realized_pnl') or 0):,.0f}")
        _idc[4].metric("Unrealized", f"₹{float(_id_state.get('unrealized_pnl') or 0):,.0f}")
        _idc[5].metric(
            "Total P&L",
            f"{float(_id_state.get('total_pnl_pct') or 0):+.2f}%",
            f"₹{float(_id_state.get('total_pnl') or 0):+,.0f}",
        )

        spacer(8)
        st.markdown(f"**Open Intraday Positions · {len(_id_pos)}**")
        if _id_pos:
            _hhmm = lambda t: (str(t)[11:16] if t else "—")
            _src = lambda s: ("⚡ Alert" if str(s or "").upper() == "INTRADAY_ALERT" else "Top-N")
            st.dataframe(
                [{
                    "Symbol": p.get("symbol"),
                    "Src": _src(p.get("setup_type")),
                    "Qty": p.get("shares"),
                    "Entry": p.get("entry_price"),
                    "Stop": p.get("stop_loss"),
                    "Target": p.get("target"),
                    "ICS": p.get("ics"),
                    "Entered": _hhmm(p.get("entry_time")),
                } for p in _id_pos],
                use_container_width=True, hide_index=True,
            )
        else:
            st.info("No open intraday positions. A BUY NOW (ICS ≥ 70) during market hours opens one here.")

        spacer(8)
        st.markdown(f"**Closed Intraday Trades · {len(_id_closed)}**")
        if _id_closed:
            _hhmm2 = lambda t: (str(t)[11:16] if t else "—")
            _src2 = lambda s: ("⚡ Alert" if str(s or "").upper() == "INTRADAY_ALERT" else "Top-N")
            st.dataframe(
                [{
                    "Symbol": c.get("symbol"),
                    "Src": _src2(c.get("setup_type")),
                    "Entry": c.get("entry_price"),
                    "Exit": c.get("exit_price"),
                    "Qty": c.get("shares"),
                    "P&L": c.get("pnl"),
                    "P&L %": c.get("pnl_pct"),
                    "Reason": c.get("exit_reason") or "—",
                    "Time": _hhmm2(c.get("exit_time")),
                } for c in _id_closed],
                use_container_width=True, hide_index=True,
            )
        else:
            st.caption("No closed intraday trades yet — they appear after a stop, target, or the 15:15 square-off.")


    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 1 — OVERVIEW
    # ══════════════════════════════════════════════════════════════════════════
    with _pt1:
        _ov_l, _ov_r = st.columns([3, 2], gap="large")

        with _ov_l:
            # ── Equity Curve ─────────────────────────────────────────────────
            st.markdown(section_header("Equity Curve"), unsafe_allow_html=True)
            _eq_data = _pa.get("equity", [])
            if len(_eq_data) >= 2:
                _eq_df  = pd.DataFrame(_eq_data)
                _eq_fig = go.Figure()
                # Fill area
                _eq_fig.add_trace(go.Scatter(
                    x=_eq_df["date"], y=_eq_df["total_value"],
                    mode="lines",
                    line=dict(color="#7C6EFA", width=2),
                    fill="tozeroy",
                    fillcolor="rgba(124,110,250,0.08)",
                    hovertemplate="<b>%{x}</b><br>&#8377;%{y:,.0f}<extra></extra>",
                ))
                # Capital baseline
                _eq_fig.add_hline(y=1_000_000, line_dash="dot",
                                  line_color="rgba(255,255,255,.15)", line_width=1)
                _eq_fig.update_layout(**plotly_layout(), height=240,
                    yaxis_tickformat=",.0f", yaxis_tickprefix="₹",
                    margin=dict(l=0, r=0, t=8, b=0))
                st.plotly_chart(_eq_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.markdown(skeleton_card(2), unsafe_allow_html=True)
                st.markdown(
                    empty_state("📈", "No equity history yet",
                                "Run signal scans daily to build curve.", ""),
                    unsafe_allow_html=True,
                )

            spacer(12)

            # ── Monthly Returns ───────────────────────────────────────────────
            st.markdown(section_header("Monthly Returns"), unsafe_allow_html=True)
            _monthly = _pa.get("monthly", {})
            if _monthly:
                _mo_items = sorted(_monthly.items())
                _mo_fig = go.Figure(go.Bar(
                    x=[k for k, _ in _mo_items],
                    y=[v for _, v in _mo_items],
                    marker_color=["#00D4AA" if v >= 0 else "#FF4757"
                                  for _, v in _mo_items],
                    hovertemplate="<b>%{x}</b><br>%{y:+.2f}%<extra></extra>",
                ))
                _mo_fig.update_layout(**plotly_layout(), height=160,
                    yaxis_ticksuffix="%",
                    margin=dict(l=0, r=0, t=4, b=0))
                st.plotly_chart(_mo_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.markdown(
                    empty_state("📅", "No monthly return data yet", "Monthly data builds after the first EOD snapshot."),
                    unsafe_allow_html=True,
                )

            spacer(12)

            # ── Trade Timeline ────────────────────────────────────────────────
            st.markdown(section_header("Trade Timeline",
                                       count=f"{len(_pp_exits)} closed"), unsafe_allow_html=True)
            if _pp_exits:
                for _ex in _pp_exits[:12]:
                    _ex_pnl  = float(_ex.get("net_pnl") or 0)
                    _ex_rsn  = _ex.get("exit_reason", "—")
                    _ex_sym  = _ex.get("symbol", "?")
                    _ex_pct  = float(_ex.get("pnl_pct") or 0)
                    _ex_r    = _ex.get("r_multiple")
                    _ex_date = str(_ex.get("exit_date", ""))[:10]
                    _ex_bars = _ex.get("bars_held") or _ex.get("hold_days")
                    _r_lbl   = f" · {_ex_r:+.1f}R" if _ex_r is not None else ""
                    _bars_lbl = f" · {_ex_bars}d" if _ex_bars else ""
                    signal_row(
                        f"{_ex_sym}",
                        f'{"+" if _ex_pnl>=0 else ""}&#8377;{abs(_ex_pnl):,.0f} '
                        f'({_ex_pct:+.1f}%{_r_lbl}){_bars_lbl} · {_ex_rsn}',
                        "c-green" if _ex_pnl > 0 else "c-red",
                    )
            else:
                st.markdown(
                    empty_state("📋", "No closed trades yet",
                                "Exits appear here after stop/target hits.", ""),
                    unsafe_allow_html=True,
                )

        with _ov_r:
            # ── Performance KPIs (glass panel) ────────────────────────────────
            st.markdown(section_header("Performance"), unsafe_allow_html=True)
            _perf_rows = [
                ("Total Trades",   str(_pp_tot_tr),                  ""),
                ("Win Rate",       f"{_pp_wr:.1f}%",                  "gain" if _pp_wr>=50 else "warn"),
                ("Profit Factor",  _pp_pf_str,                        "gain" if (_pp_pf or 0)>=1.5 else "warn"),
                ("Expectancy",     f"{_pp_exp:+.2f}%/trade",          "gain" if _pp_exp>=0 else "loss"),
                ("Avg R",          f"{_pp_avgr:.2f}R",                ""),
                ("Sharpe Ratio",   f"{_pp_sharpe:.2f}",               "gain" if _pp_sharpe>=1 else ""),
                ("Sortino",        f"{float(_pp_stats.get('sortino') or 0):.2f}", ""),
                ("Max Drawdown",   f"{_pp_dd:.1f}%",                  "loss"),
                ("Avg Hold",       f"{float(_pp_stats.get('avg_hold_days') or 0):.1f}d", ""),
            ]
            for _lbl, _val, _css in _perf_rows:
                signal_row(_lbl, _val, _css)

            spacer(12)

            # ── Win/Loss donut ────────────────────────────────────────────────
            _n_wins = int(_pp_stats.get("wins") or 0)
            _n_loss = int(_pp_stats.get("losses") or 0)
            if _n_wins + _n_loss > 0:
                _pie = go.Figure(go.Pie(
                    labels=["Wins", "Losses"],
                    values=[_n_wins, _n_loss],
                    hole=0.6,
                    marker_colors=["#00D4AA", "#FF4757"],
                    textinfo="label+percent",
                    textfont=dict(size=10, color="#E2E8F0"),
                    hovertemplate="%{label}: %{value}<extra></extra>",
                ))
                _pie.update_layout(**plotly_layout(), height=180,
                    annotations=[dict(
                        text=f'<b>{_pp_wr:.0f}%</b>',
                        font=dict(size=20, color="#E2E8F0"),
                        showarrow=False,
                    )],
                    margin=dict(l=0, r=0, t=0, b=0))
                st.plotly_chart(_pie, use_container_width=True,
                                config={"displayModeBar": False})

            spacer(12)

            # ── Recent paper alerts ───────────────────────────────────────────
            st.markdown(section_header("Paper Alerts"), unsafe_allow_html=True)
            _pp_alerts = _pa.get("alerts", []) or _pp_risk.get("warnings", [])
            if _pp_alerts:
                for _al in (_pp_alerts if isinstance(_pp_alerts[0], str)
                            else [a.get("message", str(a)) for a in _pp_alerts])[:5]:
                    warn_card(str(_al))
            else:
                st.markdown(
                    empty_state("🛡️", "No active alerts", "All paper-trading limits are within range."),
                    unsafe_allow_html=True,
                )

    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 2 — POSITIONS
    # ══════════════════════════════════════════════════════════════════════════
    with _pt2:
        _pos_l, _pos_r = st.columns([3, 2], gap="large")

        with _pos_l:
            st.markdown(
                section_header("Open Positions",
                               count=f"{len(_pp_positions)} / {_pp_risk.get('max_positions',12)}"),
                unsafe_allow_html=True,
            )

            if not _pp_positions:
                st.markdown(skeleton_card(3), unsafe_allow_html=True)
                st.markdown(
                    empty_state("📋", "No open paper positions",
                                "Run a signal scan to generate entries.", ""),
                    unsafe_allow_html=True,
                )
            else:
                for _p in _pp_positions:
                    _sym   = _p.get("symbol", "?")
                    _entry = float(_p.get("entry_price") or 0)
                    _last  = float(_p.get("last_price") or _entry)
                    _upnl  = float(_p.get("unrealised_pnl") or 0)
                    _upct  = float(_p.get("unrealised_pct") or 0)
                    _qty   = int(_p.get("shares_open") or 0)
                    _stop  = float(_p.get("stop_loss") or 0)
                    _t1    = float(_p.get("target_1") or 0)
                    _t2    = float(_p.get("target_2") or 0)
                    _score = int(_p.get("score") or 50)
                    _setup = _p.get("setup_type") or ""
                    _sect  = _p.get("sector") or ""

                    # Entry date → days held
                    try:
                        _p_days = (datetime.datetime.now() -
                            datetime.datetime.strptime(
                                str(_p.get("entry_date",""))[:10], "%Y-%m-%d")).days
                    except Exception:
                        _p_days = 0

                    # Status
                    _p_near_s = _stop and _last and _last <= _stop * 1.03
                    _p_near_t = _t1 and _last and _last >= _t1 * 0.97
                    _p_status = ("AT RISK" if _p_near_s else
                                 "NEAR T1" if _p_near_t else "ACTIVE")
                    _p_border = ("var(--loss)" if _p_near_s else
                                 "var(--gain)" if _p_near_t else "var(--border-accent)")

                    st.markdown(
                        position_card(
                            symbol=_sym, score=_score,
                            entry=_entry, cmp=_last,
                            stop=_stop, t1=_t1, t2=_t2,
                            qty=_qty, days_held=_p_days,
                            pnl=_upnl, pnl_pct=_upct,
                            sector=_sect, setup=_setup,
                            status_text=_p_status,
                            border_color=_p_border,
                        ),
                        unsafe_allow_html=True,
                    )

        with _pos_r:
            # ── Closed trade journal ──────────────────────────────────────────
            st.markdown(section_header("Closed Trades",
                                       count=str(len(_pp_exits))), unsafe_allow_html=True)
            if _pp_exits:
                for _ex in _pp_exits[:15]:
                    _ex_pnl = float(_ex.get("net_pnl") or 0)
                    _ex_pct = float(_ex.get("pnl_pct") or 0)
                    _ex_r   = _ex.get("r_multiple")
                    _ex_rsn = _ex.get("exit_reason", "—")
                    _ex_d   = str(_ex.get("exit_date",""))[:10]
                    _r_str  = f" {_ex_r:+.1f}R" if _ex_r is not None else ""
                    signal_row(
                        f'{_ex.get("symbol","?")} <span style="font-size:9px;'
                        f'color:var(--text-muted)">{_ex_d}</span>',
                        f'{"+" if _ex_pnl>=0 else ""}&#8377;{abs(_ex_pnl):,.0f} '
                        f'({_ex_pct:+.1f}%{_r_str})',
                        "c-green" if _ex_pnl > 0 else "c-red",
                    )
            else:
                st.markdown(
                    empty_state("📒", "No closed trades", "Exits appear here.", ""),
                    unsafe_allow_html=True,
                )

    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 3 — SIGNALS
    # ══════════════════════════════════════════════════════════════════════════
    with _pt3:
        st.markdown(section_header("Today's Signals"), unsafe_allow_html=True)

        try:
            _sigs = _load_paper_signals()
        except Exception:
            _sigs = []

        _sig_l, _sig_r = st.columns([1, 5])
        with _sig_l:
            if st.button("⟳ Refresh", key="paper_refresh_signals",
                         use_container_width=True):
                _load_paper_signals.clear()
                _load_paper_portfolio.clear()
                _load_paper_analytics.clear()
                st.rerun()

        spacer(8)

        if not _sigs:
            st.markdown(
                empty_state("📡", "No signals today",
                            "Run: python3 paper_scheduler.py scan", ""),
                unsafe_allow_html=True,
            )
        else:
            _buy_sigs  = [s for s in _sigs if s.get("action") == "BUY"]
            _skip_sigs = [s for s in _sigs if s.get("action") == "SKIP"]

            st.markdown(glass_panel(kpi_strip([
                {"label": "Scanned",  "value": str(len(_sigs))},
                {"label": "BUY",      "value": f'<span style="color:var(--gain)">{len(_buy_sigs)}</span>'},
                {"label": "Skipped",  "value": str(len(_skip_sigs))},
                {"label": "Hit Rate", "value": f"{len(_buy_sigs)/len(_sigs)*100:.0f}%"
                                               if _sigs else "—"},
            ])), unsafe_allow_html=True)

            spacer(12)

            if _buy_sigs:
                st.markdown(section_header("BUY Signals",
                                           count=str(len(_buy_sigs))), unsafe_allow_html=True)
                for _sig in _buy_sigs:
                    _s_score = int(_sig.get("score") or 0)
                    _s_conf  = int(_sig.get("confidence") or 0)
                    _s_sym   = _sig.get("symbol", "?")
                    _s_sec   = _sig.get("sector") or ""
                    _s_setup = _sig.get("setup_type") or ""
                    _s_rr    = float(_sig.get("rr_ratio") or 0)
                    _s_entry = float(_sig.get("entry_high") or 0)
                    _s_stop  = float(_sig.get("stop_loss") or 0)
                    _s_t1    = float(_sig.get("target_1") or 0)
                    _s_t2    = float(_sig.get("target_2") or 0)
                    st.markdown(
                        position_card(
                            symbol=_s_sym, score=_s_score,
                            entry=_s_entry, cmp=0,
                            stop=_s_stop, t1=_s_t1, t2=_s_t2,
                            qty=0, days_held=0,
                            pnl=0, pnl_pct=0,
                            sector=_s_sec, setup=_s_setup,
                            status_text=f"CONF {_s_conf}%",
                            ai_thesis=f"R:R {_s_rr:.1f} · {_sig.get('market_regime','—')}",
                            border_color="var(--gain)",
                        ),
                        unsafe_allow_html=True,
                    )

            if _skip_sigs:
                spacer(8)
                with st.expander(f"Skipped ({len(_skip_sigs)})", expanded=False):
                    for _sk in _skip_sigs[:20]:
                        signal_row(
                            _sk.get("symbol","?"),
                            f'Score {_sk.get("score",0)} · {_sk.get("skip_reason","—")}',
                            "c-dim",
                        )

    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 4 — ANALYTICS
    # ══════════════════════════════════════════════════════════════════════════
    with _pt4:
        _an_l, _an_r = st.columns(2, gap="large")

        with _an_l:
            # Exit reason breakdown
            st.markdown(section_header("Exit Breakdown"), unsafe_allow_html=True)
            _exit_reasons = _pa.get("exits_by_reason", [])
            if _exit_reasons:
                _er_df  = pd.DataFrame(_exit_reasons)
                _er_fig = go.Figure(go.Bar(
                    x=_er_df.get("count", []),
                    y=_er_df.get("reason", []),
                    orientation="h",
                    marker_color="#7C6EFA",
                    hovertemplate="%{y}<br>Count: %{x}<extra></extra>",
                ))
                _er_fig.update_layout(**plotly_layout(), height=200,
                    margin=dict(l=0,r=0,t=4,b=0))
                st.plotly_chart(_er_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.markdown(
                    empty_state("📊", "No exit data yet", "", ""),
                    unsafe_allow_html=True,
                )

            spacer(12)

            # Sector performance
            st.markdown(section_header("Sector Performance"), unsafe_allow_html=True)
            _sector_perf = _pa.get("sectors", [])
            if _sector_perf:
                for _sp in _sector_perf[:8]:
                    _sp_wr  = float(_sp.get("win_rate") or 0)
                    _sp_pnl = float(_sp.get("total_pnl") or 0)
                    _sp_css = "c-green" if _sp_wr >= 55 else ("c-amber" if _sp_wr >= 40 else "c-red")
                    signal_row(
                        f'{_sp["sector"]} ({_sp.get("trades",0)}T)',
                        f'{_sp_wr:.0f}% win · &#8377;{_sp_pnl:+,.0f}',
                        _sp_css,
                    )
            else:
                st.markdown(
                    empty_state("🏷️", "No sector data yet", "Sector analytics will appear after more closed trades."),
                    unsafe_allow_html=True,
                )

        with _an_r:
            # Setup performance
            st.markdown(section_header("Setup Performance"), unsafe_allow_html=True)
            _setup_perf = _pa.get("setups", [])
            if _setup_perf:
                for _sp2 in _setup_perf[:8]:
                    _s2_wr  = float(_sp2.get("win_rate") or 0)
                    _s2_r   = float(_sp2.get("avg_r") or 0)
                    _s2_css = "c-green" if _s2_wr >= 55 else "c-amber"
                    signal_row(
                        f'{_sp2.get("setup","?")} ({_sp2.get("trades",0)}T)',
                        f'{_s2_wr:.0f}% · {_s2_r:.2f}R',
                        _s2_css,
                    )
            else:
                st.markdown(
                    empty_state("🧩", "No setup data yet", "Setup analytics will appear after more closed trades."),
                    unsafe_allow_html=True,
                )

            spacer(12)

            # P&L distribution (bar chart of pnl_pct bins)
            st.markdown(section_header("P&L Distribution"), unsafe_allow_html=True)
            _pnl_dist = _pa.get("pnl_distribution", [])
            if _pnl_dist:
                _pd_fig = go.Figure(go.Bar(
                    x=[d["bin"] for d in _pnl_dist],
                    y=[d["count"] for d in _pnl_dist],
                    marker_color=["#00D4AA" if d.get("positive") else "#FF4757"
                                  for d in _pnl_dist],
                    hovertemplate="%{x}<br>%{y} trades<extra></extra>",
                ))
                _pd_fig.update_layout(**plotly_layout(), height=180,
                    margin=dict(l=0,r=0,t=4,b=0))
                st.plotly_chart(_pd_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.markdown(
                    '<p style="font-size:11px;color:var(--text-muted);">'
                    'Distribution builds after 10+ trades.</p>',
                    unsafe_allow_html=True,
                )

            spacer(12)

            # Signal accuracy
            _sig_acc = _pa.get("signal_acc", {})
            if _sig_acc.get("total_buy_signals", 0) > 0:
                st.markdown(section_header("Signal Accuracy"), unsafe_allow_html=True)
                st.markdown(kpi_strip([
                    {"label": "Buy Signals", "value": str(_sig_acc.get("total_buy_signals",0))},
                    {"label": "Executed",    "value": str(_sig_acc.get("executed",0))},
                    {"label": "Accuracy",    "value": f'{_sig_acc.get("signal_accuracy",0):.1f}%'},
                ]), unsafe_allow_html=True)

    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 5 — RISK & LEARNING
    # ══════════════════════════════════════════════════════════════════════════
    with _pt5:
        _rk_l, _rk_r = st.columns(2, gap="large")

        with _rk_l:
            st.markdown(section_header("Risk Gauges"), unsafe_allow_html=True)
            _rk          = _pp_risk
            _risk_pct    = float(_rk.get("risk_pct") or 0)
            _deploy_pct  = float(_rk.get("deployed_pct") or 0)
            _risk_max    = 9.0
            _dep_max     = 80.0

            _g1, _g2, _g3 = st.columns(3)
            with _g1:
                st.markdown(
                    risk_gauge(min(100, int(_risk_pct / _risk_max * 100)), "Risk"),
                    unsafe_allow_html=True,
                )
            with _g2:
                st.markdown(
                    risk_gauge(min(100, int(_deploy_pct / _dep_max * 100)), "Capital"),
                    unsafe_allow_html=True,
                )
            with _g3:
                _slots_used = _pp_npos
                _slots_max  = int(_rk.get("max_positions") or 12)
                st.markdown(
                    risk_gauge(min(100, int(_slots_used / max(_slots_max, 1) * 100)), "Slots"),
                    unsafe_allow_html=True,
                )

            spacer(12)
            st.markdown(section_header("Sector Exposure"), unsafe_allow_html=True)
            _sec_exp = _rk.get("sector_exposure", {})
            if _sec_exp:
                st.markdown(sector_bars(_sec_exp), unsafe_allow_html=True)
            else:
                st.markdown(
                    empty_state("🧭", "No sector exposure yet", "Open positions are required to calculate exposure."),
                    unsafe_allow_html=True,
                )

            spacer(12)
            _rk_warns = _rk.get("warnings", [])
            if _rk_warns:
                for _w in _rk_warns:
                    warn_card(f"&#9888; {_w}")
            else:
                st.markdown(
                    alert_row("Risk Status", "All limits within range", "gain"),
                    unsafe_allow_html=True,
                )

        with _rk_r:
            st.markdown(section_header("Learning Engine"), unsafe_allow_html=True)
            _learning = _pa.get("learning", [])
            if _learning:
                for _li in _learning[:15]:
                    _li_wr  = float(_li.get("win_rate") or 0)
                    _li_lbl = _li.get("label", "")
                    _li_pnl = float(_li.get("avg_pnl") or 0)
                    _li_n   = int(_li.get("trades") or 0)
                    signal_row(
                        _li_lbl,
                        f"{_li_wr:.0f}% · {_li_n}T · &#8377;{_li_pnl:+,.0f} avg",
                        "c-green" if _li_wr >= 60 else "c-amber" if _li_wr >= 45 else "c-red",
                    )
            else:
                st.markdown(
                    empty_state("🤖", "Learning engine inactive",
                                "Activates after 5+ completed trades.", ""),
                    unsafe_allow_html=True,
                )

            spacer(12)
            # Risk rules reference
            st.markdown(section_header("Risk Rules"), unsafe_allow_html=True)
            try:
                from paper_engine import PAPER_CAPITAL as _PC
                from paper_risk import PAPER_RULES as _PR
                from broker_safety import DAILY_LOSS_LIMIT_PCT as _DLP, MAX_CONSECUTIVE_LOSSES as _MCL
                _rules = [
                    ("Score ≥",        str(_PR.get("min_score","—"))),
                    ("Confidence ≥",   f'{_PR.get("min_confidence","—")}%'),
                    ("R:R ≥",          str(_PR.get("min_rr","—"))),
                    ("Max positions",  str(_PR.get("max_positions","—"))),
                    ("Risk/trade",     f'{_PR.get("max_risk_pct","—")}%'),
                    ("Daily loss halt",f'-{_DLP}%'),
                    ("Consec pause",   f'{_MCL} losses'),
                    ("Capital",        f'&#8377;{int(_PC):,}'),
                ]
                for _rl, _rv in _rules:
                    signal_row(_rl, _rv)
            except Exception:
                st.caption("Risk rules unavailable.")

    # ══════════════════════════════════════════════════════════════════════════
    # SUB-TAB 6 — ROTATION
    # ══════════════════════════════════════════════════════════════════════════
    with _pt6:
        st.markdown(section_header("Rotation Advisor"), unsafe_allow_html=True)
        st.markdown(
            '<p style="font-size:11px;color:var(--text-muted);margin:-4px 0 12px">'
            'Advisory only — no trades placed. Shows which positions could be rotated for a better setup.</p>',
            unsafe_allow_html=True,
        )

        _rot_col, _ = st.columns([1, 5])
        if _rot_col.button("⟳ Refresh", key="btn_rotation_refresh",
                           use_container_width=True):
            _load_rotation_advice.clear()
            st.rerun()

        try:
            _ranked, _recs = _load_rotation_advice()
        except Exception:
            _ranked, _recs = [], []

        if not _ranked:
            st.markdown(
                empty_state("🔄", "No open positions to analyse",
                            "Run a signal scan first.", ""),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(section_header("Portfolio Health Ranking"), unsafe_allow_html=True)
            for _ri, _r in enumerate(_ranked, 1):
                _wk   = _r["weakness_score"]
                _wkv  = "loss" if _wk >= 25 else "warn" if _wk >= 12 else "gain"
                _pnls = f'+{_r["pnl_pct"]}%' if _r["pnl_pct"] >= 0 else f'{_r["pnl_pct"]}%'
                _rrs  = f'Rem R:R {_r["remaining_rr"]:.1f} · ' if _r.get("remaining_rr") else ""
                _scs  = (f'Score {_r["entry_score"]}→{_r["current_score"]}'
                         if _r.get("current_score") else f'Score {_r["entry_score"]}')
                st.markdown(
                    alert_row(
                        f'{_ri}. {_r["symbol"]} · {_r["days_held"]}d · {_rrs}{_scs}',
                        f'{_pnls} · Weakness {_wk}/40'
                        + (" ✅T1" if _r.get("t1_hit") else ""),
                        _wkv,
                    ),
                    unsafe_allow_html=True,
                )

            spacer(16)
            st.markdown(section_header("Recommendations",
                                       count=str(len(_recs))), unsafe_allow_html=True)
            if not _recs:
                st.markdown(
                    alert_row("Status",
                              "No rotation needed — hold existing positions",
                              "gain"),
                    unsafe_allow_html=True,
                )
            else:
                for _rec in _recs:
                    _rs   = _rec["rotation_score"]
                    _rlbl = _rec["label"]
                    _rv   = "loss" if _rlbl == "Strong Rotate" else "warn"
                    _icon = "🔴" if _rlbl == "Strong Rotate" else "🟡"
                    with st.expander(
                        f"{_icon} [{_rs}/100] {_rlbl} · "
                        f"Exit {_rec['existing_symbol']} → {_rec['new_symbol']}",
                        expanded=_rs >= 75,
                    ):
                        st.markdown(bar("Rotation Strength", _rs, 100,
                                        "var(--loss)" if _rv=="loss" else "var(--warn)"),
                                    unsafe_allow_html=True)
                        spacer(8)
                        _rc_l, _rc_r = st.columns(2)
                        with _rc_l:
                            st.markdown(
                                f'**Exit:** `{_rec["existing_symbol"]}` · Score {_rec["pos_score"]} '
                                f'· {_rec.get("days_held","?")}d held'
                            )
                        with _rc_r:
                            st.markdown(
                                f'**Enter:** `{_rec["new_symbol"]}` · Score {_rec["opp_score"]} '
                                f'· R:R {_rec.get("opp_rr",0):.1f}'
                            )
                        if _rec.get("summary"):
                            st.markdown(f'**Summary:** {_rec["summary"]}')
                        for _rf in (_rec.get("reasons_for") or []):
                            st.markdown(f"- {_rf}")
                        warn_card("&#9888; Advisory only — no trade has been placed.")


# ════════════════════════════════════════════════════════════════════════════════
# TAB 9 — OPTIONS  (paper options book + OI confluence)
# ════════════════════════════════════════════════════════════════════════════════
with tab_options:
    st.markdown(section_header("Options Paper Trading"), unsafe_allow_html=True)
    st.caption(
        "PAPER ONLY — isolated ₹2,00,000 options book. Live option quotes are "
        "cached and may be unavailable when the broker session is throttled/expired."
    )

    try:
        _opt_book = _load_options_book() or {}
        _opt_state = _opt_book.get("state") or {}
        _opt_positions = _opt_book.get("positions") or []
        _opt_closed = _opt_book.get("closed") or []
    except Exception:
        _opt_book, _opt_state, _opt_positions, _opt_closed = {}, {}, [], []
        st.warning("Options paper book is temporarily unavailable.")

    _opt_contracts = _options_contract_key(_opt_positions)
    _opt_price_note = ""
    _opt_mtm = []
    if _opt_contracts:
        _quote_pack = _load_options_price_map(_opt_contracts)
        _price_map = (_quote_pack or {}).get("prices") or {}
        if (_quote_pack or {}).get("error"):
            _opt_price_note = "Live option quotes unavailable — broker may be throttled/expired."
        elif not _price_map:
            _opt_price_note = "Live option quotes unavailable — showing debit/cost basis only."
        else:
            _mtm_pack = _load_options_book_mtm(tuple(sorted(_price_map.items())))
            _opt_state = (_mtm_pack or {}).get("state") or _opt_state
            _opt_mtm = (_mtm_pack or {}).get("mtm") or []

    _mtm_by_id = {m.get("position_id"): m for m in _opt_mtm if isinstance(m, dict)}
    _opt_initial = float(_opt_state.get("initial_capital") or 200000)
    _opt_cash = float(_opt_state.get("cash") or 0)
    _opt_cost = float(_opt_state.get("cost_basis") or 0)
    _opt_pos_val = float(_opt_state.get("positions_value") or 0)
    _opt_unreal = float(_opt_state.get("unrealized_pnl") or 0)
    _opt_real = float(_opt_state.get("realized_pnl") or 0)
    _opt_total = float(_opt_state.get("total_value") or (_opt_cash + _opt_pos_val))
    _opt_ret = _opt_state.get("return_pct")
    if _opt_ret is None:
        _opt_ret = _opt_state.get("total_return_pct")
    _opt_ret = float(_opt_ret or 0)
    _opt_marked = bool(_opt_state.get("marked_to_market"))

    _opt_cells = [
        {"label": "Book Type", "value": "PAPER", "sub": "No live money"},
        {"label": "Capital", "value": inr(_opt_initial)},
        {"label": "Cash", "value": inr(_opt_cash)},
        {"label": "Open Positions", "value": str(int(_opt_state.get("open_positions") or len(_opt_positions)))},
        {"label": "Cost Basis", "value": inr(_opt_cost)},
        {"label": "Unrealized P&L", "value": inr(_opt_unreal),
         "sub": "MTM" if _opt_marked else "cost basis"},
        {"label": "Realized P&L", "value": inr(_opt_real)},
        {"label": "Total Value", "value": inr(_opt_total)},
        {"label": "Return", "value": f"{_opt_ret:+.2f}%"},
    ]
    st.markdown(glass_panel(
        '<div style="font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        'color:var(--text-muted);font-family:var(--font-mono);margin-bottom:12px;'
        'font-weight:600">&#9679; Options PAPER Book &nbsp;·&nbsp; Net P&amp;L includes charges</div>'
        + kpi_strip(_opt_cells),
        glow_color=("rgba(0,212,170,.08)" if (_opt_real + _opt_unreal) >= 0 else "rgba(255,71,87,.08)"),
    ), unsafe_allow_html=True)
    if _opt_price_note:
        warn_card(_opt_price_note)

    spacer(12)
    _ot_book, _ot_scan, _ot_walls, _ot_hist = st.tabs(
        ["Book", "OI Confluence", "OI Walls", "Trade History"]
    )

    with _ot_book:
        st.markdown(section_header("Open Option Positions", count=str(len(_opt_positions))),
                    unsafe_allow_html=True)
        if _opt_positions:
            st.dataframe(
                pd.DataFrame(_options_positions_rows(_opt_positions, _mtm_by_id)),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Debit Paid": st.column_config.NumberColumn(format="₹%.2f"),
                    "Current Value": st.column_config.NumberColumn(format="₹%.2f"),
                    "Unrealized P&L": st.column_config.NumberColumn(format="₹%.2f"),
                    "Unrealized %": st.column_config.NumberColumn(format="%.2f%%"),
                    "Max Profit": st.column_config.NumberColumn(format="₹%.2f"),
                    "Breakeven": st.column_config.NumberColumn(format="₹%.2f"),
                    "Target": st.column_config.NumberColumn(format="₹%.2f"),
                    "Stop": st.column_config.NumberColumn(format="₹%.2f"),
                },
            )
            st.caption("Targets/stops are premium values from the paper strategy engine.")
        else:
            st.markdown(
                empty_state("🧪", "No open option paper positions",
                            "The options book is fresh or all strategies are closed.", ""),
                unsafe_allow_html=True,
            )

    with _ot_scan:
        st.markdown(section_header("NIFTY / BANKNIFTY OI Confluence"),
                    unsafe_allow_html=True)
        with st.spinner("Loading cached options OI scan…"):
            _opt_surface = _load_options_surface(("NIFTY", "BANKNIFTY"), "NIFTY") or {}
        _opt_scans = _opt_surface.get("scans") or []
        _scan_ok = [s for s in _opt_scans if not s.get("error")]
        _scan_bad = [s for s in _opt_scans if s.get("error")]
        for _bad in _scan_bad:
            st.warning(
                f"{_bad.get('symbol') or 'Options'}: data unavailable — {_bad.get('error')}"
            )

        if _scan_ok:
            st.dataframe(
                pd.DataFrame(_options_scan_summary_rows(_scan_ok)),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Spot": st.column_config.NumberColumn(format="%.2f"),
                    "ATM": st.column_config.NumberColumn(format="%.0f"),
                    "PCR": st.column_config.NumberColumn(format="%.3f"),
                    "Call OI": st.column_config.NumberColumn(format="%.0f"),
                    "Call Ratio": st.column_config.NumberColumn(format="%.2f"),
                    "Put OI": st.column_config.NumberColumn(format="%.0f"),
                    "Put Ratio": st.column_config.NumberColumn(format="%.2f"),
                },
            )
            _match_rows = _options_match_rows(_scan_ok)
            spacer(8)
            st.markdown(section_header("S/R × OI Matches", count=str(len(_match_rows))),
                        unsafe_allow_html=True)
            if _match_rows:
                st.dataframe(
                    pd.DataFrame(_match_rows),
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Level": st.column_config.NumberColumn(format="%.2f"),
                        "Strike": st.column_config.NumberColumn(format="%.0f"),
                        "OI": st.column_config.NumberColumn(format="%.0f"),
                        "OI Ratio": st.column_config.NumberColumn(format="%.2f"),
                        "Gap %": st.column_config.NumberColumn(format="%.2f%%"),
                    },
                )
            else:
                st.info("No confluence matches in the cached scan. This is not a data outage.")
        elif not _scan_bad:
            st.info("No cached options scan results yet.")

        spacer(12)
        _wide_kind = st.selectbox("Wider scan universe", ["stock", "index"], key="opt_wide_kind")
        _wide_limit = st.slider("Max underlyings", 5, 40, 20, 5, key="opt_wide_limit")
        if st.button("Scan wider F&O list", key="opt_wide_scan", use_container_width=True):
            with st.spinner("Running explicit wider options scan…"):
                _wide = _load_options_wide_scan(_wide_kind, _wide_limit)
            _wide_bad = [s for s in (_wide or []) if s.get("error")]
            for _bad in _wide_bad[:3]:
                st.warning(
                    f"{_bad.get('symbol') or 'F&O'}: data unavailable — {_bad.get('error')}"
                )
            _wide_ok = [s for s in (_wide or []) if not s.get("error")]
            if _wide_ok:
                st.dataframe(
                    pd.DataFrame(_options_scan_summary_rows(_wide_ok)),
                    use_container_width=True,
                    hide_index=True,
                )
            elif not _wide_bad:
                st.info("Wider scan completed with no confluence candidates.")

    with _ot_walls:
        st.markdown(section_header("OI Wall Visualisation"), unsafe_allow_html=True)
        _walls = (_opt_surface or {}).get("walls") if "_opt_surface" in locals() else None
        if _walls is None:
            _walls = (_load_options_surface(("NIFTY", "BANKNIFTY"), "NIFTY") or {}).get("walls") or {}
        if (_walls or {}).get("error"):
            st.warning(f"OI wall chart data unavailable — {_walls.get('error')}")
        else:
            _wall_fig = _options_wall_figure(_walls)
            if _wall_fig is not None:
                _cw = (_walls or {}).get("call_wall") or {}
                _pw = (_walls or {}).get("put_wall") or {}
                _wc1, _wc2, _wc3, _wc4 = st.columns(4)
                _wc1.metric("Underlying", (_walls or {}).get("underlying") or "NIFTY")
                _wc2.metric("Spot", f"{float((_walls or {}).get('spot') or 0):,.2f}")
                _wc3.metric("Call Wall", f"{_cw.get('strike') or '—'}",
                            f"ratio {_cw.get('ratio') or '—'}")
                _wc4.metric("Put Wall", f"{_pw.get('strike') or '—'}",
                            f"ratio {_pw.get('ratio') or '—'}")
                st.plotly_chart(_wall_fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.info("OI wall strikes are unavailable; not treating this as a no-signal condition.")

    with _ot_hist:
        st.markdown(section_header("Closed Option Trades", count=str(len(_opt_closed))),
                    unsafe_allow_html=True)
        st.caption("Gross and net P&L are both shown because option charges materially affect results.")
        if _opt_closed:
            st.dataframe(
                pd.DataFrame(_options_history_rows(_opt_closed)),
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Gross P&L": st.column_config.NumberColumn(format="₹%.2f"),
                    "Net P&L": st.column_config.NumberColumn(format="₹%.2f"),
                    "Charges": st.column_config.NumberColumn(format="₹%.2f"),
                },
            )
        else:
            st.markdown(
                empty_state("📜", "No closed option trades yet",
                            "Closed spreads and long options will appear here with charges.", ""),
                unsafe_allow_html=True,
            )


# ════════════════════════════════════════════════════════════════════════════════
# TAB 10 — MARKET INTELLIGENCE
# ════════════════════════════════════════════════════════════════════════════════
with tab_intel:
    if not _STREAMLIT_MOCKED:
        from tab_market_intel import render_market_intel_tab
        render_market_intel_tab()

# ════════════════════════════════════════════════════════════════════════════════
# TAB 10 — INTRADAY ENTRY ASSISTANT
# ════════════════════════════════════════════════════════════════════════════════
with tab_intraday:
    if not _STREAMLIT_MOCKED:
        st.session_state["active_tab"] = "Intraday"
        render_intraday_tab()

# ════════════════════════════════════════════════════════════════════════════════
# TAB 11 — VOLUME SPIKE ALERTS
# ════════════════════════════════════════════════════════════════════════════════
with tab_alerts:
    if not _STREAMLIT_MOCKED:
        render_alerts_tab()

# ════════════════════════════════════════════════════════════════════════════════
# TAB — MUTUAL FUND PORTFOLIO
# ════════════════════════════════════════════════════════════════════════════════
with tab_mf:
    _mf = {}
    with st.spinner("Loading mutual fund NAVs… (first load ~15s)"):
        try:
            _mf = _load_mf() or {}
        except Exception:
            st.warning("Mutual fund data is temporarily unavailable.")

    _mf_funds      = _mf.get("funds") or []
    _mf_invested   = float(_mf.get("total_invested") or 0)
    _mf_current    = float(_mf.get("total_current") or 0)
    _mf_pnl        = float(_mf.get("total_pnl") or 0)
    _mf_pnl_pct    = float(_mf.get("total_pnl_pct") or 0)
    _mf_sip        = float(_mf.get("monthly_sip") or 0)
    _mf_nav_date   = _mf.get("nav_date", "—")
    _mf_err        = _mf.get("error")

    if _mf_err:
        warn_card(f"⚠ NAV fetch issue: {_mf_err}")

    # ── Hero ──────────────────────────────────────────────────────────────────
    st.markdown(
        glass_panel(
            kpi_strip([
                {"label": "INVESTED",    "value": inr(_mf_invested),  "sub": "total cost"},
                {"label": "CURRENT",     "value": inr(_mf_current),   "sub": f"NAV: {_mf_nav_date}"},
                {"label": "TOTAL P&L",   "value": inr(_mf_pnl),       "sub": pct(_mf_pnl_pct),
                 "css": "c-gain" if _mf_pnl >= 0 else "c-loss"},
                {"label": "RETURN",      "value": pct(_mf_pnl_pct),   "css": "c-gain" if _mf_pnl_pct >= 0 else "c-loss"},
                {"label": "MONTHLY SIP", "value": inr(_mf_sip),       "sub": "auto-invest"},
                {"label": "FUNDS",       "value": str(len(_mf_funds)), "sub": "active"},
            ])
        ),
        unsafe_allow_html=True,
    )
    spacer(8)

    spacer(8)

    if not _mf_funds:
        st.markdown(empty_state("💼", "No MF Holdings", "Check mf_tracker.py configuration."), unsafe_allow_html=True)
    else:
        # ── Fund cards ────────────────────────────────────────────────────────
        st.markdown(section_header("Fund Holdings"), unsafe_allow_html=True)
        spacer(8)

        for _f in _mf_funds:
            _fn       = _f.get("name", "—")
            _finv     = float(_f.get("invested") or 0)
            _fcur     = float(_f.get("current_value") or 0)
            _fpnl     = float(_f.get("pnl") or 0)
            _fpnl_pct = float(_f.get("pnl_pct") or 0)
            _fnav     = float(_f.get("nav") or 0)
            _favg     = float(_f.get("avg_nav") or 0)
            _funits   = float(_f.get("units") or 0)
            _fsip     = float(_f.get("sip_amount") or 0)
            _fstale   = _f.get("nav_stale", False)
            _fpnl_clr = "var(--gain)" if _fpnl >= 0 else "var(--loss)"
            _fwt      = (_fcur / _mf_current * 100) if _mf_current else 0

            st.markdown(
                f'<div style="background:var(--bg-surface);border:1px solid var(--border);'
                f'border-left:3px solid {"var(--gain)" if _fpnl >= 0 else "var(--loss)"};'
                f'border-radius:10px;padding:14px 18px;margin-bottom:8px">'

                # Fund name + weight
                f'<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">'
                f'<span style="font-weight:700;font-size:14px;color:var(--text-primary)">{_fn}</span>'
                f'<span style="font-size:11px;color:var(--text-muted);font-family:var(--font-mono)">'
                f'{_fwt:.1f}% of portfolio</span>'
                f'</div>'

                # Metrics row
                f'<div style="display:grid;grid-template-columns:repeat(6,1fr);gap:8px">'
                + "".join(
                    f'<div style="text-align:center;padding:6px;background:var(--bg-base);border-radius:6px">'
                    f'<div style="font-size:12px;font-weight:700;color:{vc};font-family:var(--font-mono)">{vv}</div>'
                    f'<div style="font-size:10px;color:var(--text-muted);margin-top:2px;text-transform:uppercase">{vl}</div>'
                    f'</div>'
                    for vl, vv, vc in [
                        ("Invested",  inr(_finv),               "var(--text-secondary)"),
                        ("Current",   inr(_fcur),               "var(--text-primary)"),
                        ("P&L",       inr(_fpnl),               _fpnl_clr),
                        ("Return",    pct(_fpnl_pct),           _fpnl_clr),
                        ("NAV",       f"₹{_fnav:.2f}" + (" ⚠" if _fstale else ""), "var(--warn)" if _fstale else "var(--text-secondary)"),
                        ("Avg NAV",   f"₹{_favg:.2f}",          "var(--text-muted)"),
                    ]
                )
                + f'</div>'

                # Progress bar (weight in portfolio)
                f'<div style="margin-top:10px;display:flex;align-items:center;gap:8px">'
                f'<div style="flex:1;height:4px;background:var(--bg-base);border-radius:2px;overflow:hidden">'
                f'<div style="width:{min(100,_fwt):.1f}%;height:100%;background:{"var(--gain)" if _fpnl>=0 else "var(--loss)"};border-radius:2px"></div>'
                f'</div>'
                f'<span style="font-size:10px;color:var(--text-muted);font-family:var(--font-mono);white-space:nowrap">'
                f'{_funits:.3f} units · SIP ₹{_fsip:,.0f}/mo</span>'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

        spacer(16)

        # ── Allocation bar chart ───────────────────────────────────────────────
        st.markdown(section_header("Allocation"), unsafe_allow_html=True)
        spacer(8)
        _alloc_html = ""
        for _f in sorted(_mf_funds, key=lambda x: float(x.get("current_value") or 0), reverse=True):
            _fw = (float(_f.get("current_value") or 0) / _mf_current * 100) if _mf_current else 0
            _fp = float(_f.get("pnl_pct") or 0)
            _fc = "var(--gain)" if _fp >= 0 else "var(--loss)"
            _alloc_html += (
                f'<div style="display:flex;align-items:center;gap:10px;margin-bottom:6px">'
                f'<div style="font-size:11px;color:var(--text-secondary);width:220px;'
                f'white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_f.get("name","—")}</div>'
                f'<div style="flex:1;height:8px;background:var(--bg-base);border-radius:4px;overflow:hidden">'
                f'<div style="width:{_fw:.1f}%;height:100%;background:{_fc};border-radius:4px"></div></div>'
                f'<div style="font-size:11px;color:{_fc};font-family:var(--font-mono);'
                f'min-width:50px;text-align:right">{pct(_fp)}</div>'
                f'<div style="font-size:11px;color:var(--text-muted);font-family:var(--font-mono);'
                f'min-width:45px;text-align:right">{_fw:.1f}%</div>'
                f'</div>'
            )
        st.markdown(_alloc_html, unsafe_allow_html=True)

# ════════════════════════════════════════════════════════════════════════════════
# TAB 11 — AI COMMAND CENTER
# ════════════════════════════════════════════════════════════════════════════════
with tab_system:

    # ── Load all data (lazy, cached) ──────────────────────────────────────────
    _sys_health  = {}
    _sys_ready   = {}
    _sys_snap    = _load_snapshot_meta()
    _sys_cron    = _load_crontab()
    _sys_md, _sys_dd, _sys_cap = {}, {}, {}
    _sys_paper   = {}
    _sys_opp     = []
    _sys_report  = {}
    _sys_corp     = []

    try:
        _sys_health = _load_health()
    except Exception:
        pass
    try:
        from readiness import get_readiness_report as _grr
        _sys_ready = _grr()
    except Exception:
        pass
    try:
        _sys_md, _sys_dd, _sys_cap = _load_market()
    except Exception:
        pass
    try:
        _sys_paper = _load_paper_analytics()
    except Exception:
        pass
    try:
        _sys_opp = _load_opportunities() or []
    except Exception:
        pass
    try:
        from strategy_report import generate_strategy_report as _gsr
        _sys_report = _gsr(days=7)
    except Exception:
        pass
    try:
        from corp_actions import get_alerts_for_open_trades as _gcorp
        _sys_corp = _gcorp() or []
    except Exception:
        pass

    # ── Derived values ────────────────────────────────────────────────────────
    _sys_overall = _sys_health.get("signal", "—")
    _sys_ready_overall = _sys_ready.get("overall", "—")
    _sys_freshness = _sys_snap.get("freshness", "—")
    _sys_stale = _sys_snap.get("is_stale", False)
    _sys_sym_count = _sys_snap.get("symbol_count", "—")
    _sys_scan_time = _sys_snap.get("scan_time", "—")
    _sys_regime = _sys_md.get("regime", "—") if isinstance(_sys_md, dict) else "—"
    _sys_paper_pnl = (_sys_paper.get("stats") or {}).get("total_pnl", 0)
    _sys_paper_wr  = (_sys_paper.get("stats") or {}).get("win_rate", 0)
    _sys_replay_ev  = (_sys_report.get("replay") or {}).get("expected_value", None)
    _sys_replay_wr  = (_sys_report.get("replay") or {}).get("win_rate_pct", None)
    _sys_replay_pf  = (_sys_report.get("replay") or {}).get("profit_factor", None)

    try:
        from nse_holidays import is_market_open as _imo, get_next_trading_day as _gntd
        _sys_mkt_open = _imo()
        _sys_next_day = _gntd()
    except Exception:
        _sys_mkt_open = None
        _sys_next_day = None

    _sys_overall_kind = (
        "ok" if _sys_overall == "HEALTHY"
        else ("warn" if _sys_overall == "WARNING" else "bad")
    )
    _sys_ready_kind = (
        "ok" if _sys_ready_overall == "PASS"
        else ("warn" if _sys_ready_overall == "WARN" else "bad")
    )

    # ── HERO ─────────────────────────────────────────────────────────────────
    _mkt_txt  = "OPEN" if _sys_mkt_open else "CLOSED"
    _mkt_clr  = "var(--gain)" if _sys_mkt_open else "var(--loss)"
    _mkt_bg   = "var(--gain-bg)" if _sys_mkt_open else "var(--loss-bg)"
    _fresh_clr = "var(--loss)" if _sys_stale else "var(--gain)"

    with st.container():
        st.markdown('<div class="glass-panel" style="padding:16px 20px;margin-bottom:8px">', unsafe_allow_html=True)
        st.markdown(kpi_strip([
            {"label": "SYSTEM",      "value": _sys_overall,        "css": f"c-{'gain' if _sys_overall=='HEALTHY' else 'loss'}"},
            {"label": "READINESS",   "value": _sys_ready_overall,  "css": f"c-{'gain' if _sys_ready_overall=='PASS' else 'warn'}"},
            {"label": "SNAPSHOT",    "value": _sys_freshness,       "css": "c-loss" if _sys_stale else "c-gain"},
            {"label": "UNIVERSE",    "value": str(_sys_sym_count),  "css": "c-text"},
            {"label": "MARKET",      "value": _mkt_txt,             "css": "c-gain" if _sys_mkt_open else "c-loss"},
            {"label": "PAPER P&L",   "value": inr(_sys_paper_pnl),  "css": "c-gain" if _sys_paper_pnl >= 0 else "c-loss"},
            {"label": "STRATEGY",    "value": (_sys_report.get("meta") or {}).get("strategy_version", "v5.4"), "css": "c-dim"},
        ]), unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)

    spacer(20)

    # ── 3-COLUMN LAYOUT ───────────────────────────────────────────────────────
    _lc, _mc, _rc = st.columns([1.1, 1.0, 0.9], gap="large")

    # ════════════ LEFT COLUMN ════════════
    with _lc:

        # Today's Market Summary
        st.markdown(section_header("Today's Market Summary"), unsafe_allow_html=True)
        spacer(8)
        _reg_clr = regime_css(_sys_regime)
        _nifty_raw = _sys_md.get("nifty_now") if isinstance(_sys_md, dict) else None
        _nifty_px  = (_nifty_raw.get("price") if isinstance(_nifty_raw, dict) else _nifty_raw) if _nifty_raw else None
        _nifty_chg_raw = (_nifty_raw.get("chg_from_prev_close") if isinstance(_nifty_raw, dict) else None) if _nifty_raw else None
        _nifty_chg = float(_nifty_chg_raw or 0)
        _vix_raw   = _sys_md.get("vix") if isinstance(_sys_md, dict) else None
        _vix       = (_vix_raw.get("value") if isinstance(_vix_raw, dict) else _vix_raw) if _vix_raw else None
        try:
            _vix = float(_vix) if _vix is not None else None
        except (TypeError, ValueError):
            _vix = None

        _mkt_cells = ""
        for _lbl, _val, _clr in [
            ("Regime",   _sys_regime,                              f"var({_reg_clr.replace('c-','--').replace('gain','gain').replace('red','loss').replace('amber','warn').replace('dim','text-muted').replace('green','gain')})"),
            ("Nifty",    f"{_nifty_px:,.2f}" if _nifty_px else "—", "var(--gain)" if _nifty_chg >= 0 else "var(--loss)"),
            ("Change",   pct(_nifty_chg) if _nifty_px else "—",     "var(--gain)" if _nifty_chg >= 0 else "var(--loss)"),
            ("VIX",      f"{_vix:.1f}" if _vix else "—",            "var(--warn)" if _vix and _vix > 20 else "var(--gain)"),
        ]:
            _mkt_cells += (
                f'<div style="flex:1;text-align:center;padding:10px 6px;'
                f'background:var(--bg-surface);border-radius:6px">'
                f'<div style="font-size:13px;font-weight:700;color:{_clr};'
                f'font-family:var(--font-mono)">{_val}</div>'
                f'<div style="font-size:10px;color:var(--text-muted);margin-top:2px;'
                f'text-transform:uppercase;letter-spacing:.05em">{_lbl}</div>'
                f'</div>'
            )
        st.markdown(
            f'<div style="display:flex;gap:6px;margin-bottom:12px">{_mkt_cells}</div>',
            unsafe_allow_html=True,
        )

        # Breadth
        try:
            _bd = _load_breadth()
            _adv = _bd.get("advances", 0); _dec = _bd.get("declines", 0)
            _unch = _bd.get("unchanged", 0); _tot = _adv + _dec + _unch or 1
            _adv_pct = _adv / _tot * 100
            _bd_clr = "var(--gain)" if _adv_pct > 55 else ("var(--loss)" if _adv_pct < 40 else "var(--warn)")
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:8px;padding:8px 10px;'
                f'background:var(--bg-surface);border-radius:6px;margin-bottom:12px">'
                f'<span style="font-size:10px;color:var(--text-muted);min-width:60px">BREADTH</span>'
                f'<div style="flex:1;height:6px;background:var(--bg-base);border-radius:3px;overflow:hidden">'
                f'<div style="width:{_adv_pct:.0f}%;height:100%;background:{_bd_clr};border-radius:3px"></div></div>'
                f'<span style="font-size:11px;color:{_bd_clr};font-family:var(--font-mono);font-weight:700">'
                f'{_adv}↑ {_dec}↓</span></div>',
                unsafe_allow_html=True,
            )
        except Exception:
            pass

        hr_divider()
        spacer(8)

        # AI Recommendations (top opportunities)
        st.markdown(section_header("AI Recommendations"), unsafe_allow_html=True)
        spacer(8)
        if _sys_opp:
            for _op in _sys_opp[:3]:
                _osym   = _op.get("symbol", "—")
                _oscore = _op.get("score", 0)
                _osetup = _op.get("setup", "—")
                _oreg   = _op.get("regime", "")
                _osec   = _op.get("sector", "")
                _odet   = " · ".join(filter(None, [_osetup, _osec, _oreg]))
                st.markdown(coach_card(
                    icon="🎯", title="Entry Ready", symbol=_osym,
                    detail=f"Score {_oscore} · {_odet}",
                    action="Review entry conditions",
                    variant="info",
                ), unsafe_allow_html=True)
                spacer(4)
        else:
            st.markdown(empty_state("📭", "No Opportunities", "No opportunities in snapshot. Run morning scan."), unsafe_allow_html=True)

        hr_divider()
        spacer(8)

        # Corp Actions
        st.markdown(section_header("Upcoming Corp Actions"), unsafe_allow_html=True)
        spacer(8)
        if _sys_corp:
            for _ca in _sys_corp[:5]:
                _ca_sym  = _ca.get("symbol", "—")
                _ca_purp = _ca.get("purpose", "—")
                _ca_days = _ca.get("days_away", "?")
                _ca_urg  = _ca.get("urgency", "low")
                _ca_var  = "warn" if _ca_urg == "high" else ("info" if _ca_urg == "medium" else "info")
                st.markdown(coach_card(
                    icon="📅", title="Corp Action", symbol=_ca_sym,
                    detail=f"{_ca_purp} · {_ca_days} days away",
                    action="Check ex-date impact on position",
                    variant=_ca_var,
                ), unsafe_allow_html=True)
                spacer(4)
        else:
            st.markdown(
                empty_state("📅", "No upcoming corporate actions", "No open-trade corporate actions are scheduled."),
                unsafe_allow_html=True,
            )

    # ════════════ MIDDLE COLUMN ════════════
    with _mc:

        # Capital Allocation
        st.markdown(section_header("Capital Allocation"), unsafe_allow_html=True)
        spacer(8)
        _deployed = float((_sys_cap.get("deployed_pct") or 0) if isinstance(_sys_cap, dict) else 0)
        _avail_slots = int((_sys_cap.get("available_slots") or 0) if isinstance(_sys_cap, dict) else 0)
        _cash_pct = 100.0 - _deployed
        st.markdown(risk_gauge(_deployed, label="Deployed Capital"), unsafe_allow_html=True)
        spacer(8)

        _cap_rows = [
            ("Deployed",       f"{_deployed:.0f}%",           "var(--warn)" if _deployed > 70 else "var(--gain)"),
            ("Cash",           f"{_cash_pct:.0f}%",           "var(--text-secondary)"),
            ("Open Slots",     str(_avail_slots),             "var(--info)"),
            ("Max Positions",  str(MAX_POSITIONS),            "var(--text-muted)"),
        ]
        for _cl, _cv, _cc in _cap_rows:
            st.markdown(
                f'<div style="display:flex;justify-content:space-between;align-items:center;'
                f'padding:5px 0;border-bottom:1px solid var(--border)">'
                f'<span style="font-size:11px;color:var(--text-muted)">{_cl}</span>'
                f'<span style="font-size:12px;font-weight:700;color:{_cc};'
                f'font-family:var(--font-mono)">{_cv}</span></div>',
                unsafe_allow_html=True,
            )

        hr_divider()
        spacer(8)

        # Replay / Strategy Summary
        st.markdown(section_header("Replay Summary (7 days)"), unsafe_allow_html=True)
        spacer(8)
        _rep_cells = [
            ("WIN RATE",  f"{_sys_replay_wr:.0f}%" if _sys_replay_wr is not None else "—",
             "ok" if (_sys_replay_wr or 0) > 50 else "warn"),
            ("EV/TRADE",  pct(_sys_replay_ev) if _sys_replay_ev is not None else "—",
             "ok" if (_sys_replay_ev or 0) > 0 else "bad"),
            ("PROF FACTOR", f"{_sys_replay_pf:.2f}" if _sys_replay_pf is not None else "—",
             "ok" if (_sys_replay_pf or 0) > 1 else "bad"),
        ]
        _rep_html = "".join(status_card(lbl, val, kind=kind) for lbl, val, kind in _rep_cells)
        st.markdown(
            f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px">{_rep_html}</div>',
            unsafe_allow_html=True,
        )

        spacer(8)
        _max_dd = (_sys_report.get("replay") or {}).get("max_drawdown_pct")
        _avg_hold = (_sys_report.get("replay") or {}).get("avg_hold_bars")
        if _max_dd is not None:
            signal_row("Max Drawdown", pct(_max_dd), "c-loss" if _max_dd < -5 else "c-warn")
        if _avg_hold is not None:
            signal_row("Avg Hold", f"{_avg_hold:.1f} bars", "c-dim")

        hr_divider()
        spacer(8)

        # Paper trading KPIs
        st.markdown(section_header("Paper Engine"), unsafe_allow_html=True)
        spacer(8)
        _p_stats = _sys_paper.get("stats") or {}
        _p_pairs = [
            ("Total P&L",   inr(_p_stats.get("total_pnl", 0)),   "c-gain" if _p_stats.get("total_pnl", 0) >= 0 else "c-loss"),
            ("Win Rate",    pct(_sys_paper_wr),                   "c-gain" if _sys_paper_wr >= 50 else "c-warn"),
            ("Total Trades", str(_p_stats.get("total_trades", 0)), "c-dim"),
            ("Open Trades",  str(_p_stats.get("open_trades", 0)),  "c-text"),
        ]
        for _pl, _pv, _pc in _p_pairs:
            signal_row(_pl, _pv, _pc)

    # ════════════ RIGHT COLUMN ════════════
    with _rc:

        # Daily Readiness Checklist
        st.markdown(section_header("Daily Readiness"), unsafe_allow_html=True)
        spacer(8)
        _ready_checks = _sys_ready.get("checks") or []
        if _ready_checks:
            for _ck in _ready_checks:
                checklist_item(
                    _ck.get("label", "—"),
                    _ck.get("status", "SKIP"),
                    _ck.get("detail", ""),
                )
        else:
            st.markdown(empty_state("⚙️", "Readiness Unavailable", "Readiness check could not be loaded."), unsafe_allow_html=True)

        hr_divider()
        spacer(8)

        # Platform Health Checks
        st.markdown(section_header("Platform Health"), unsafe_allow_html=True)
        spacer(8)
        _health_checks = _sys_health.get("checks") or []
        if _health_checks:
            for _hc in _health_checks:
                checklist_item(
                    _hc.get("check", "—"),
                    _hc.get("status", "SKIP"),
                    _hc.get("detail", ""),
                )
        else:
            # Fallback — show old-style badge
            _bk = "ok" if _sys_overall == "HEALTHY" else ("warn" if _sys_overall == "WARNING" else "bad")
            st.markdown(f'Overall: &nbsp; {badge(_sys_overall, _bk)}', unsafe_allow_html=True)
            _issues = _sys_health.get("issues") or []
            for _iss in _issues:
                warn_card(f"⚠ {_iss}")

        hr_divider()
        spacer(8)

        # Cron Schedule
        st.markdown(section_header("Cron Schedule"), unsafe_allow_html=True)
        spacer(4)
        if _sys_cron:
            for _cl in _sys_cron:
                st.markdown(
                    f'<div style="font-family:var(--font-mono);font-size:10px;'
                    f'color:var(--text-muted);padding:3px 0;border-bottom:1px solid var(--border)">'
                    f'{_cl}</div>',
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                empty_state("⏱️", "No cron jobs installed", "Run python3 install_schedule.py to install schedules."),
                unsafe_allow_html=True,
            )

        spacer(8)

        # Snapshot meta
        st.markdown(section_header("Snapshot Info"), unsafe_allow_html=True)
        spacer(4)
        _snap_pairs = [
            ("Scan Time",   str(_sys_scan_time)),
            ("Symbols",     str(_sys_sym_count)),
            ("Freshness",   str(_sys_freshness)),
            ("Ind Version", str(_sys_snap.get("indicator_version", "—"))),
            ("Score Ver",   str(_sys_snap.get("score_version", "—"))),
        ]
        for _sk, _sv in _snap_pairs:
            signal_row(_sk, _sv, "c-loss" if _sys_stale and _sk == "Freshness" else "c-dim")

        # Log tail (collapsed into expander to save space)
        spacer(8)
        _log_path = os.path.expanduser("~/swing_screener_cron.log")
        if os.path.exists(_log_path):
            with st.expander("Recent Log", expanded=False):
                _log_lines = _load_log_tail(_log_path, n=15)
                st.code("".join(_log_lines), language=None)


# ════════════════════════════════════════════════════════════════════════════════
# TAB 14 — RESEARCH  (Phase 11 — validation dashboard, ADR-011)
# ════════════════════════════════════════════════════════════════════════════════
with tab_research:
    try:
        from research_tab_ui import render_research_tab
        render_research_tab()
    except Exception as _rt_err:
        st.error(f"Research tab error: {_rt_err}")

# ════════════════════════════════════════════════════════════════════════════════
# TAB 15 — STRATEGY CENTER  (Dashboard Phase 1 — read-only observability)
# ════════════════════════════════════════════════════════════════════════════════
with tab_strategy:
    try:
        from strategy_center_ui import render_strategy_center
        render_strategy_center()
    except Exception as _sc_err:
        st.error(f"Strategy Center error: {_sc_err}")

# ════════════════════════════════════════════════════════════════════════════════
# TAB 16 — MULTIBAGGER RADAR  (Research only — NOT a buy recommendation)
# ════════════════════════════════════════════════════════════════════════════════
with tab_radar:
    try:
        from tab_multibagger_radar import render_multibagger_radar_tab
        render_multibagger_radar_tab()
    except Exception as _radar_err:
        st.error(f"Multibagger Radar error: {_radar_err}")

# ════════════════════════════════════════════════════════════════════════════════
# TAB 17 — RESEARCH AGENT  (LangGraph TS-checklist review + human sign-off)
# ════════════════════════════════════════════════════════════════════════════════
with tab_research_agent:
    try:
        from tab_research_agent import render_research_agent_tab
        render_research_agent_tab()
    except Exception as _ra_err:
        st.error(f"Research Agent error: {_ra_err}")


# ════════════════════════════════════════════════════════════════════════════════
# TAB — 52-WEEK LEVELS  (read-only observation, no entry logic)
# ════════════════════════════════════════════════════════════════════════════════
with tab_52w:
    try:
        from tab_52week import render_52week_tab
        render_52week_tab()
    except Exception as _w52_err:
        st.error(f"52-Week Levels error: {_w52_err}")
