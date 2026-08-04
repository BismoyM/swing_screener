"""
tab_intraday.py — Intraday Entry Assistant Dashboard Tab (Phase D)

Renders the "⚡ Intraday" tab in dashboard.py. Reads today's pre-computed
intraday_signals_YYYY-MM-DD.json and intraday_transitions_YYYY-MM-DD.json
from the swing_screener project directory.

No live data fetch happens here — the engine (intraday_entry.py) writes the files.
Auto-refreshes every AUTO_REFRESH_SECONDS seconds via st.rerun().
"""

import os
import json
import datetime
import streamlit as st

_SCREENER_DIR = os.path.join(os.path.dirname(__file__), "..", "swing_screener")
AUTO_REFRESH_SECONDS = 300  # 5 minutes

DECISION_CONFIG = {
    "BUY NOW": {"badge": "badge-buy",  "icon": "🟢", "label": "BUY NOW",  "css": "var(--gain)"},
    "WAIT":    {"badge": "badge-watch","icon": "🟡", "label": "WAIT",     "css": "var(--warn)"},
    "SKIP":    {"badge": "badge-skip", "icon": "🔴", "label": "SKIP",     "css": "var(--loss)"},
}

SIGNAL_LABELS = {
    "vwap":       "VWAP reclaimed",
    "orb":        "ORB breakout",
    "ema_cross":  "EMA aligned (9>20)",
    "macd_cross": "MACD crossover",
    "rsi_zone":   "RSI zone (55–70)",
    "vol_spike":  "Volume spike",
}


# ── Data loaders ──────────────────────────────────────────────────────────────

def _signals_path() -> str:
    today = datetime.date.today().isoformat()
    return os.path.join(_SCREENER_DIR, f"intraday_signals_{today}.json")


def _transitions_path() -> str:
    today = datetime.date.today().isoformat()
    return os.path.join(_SCREENER_DIR, f"intraday_transitions_{today}.json")


def _load_signals() -> dict:
    path = _signals_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def _load_transitions() -> list:
    path = _transitions_path()
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return []


# ── HTML helpers ──────────────────────────────────────────────────────────────

def _tick(ok: bool) -> str:
    return '<span style="color:var(--gain)">✓</span>' if ok else '<span style="color:var(--text-muted)">✗</span>'


def _ics_bar(ics: int) -> str:
    filled = max(0, min(20, round(ics / 5)))
    empty  = 20 - filled
    color  = "var(--gain)" if ics >= 70 else ("var(--warn)" if ics >= 45 else "var(--loss)")
    return (
        f'<span style="font-family:var(--font-mono);font-size:11px;color:{color}">'
        f'{"█" * filled}{"░" * empty}</span>'
        f' <span style="font-family:var(--font-mono);font-size:11px;color:{color}">{ics}</span>'
    )


def _decision_badge(dec: str) -> str:
    cfg = DECISION_CONFIG.get(dec, DECISION_CONFIG["SKIP"])
    return f'<span class="badge {cfg["badge"]}">{cfg["icon"]} {cfg["label"]}</span>'


def _prev_badge(prev: str) -> str:
    if not prev:
        return '<span style="color:var(--text-muted);font-size:10px">—</span>'
    cfg = DECISION_CONFIG.get(prev, DECISION_CONFIG["SKIP"])
    return f'<span style="color:{cfg["css"]};font-family:var(--font-mono);font-size:10px">{prev}</span>'


def _changed_badge(changed: bool) -> str:
    if changed:
        return '<span style="color:var(--warn);font-size:11px;font-family:var(--font-mono)">● NEW</span>'
    return ""


def _fmt_time(ts: str) -> str:
    if not ts:
        return "—"
    try:
        dt = datetime.datetime.fromisoformat(ts)
        return dt.strftime("%H:%M")
    except Exception:
        return ts[:5] if len(ts) >= 5 else ts


# ── Main renderer ─────────────────────────────────────────────────────────────

def render_intraday_tab():
    # ── Auto-refresh ──────────────────────────────────────────────────────────
    now  = datetime.datetime.now()
    last = st.session_state.get("intraday_last_refreshed")
    if last and (now - last).total_seconds() >= AUTO_REFRESH_SECONDS:
        st.session_state["intraday_last_refreshed"] = now
        st.rerun()

    # ── Header ────────────────────────────────────────────────────────────────
    col_title, col_meta, col_btn = st.columns([3, 3, 1])
    with col_title:
        st.markdown(
            '<div class="section-header">⚡ Intraday Entry Assistant</div>',
            unsafe_allow_html=True,
        )
    with col_meta:
        if last:
            secs = int((now - last).total_seconds())
            ago  = "just now" if secs < 60 else f"{secs // 60}m ago"
            st.markdown(
                f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted)">⏱ updated {ago}</span>',
                unsafe_allow_html=True,
            )
    with col_btn:
        if st.button("🔄 Refresh", key="btn_refresh_intraday", use_container_width=True):
            st.session_state["intraday_last_refreshed"] = datetime.datetime.now()
            st.rerun()

    st.markdown(
        '<p style="color:var(--text-muted);font-size:12px;margin-top:-8px">'
        "Entry timing signals for today's shortlisted swing candidates — CNC only. "
        "Alerts fire only on state change (WAIT→BUY, BUY→SKIP, etc.)."
        "</p>",
        unsafe_allow_html=True,
    )

    # ── Load data ─────────────────────────────────────────────────────────────
    data = _load_signals()
    if not data:
        st.markdown(
            '<div style="text-align:center;padding:60px;color:var(--text-muted)">'
            "<b>No intraday signals yet.</b><br><br>"
            "Run the engine first:<br>"
            '<code style="font-size:12px">python3 swing_screener/intraday_entry.py --run</code>'
            "</div>",
            unsafe_allow_html=True,
        )
        return

    if not last:
        st.session_state["intraday_last_refreshed"] = now

    candidates  = data.get("candidates", [])
    gen_at      = data.get("generated_at", "")
    changed_cnt = data.get("changed_count", 0)
    gen_str     = _fmt_time(gen_at)

    if not candidates:
        st.info("No candidates found in today's signal file.")
        return

    # ── Summary KPIs ─────────────────────────────────────────────────────────
    buy_list  = [c for c in candidates if c["decision"] == "BUY NOW"]
    wait_list = [c for c in candidates if c["decision"] == "WAIT"]
    skip_list = [c for c in candidates if c["decision"] == "SKIP"]
    new_list  = [c for c in candidates if c.get("decision_changed")]

    c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 2])
    with c1:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">BUY NOW</div>'
            f'<div class="kpi-value c-green">{len(buy_list)}</div></div>',
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">WAIT</div>'
            f'<div class="kpi-value" style="color:var(--warn)">{len(wait_list)}</div></div>',
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">SKIP</div>'
            f'<div class="kpi-value" style="color:var(--text-muted)">{len(skip_list)}</div></div>',
            unsafe_allow_html=True,
        )
    with c4:
        alert_color = "var(--warn)" if changed_cnt > 0 else "var(--text-muted)"
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">Changed</div>'
            f'<div class="kpi-value" style="color:{alert_color}">{changed_cnt}</div></div>',
            unsafe_allow_html=True,
        )
    with c5:
        st.markdown(
            f'<span style="font-family:var(--font-mono);font-size:11px;color:var(--text-muted)">'
            f"Last scan: {gen_str} — {len(candidates)} candidates</span>",
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Signal table (with state columns) ─────────────────────────────────────
    # Grid: Symbol | Swing | ICS | Decision | Prev | Changed | VWAP ORB EMA MACD RSI Vol | Price
    cols = "130px 50px 160px 110px 90px 55px 45px 45px 45px 45px 45px 45px 85px"
    header_html = (
        f'<div style="display:grid;grid-template-columns:{cols};'
        'gap:0;padding:6px 10px;background:var(--bg-glass);border-radius:8px 8px 0 0;'
        'border:1px solid var(--border);font-family:var(--font-mono);font-size:10.5px;'
        'color:var(--text-muted);font-weight:700;letter-spacing:0.04em">'
        "<div>Symbol</div>"
        "<div style='text-align:right'>Swing</div>"
        "<div style='text-align:center'>ICS</div>"
        "<div>Decision</div>"
        "<div>Prev State</div>"
        "<div style='text-align:center'>At</div>"
        "<div style='text-align:center'>VWAP</div>"
        "<div style='text-align:center'>ORB</div>"
        "<div style='text-align:center'>EMA</div>"
        "<div style='text-align:center'>MACD</div>"
        "<div style='text-align:center'>RSI</div>"
        "<div style='text-align:center'>Vol</div>"
        "<div style='text-align:right'>Price</div>"
        "</div>"
    )
    st.markdown(header_html, unsafe_allow_html=True)

    for i, cand in enumerate(candidates):
        sig       = cand.get("signals", {})
        dec       = cand.get("decision", "SKIP")
        cfg       = DECISION_CONFIG.get(dec, DECISION_CONFIG["SKIP"])
        ics       = cand.get("ics", 0)
        prev_dec  = cand.get("previous_decision")
        changed   = cand.get("decision_changed", False)
        change_t  = _fmt_time(cand.get("change_time", ""))
        price     = cand.get("price")
        price_str = f"₹{price:,.2f}" if price else "—"

        border_top = "" if i == 0 else "border-top:none;"
        # Highlight BUY NOW rows, and flash changed rows slightly
        if dec == "BUY NOW":
            bg = "background:rgba(0,212,170,0.06);"
        elif changed:
            bg = "background:rgba(255,181,71,0.04);"
        else:
            bg = ""

        prev_html    = _prev_badge(prev_dec)
        changed_html = _changed_badge(changed)

        row_html = (
            f'<div style="display:grid;grid-template-columns:{cols};'
            f'gap:0;padding:8px 10px;border:1px solid var(--border);{border_top}{bg}'
            f'font-family:var(--font-mono);font-size:11px;color:var(--text-primary);align-items:center">'
            f"<div style='font-weight:600'>{cand['symbol']}{' ' + _changed_badge(changed) if changed else ''}</div>"
            f"<div style='text-align:right;color:var(--text-secondary)'>{cand.get('score_swing', 0)}</div>"
            f"<div style='text-align:center'>{_ics_bar(ics)}</div>"
            f"<div>{_decision_badge(dec)}</div>"
            f"<div>{prev_html}</div>"
            f"<div style='text-align:center;color:var(--text-muted);font-size:10px'>{change_t}</div>"
            f"<div style='text-align:center'>{_tick(sig.get('vwap'))}</div>"
            f"<div style='text-align:center'>{_tick(sig.get('orb'))}</div>"
            f"<div style='text-align:center'>{_tick(sig.get('ema_cross'))}</div>"
            f"<div style='text-align:center'>{_tick(sig.get('macd_cross'))}</div>"
            f"<div style='text-align:center'>{_tick(sig.get('rsi_zone'))}</div>"
            f"<div style='text-align:center'>{_tick(sig.get('vol_spike'))}</div>"
            f"<div style='text-align:right;color:var(--text-secondary)'>{price_str}</div>"
            "</div>"
        )
        st.markdown(row_html, unsafe_allow_html=True)

    st.markdown(
        '<div style="height:2px;border-radius:0 0 8px 8px;border:1px solid var(--border);border-top:none"></div>',
        unsafe_allow_html=True,
    )

    # ── BUY NOW detail expanders ──────────────────────────────────────────────
    if buy_list:
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(
            '<div class="section-header">🟢 BUY NOW — Detail</div>',
            unsafe_allow_html=True,
        )
        for cand in buy_list:
            sig      = cand.get("signals", {})
            prev_dec = cand.get("previous_decision")
            reason   = cand.get("reason", "")
            label    = f"{cand['symbol']}  — ICS {cand['ics']}/100"
            if cand.get("decision_changed"):
                label += f"  ● {prev_dec} → BUY NOW"

            with st.expander(label, expanded=True):
                if reason:
                    st.markdown(
                        f'<div style="font-family:var(--font-mono);font-size:11px;color:var(--gain);'
                        f'padding:8px 12px;background:rgba(0,212,170,0.06);border-radius:6px;'
                        f'border-left:3px solid var(--gain);margin-bottom:12px">'
                        f"💡 {reason}</div>",
                        unsafe_allow_html=True,
                    )

                d1, d2, d3, d4 = st.columns(4)
                with d1:
                    st.markdown(
                        f'<div class="kpi-card"><div class="kpi-label">Price</div>'
                        f'<div class="kpi-value">₹{cand["price"]:,.2f}</div></div>' if cand.get("price") else
                        '<div class="kpi-card"><div class="kpi-label">Price</div><div class="kpi-value">—</div></div>',
                        unsafe_allow_html=True,
                    )
                with d2:
                    st.markdown(
                        f'<div class="kpi-card"><div class="kpi-label">VWAP</div>'
                        f'<div class="kpi-value">₹{cand["vwap_level"]:,.2f}</div></div>' if cand.get("vwap_level") else
                        '<div class="kpi-card"><div class="kpi-label">VWAP</div><div class="kpi-value">—</div></div>',
                        unsafe_allow_html=True,
                    )
                with d3:
                    st.markdown(
                        f'<div class="kpi-card"><div class="kpi-label">RSI (5m)</div>'
                        f'<div class="kpi-value">{cand["rsi"]}</div></div>' if cand.get("rsi") else
                        '<div class="kpi-card"><div class="kpi-label">RSI (5m)</div><div class="kpi-value">—</div></div>',
                        unsafe_allow_html=True,
                    )
                with d4:
                    prev_label = prev_dec or "First scan"
                    change_t   = _fmt_time(cand.get("change_time", ""))
                    st.markdown(
                        f'<div class="kpi-card"><div class="kpi-label">Changed At</div>'
                        f'<div class="kpi-value" style="font-size:14px">{change_t}</div>'
                        f'<div style="font-size:10px;color:var(--text-muted);margin-top:2px">from {prev_label}</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                st.markdown("<br>", unsafe_allow_html=True)

                for key, label_txt in SIGNAL_LABELS.items():
                    ok  = sig.get(key, False)
                    css = "c-green" if ok else ""
                    st.markdown(
                        f'<div class="signal-row">'
                        f'<span class="{css}">{"✓" if ok else "✗"} {label_txt}</span>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )

                if cand.get("stop"):
                    st.markdown(
                        f'<div style="margin-top:10px;font-family:var(--font-mono);font-size:11px;'
                        f'color:var(--text-muted)">'
                        f'Stop: ₹{cand["stop"]:,.2f}'
                        + (f"   T1: ₹{cand['target_1']:,.2f}" if cand.get("target_1") else "")
                        + f"   Setup: {cand.get('setup_type', '—')}"
                        + "</div>",
                        unsafe_allow_html=True,
                    )

    # ── State transition history panel ────────────────────────────────────────
    transitions = _load_transitions()
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(
        '<div class="section-header">🔄 State Transition History</div>',
        unsafe_allow_html=True,
    )

    if not transitions:
        st.markdown(
            '<p style="color:var(--text-muted);font-size:12px">'
            "No transitions yet today — alerts fire only when a symbol changes state.</p>",
            unsafe_allow_html=True,
        )
    else:
        # Most recent first
        for t in reversed(transitions):
            prev = t.get("previous_decision", "?")
            cur  = t.get("current_decision", "?")
            sym  = t.get("symbol", "?")
            ics  = t.get("ics", 0)
            reason = t.get("reason", "")
            scan_t = _fmt_time(t.get("scan_time", ""))

            prev_cfg = DECISION_CONFIG.get(prev, DECISION_CONFIG["SKIP"])
            cur_cfg  = DECISION_CONFIG.get(cur, DECISION_CONFIG["SKIP"])

            st.markdown(
                f'<div class="signal-row" style="gap:8px">'
                f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted);min-width:40px">{scan_t}</span>'
                f'<span style="font-weight:600;font-family:var(--font-mono);min-width:90px">{sym}</span>'
                f'<span style="color:{prev_cfg["css"]};font-family:var(--font-mono);font-size:11px">{prev}</span>'
                f'<span style="color:var(--text-muted)">→</span>'
                f'<span class="badge {cur_cfg["badge"]}">{cur_cfg["icon"]} {cur}</span>'
                f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-muted);'
                f'margin-left:8px">ICS {ics}</span>'
                + (f'<span style="font-family:var(--font-mono);font-size:10px;color:var(--text-secondary);'
                   f'margin-left:8px">{reason}</span>' if reason else "")
                + "</div>",
                unsafe_allow_html=True,
            )

    # ── Footer ────────────────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(
        '<p style="color:var(--text-muted);font-size:11px;font-family:var(--font-mono)">'
        "Engine runs every 15 min (9:30–14:30). "
        "ICS ≥ 70 → BUY NOW | 45–69 → WAIT | &lt;45 → SKIP. "
        "Notifications fire on state change only. CNC entries only."
        "</p>",
        unsafe_allow_html=True,
    )
