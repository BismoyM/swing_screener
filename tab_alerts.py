"""
tab_alerts.py — Volume Spike Alert Dashboard Tab

Renders the "🚨 Alerts" tab. Reads today's intraday_log_YYYY-MM-DD.json
written by intraday_alert.py (runs every 10 min via cron, NSE+BSE ~3-5K stocks).

Three priority tiers:
  🔴 CRITICAL  vol ≥ 5×  AND  price ≥ 8%
  🟠 HIGH      vol ≥ 3×  AND  price ≥ 5%
  🟡 MEDIUM    vol ≥ 2×  AND  price ≥ 3%

Features:
  - Age column (how fresh is this alert)
  - Alert lifetime: NEW (<15 min) / ACTIVE / EXPIRED (>90 min after close)
  - Tier trend: MEDIUM→HIGH / HIGH→CRITICAL escalation across days
  - Alert Score (0–100) based on vol, move, freshness, liquidity
  - Watchlist: pin symbols, always shown at top
  - Symbol drill-down: click to expand full detail panel
"""

import os
import json
import math
import datetime
import streamlit as st

_SCREENER_DIR      = os.path.join(os.path.dirname(__file__), "..", "swing_screener")
AUTO_REFRESH_SECS  = 300
MARKET_CLOSE       = datetime.time(15, 20)
NEW_THRESHOLD_MIN  = 15      # alert is "NEW" if < 15 min old
EXPIRED_MIN        = 90      # alert is "EXPIRED" if > 90 min after market close

TIER_CFG = {
    "CRITICAL": {"icon": "🔴", "css": "var(--loss)",  "badge": "badge-skip",  "label": "CRITICAL", "order": 0},
    "HIGH":     {"icon": "🟠", "css": "var(--warn)",  "badge": "badge-watch", "label": "HIGH",     "order": 1},
    "MEDIUM":   {"icon": "🟡", "css": "#64748B",      "badge": "",            "label": "MEDIUM",   "order": 2},
}
TIER_RANK = {"CRITICAL": 3, "HIGH": 2, "MEDIUM": 1}


# ── Data loaders ──────────────────────────────────────────────────────────────

def _log_path(date_str: str = None) -> str:
    d = date_str or datetime.date.today().isoformat()
    return os.path.join(_SCREENER_DIR, f"intraday_log_{d}.json")


def _load_alerts(date_str: str = None) -> list:
    path = _log_path(date_str)
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _load_history(days: int = 5) -> dict:
    """Load last N days of logs. Returns {symbol: [{"date", "tier", "price_chg", "vol_ratio"}]}"""
    history = {}
    today = datetime.date.today()
    for i in range(1, days + 1):
        d = (today - datetime.timedelta(days=i)).isoformat()
        for a in _load_alerts(d):
            sym = a.get("symbol", "")
            if not sym:
                continue
            history.setdefault(sym, []).append({
                "date": d,
                "tier": a.get("tier", "MEDIUM"),
                "price_chg": a.get("price_chg", 0),
                "vol_ratio": a.get("vol_ratio", 0),
            })
    return history


# ── Computed fields ───────────────────────────────────────────────────────────

def _alert_age_min(logged_at: str) -> int:
    """Return minutes since alert was logged."""
    if not logged_at:
        return 999
    try:
        dt = datetime.datetime.fromisoformat(logged_at)
        return max(0, int((datetime.datetime.now() - dt).total_seconds() / 60))
    except Exception:
        return 999


def _age_label(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60}m"


def _lifetime_badge(logged_at: str) -> str:
    """NEW / ACTIVE / EXPIRED based on age and market hours."""
    age = _alert_age_min(logged_at)
    now = datetime.datetime.now().time()
    after_close = now > MARKET_CLOSE
    if after_close and age > EXPIRED_MIN:
        return '<span style="color:var(--text-muted);font-family:var(--font-mono);font-size:10px;border:1px solid var(--border);border-radius:3px;padding:1px 5px">EXPIRED</span>'
    if age <= NEW_THRESHOLD_MIN:
        return '<span style="color:var(--gain);font-family:var(--font-mono);font-size:10px;background:var(--gain-bg);border:1px solid var(--gain);border-radius:3px;padding:1px 5px;font-weight:700">NEW</span>'
    return '<span style="color:var(--warn);font-family:var(--font-mono);font-size:10px;border:1px solid var(--warn);border-radius:3px;padding:1px 5px">ACTIVE</span>'


def _trend_html(symbol: str, current_tier: str, history: dict) -> str:
    """Show tier escalation arrow if symbol appeared at lower tier in past days."""
    past = history.get(symbol, [])
    if not past:
        return ""
    past_ranks = [TIER_RANK.get(h["tier"], 1) for h in past]
    max_past = max(past_ranks)
    cur_rank = TIER_RANK.get(current_tier, 1)
    if cur_rank > max_past:
        # Escalating
        prev_tier = max(past, key=lambda h: TIER_RANK.get(h["tier"], 1))["tier"]
        prev_icon = TIER_CFG.get(prev_tier, {}).get("icon", "")
        return (
            f'<span style="font-family:var(--font-mono);font-size:9px;color:var(--loss)">'
            f'{prev_icon}↑</span>'
        )
    if cur_rank < max_past:
        # Fading
        return '<span style="font-family:var(--font-mono);font-size:9px;color:var(--text-muted)">↓</span>'
    return ""


def _alert_score(a: dict, age_min: int) -> int:
    """Compute 0–100 alert score: volume (35) + price move (30) + freshness (20) + liquidity (15)."""
    vol_ratio  = float(a.get("vol_ratio", 0))
    price_chg  = abs(float(a.get("price_chg", 0)))
    volume     = float(a.get("volume", 0))
    avg_vol    = float(a.get("avg_vol", 1)) or 1

    vol_score  = min(35, int(vol_ratio / 10 * 35))
    move_score = min(30, int(price_chg / 15 * 30))
    fresh_score = max(0, 20 - int(age_min / NEW_THRESHOLD_MIN * 10))
    liq_score  = min(15, int(math.log10(max(volume, 1)) / math.log10(10_000_000) * 15))

    return min(100, vol_score + move_score + fresh_score + liq_score)


def _score_color(score: int) -> str:
    if score >= 75:
        return "var(--loss)"
    if score >= 50:
        return "var(--warn)"
    return "var(--text-muted)"


# ── HTML helpers ───────────────────────────────────────────────────────────────

def _tier_badge(tier: str) -> str:
    cfg = TIER_CFG.get(tier, TIER_CFG["MEDIUM"])
    cls = f'class="badge {cfg["badge"]}"' if cfg["badge"] else f'style="color:{cfg["css"]};font-family:var(--font-mono);font-size:11px"'
    return f'<span {cls}>{cfg["icon"]} {cfg["label"]}</span>'


def _move_cell(pct: float) -> str:
    sign  = "+" if pct >= 0 else ""
    color = "var(--gain)" if pct >= 0 else "var(--loss)"
    return f'<span style="color:{color};font-family:var(--font-mono);font-weight:700">{sign}{pct:.1f}%</span>'


def _vol_cell(ratio: float) -> str:
    color = "var(--loss)" if ratio >= 5 else ("var(--warn)" if ratio >= 3 else "#64748B")
    return f'<span style="color:{color};font-family:var(--font-mono);font-weight:700">{ratio:.1f}×</span>'


def _exch_badge(exch: str) -> str:
    color = "#7C6EFA" if exch == "NSE" else "#00D4AA"
    return f'<span style="color:{color};font-family:var(--font-mono);font-size:10px">{exch}</span>'


def _fmt_time(ts: str) -> str:
    if not ts:
        return "—"
    try:
        return datetime.datetime.fromisoformat(ts).strftime("%H:%M")
    except Exception:
        return ts[:5]


# ── Watchlist helpers ─────────────────────────────────────────────────────────

def _get_watchlist() -> list:
    return st.session_state.get("alerts_watchlist", [])


def _add_watchlist(symbol: str) -> None:
    wl = _get_watchlist()
    if symbol not in wl:
        st.session_state["alerts_watchlist"] = wl + [symbol]


def _remove_watchlist(symbol: str) -> None:
    wl = _get_watchlist()
    st.session_state["alerts_watchlist"] = [s for s in wl if s != symbol]


def _in_watchlist(symbol: str) -> bool:
    return symbol in _get_watchlist()


# ── Drill-down panel ──────────────────────────────────────────────────────────

def _render_drilldown(a: dict, history: dict) -> None:
    """Render expanded detail panel for a single alert."""
    sym    = a.get("symbol", "—")
    tier   = a.get("tier", "MEDIUM")
    age    = _alert_age_min(a.get("logged_at", ""))
    score  = _alert_score(a, age)
    past   = history.get(sym, [])

    cfg   = TIER_CFG.get(tier, TIER_CFG["MEDIUM"])
    color = cfg["css"]

    st.markdown(
        f'<div style="background:var(--bg-surface);border:1px solid {color};'
        f'border-radius:10px;padding:16px 20px;margin:4px 0 12px 0">'
        f'<div style="display:flex;align-items:center;gap:12px;margin-bottom:12px">'
        f'<span style="font-size:20px;font-weight:800;color:{color};'
        f'font-family:var(--font-mono)">{sym}</span>'
        f'<span style="color:var(--text-muted);font-size:12px">{a.get("exchange","")}</span>'
        f'<span style="color:{color};font-size:11px;font-family:var(--font-mono);'
        f'background:{"var(--loss-bg)" if tier=="CRITICAL" else "var(--warn-bg)"};'
        f'border:1px solid {color};border-radius:4px;padding:2px 8px">'
        f'{cfg["icon"]} {tier}</span>'
        f'<span style="margin-left:auto;font-size:22px;font-weight:800;'
        f'color:{_score_color(score)};font-family:var(--font-mono)">'
        f'Score {score}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Metric grid
    metrics = [
        ("Price",    f'₹{a["price"]:,.2f}' if a.get("price") else "—",  "var(--text-primary)"),
        ("Move",     f'{a.get("price_chg",0):+.1f}%',                    "var(--gain)" if a.get("price_chg",0)>=0 else "var(--loss)"),
        ("Vol Ratio",f'{a.get("vol_ratio",0):.1f}×',                     "var(--loss)" if a.get("vol_ratio",0)>=5 else "var(--warn)"),
        ("Volume",   f'{a.get("volume",0):,}',                           "var(--text-secondary)"),
        ("Avg Vol",  f'{a.get("avg_vol",0):,}',                          "var(--text-muted)"),
        ("Age",      _age_label(age),                                     "var(--gain)" if age<15 else "var(--text-muted)"),
    ]
    cols = st.columns(len(metrics))
    for col, (lbl, val, clr) in zip(cols, metrics):
        col.markdown(
            f'<div style="text-align:center;padding:8px;background:var(--bg-base);border-radius:6px">'
            f'<div style="font-size:14px;font-weight:700;color:{clr};font-family:var(--font-mono)">{val}</div>'
            f'<div style="font-size:10px;color:var(--text-muted);margin-top:2px;text-transform:uppercase">{lbl}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # Historical appearances
    if past:
        st.markdown(
            '<div style="margin-top:12px;font-size:10px;color:var(--text-muted);'
            'font-family:var(--font-mono);font-weight:700;letter-spacing:.05em;margin-bottom:4px">'
            'HISTORY (past 5 days)</div>',
            unsafe_allow_html=True,
        )
        hist_html = ""
        for h in sorted(past, key=lambda x: x["date"], reverse=True):
            hcfg  = TIER_CFG.get(h["tier"], TIER_CFG["MEDIUM"])
            hist_html += (
                f'<span style="font-family:var(--font-mono);font-size:11px;margin-right:12px">'
                f'<span style="color:var(--text-muted)">{h["date"]}</span> '
                f'{hcfg["icon"]} '
                f'<span style="color:{hcfg["css"]}">{h["tier"]}</span> '
                f'<span style="color:var(--gain)">{h["price_chg"]:+.1f}%</span> '
                f'<span style="color:var(--text-muted)">{h["vol_ratio"]:.1f}×</span>'
                f'</span>'
            )
        st.markdown(f'<div style="margin-bottom:8px">{hist_html}</div>', unsafe_allow_html=True)

    # Quick action links
    st.markdown(
        f'<div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">'
        f'<span style="font-size:11px;color:var(--text-muted);font-style:italic">'
        f'Open in: Screener → search <b style="color:var(--accent)">{sym}</b> · '
        f'Entry tab → add to watchlist · Journal → log trade</span>'
        f'</div></div>',
        unsafe_allow_html=True,
    )


# ── Main renderer ──────────────────────────────────────────────────────────────

def render_alerts_tab():
    # ── Auto-refresh ──────────────────────────────────────────────────────────
    now  = datetime.datetime.now()
    last = st.session_state.get("alerts_last_refreshed")
    if last and (now - last).total_seconds() >= AUTO_REFRESH_SECS:
        st.session_state["alerts_last_refreshed"] = now
        st.rerun()

    # ── Header ────────────────────────────────────────────────────────────────
    col_title, col_meta, col_btn = st.columns([3, 3, 1])
    with col_title:
        st.markdown(
            '<div class="section-header">🚨 Volume Spike Alerts</div>',
            unsafe_allow_html=True,
        )
    with col_meta:
        if last:
            secs = int((now - last).total_seconds())
            ago  = "just now" if secs < 60 else f"{secs // 60}m ago"
            st.markdown(
                f'<span style="font-family:var(--font-mono);font-size:10px;'
                f'color:var(--text-muted)">⏱ updated {ago}</span>',
                unsafe_allow_html=True,
            )
    with col_btn:
        if st.button("🔄 Refresh", key="btn_refresh_alerts", use_container_width=True):
            st.session_state["alerts_last_refreshed"] = datetime.datetime.now()
            st.rerun()

    st.markdown(
        '<p style="color:var(--text-muted);font-size:12px;margin-top:-8px">'
        "Adaptive scan · NSE+BSE ~3-5K stocks every 10 min · "
        "🔴 CRITICAL / 🟠 HIGH trigger email · 🟡 MEDIUM logged only · "
        "<b>NEW</b> = &lt;15 min · <b>EXPIRED</b> = &gt;90 min after close"
        "</p>",
        unsafe_allow_html=True,
    )

    # ── Controls row ──────────────────────────────────────────────────────────
    fc1, fc2, fc3 = st.columns([2, 2, 2])
    with fc1:
        tier_filter = st.selectbox(
            "Tier", options=["All", "CRITICAL", "HIGH", "MEDIUM"],
            index=0, key="alerts_tier_filter", label_visibility="collapsed",
        )
    with fc2:
        lifetime_filter = st.selectbox(
            "Lifetime", options=["All", "NEW", "ACTIVE", "EXPIRED"],
            index=0, key="alerts_lifetime_filter", label_visibility="collapsed",
        )
    with fc3:
        sort_by = st.selectbox(
            "Sort", options=["Score ↓", "Time ↓", "Move ↓", "Vol Ratio ↓"],
            index=0, key="alerts_sort", label_visibility="collapsed",
        )

    # ── Load data ─────────────────────────────────────────────────────────────
    alerts  = _load_alerts()
    history = _load_history(days=5)
    watchlist = _get_watchlist()

    if not last:
        st.session_state["alerts_last_refreshed"] = now

    # ── Watchlist management ──────────────────────────────────────────────────
    wl_symbols_in_alerts = [a for a in alerts if a.get("symbol") in watchlist]
    wl_pinned_only = [s for s in watchlist if not any(a.get("symbol") == s for a in alerts)]

    if watchlist:
        st.markdown(
            '<div style="background:rgba(245,158,11,.06);border:1px solid var(--warn);'
            'border-radius:8px;padding:10px 14px;margin-bottom:12px">'
            '<span style="font-size:11px;font-weight:700;color:var(--warn);'
            'font-family:var(--font-mono);letter-spacing:.05em">⭐ WATCHLIST</span>',
            unsafe_allow_html=True,
        )
        wl_cols = st.columns(min(len(watchlist), 6))
        for i, sym in enumerate(watchlist):
            in_alert = any(a.get("symbol") == sym for a in alerts)
            with wl_cols[i % len(wl_cols)]:
                label = f"{'🔔 ' if in_alert else ''}{sym}"
                if st.button(label, key=f"wl_btn_{sym}", use_container_width=True,
                             help=f"Remove {sym} from watchlist"):
                    _remove_watchlist(sym)
                    st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    # ── No alerts ─────────────────────────────────────────────────────────────
    if not alerts:
        st.markdown(
            '<div style="text-align:center;padding:60px;color:var(--text-muted)">'
            "<b>No alerts logged yet today.</b><br><br>"
            "Engine runs every 10 min during market hours (9:20–15:20).<br>"
            '<code style="font-size:12px">python3 swing_screener/intraday_alert.py --scan</code>'
            " to force a scan now."
            "</div>",
            unsafe_allow_html=True,
        )
        return

    # ── Enrich alerts with computed fields ────────────────────────────────────
    enriched = []
    for a in alerts:
        age   = _alert_age_min(a.get("logged_at", ""))
        score = _alert_score(a, age)
        now_t = datetime.datetime.now().time()
        after_close = now_t > MARKET_CLOSE
        if after_close and age > EXPIRED_MIN:
            lifetime = "EXPIRED"
        elif age <= NEW_THRESHOLD_MIN:
            lifetime = "NEW"
        else:
            lifetime = "ACTIVE"
        enriched.append({**a, "_age": age, "_score": score, "_lifetime": lifetime})

    # ── Filter ────────────────────────────────────────────────────────────────
    if tier_filter != "All":
        enriched = [a for a in enriched if a.get("tier") == tier_filter]
    if lifetime_filter != "All":
        enriched = [a for a in enriched if a.get("_lifetime") == lifetime_filter]

    # ── Sort (watchlisted always first) ───────────────────────────────────────
    def _sort_key(a):
        pinned = 0 if a.get("symbol") in watchlist else 1
        if sort_by == "Score ↓":
            return (pinned, TIER_CFG.get(a.get("tier","MEDIUM"),{}).get("order",2), -a["_score"])
        if sort_by == "Time ↓":
            return (pinned, a["_age"])
        if sort_by == "Move ↓":
            return (pinned, -abs(a.get("price_chg", 0)))
        return (pinned, -a.get("vol_ratio", 0))

    enriched = sorted(enriched, key=_sort_key)

    # ── KPI strip ─────────────────────────────────────────────────────────────
    all_alerts = _load_alerts()
    n_crit = sum(1 for a in all_alerts if a.get("tier") == "CRITICAL")
    n_high = sum(1 for a in all_alerts if a.get("tier") == "HIGH")
    n_med  = sum(1 for a in all_alerts if a.get("tier") == "MEDIUM")
    n_new  = sum(1 for a in enriched if a.get("_lifetime") == "NEW")

    c1, c2, c3, c4, c5 = st.columns(5)
    for col, lbl, val, clr in [
        (c1, "🔴 Critical",  n_crit,          "var(--loss)"),
        (c2, "🟠 High",      n_high,          "var(--warn)"),
        (c3, "🟡 Medium",    n_med,           "#64748B"),
        (c4, "🆕 New",       n_new,           "var(--gain)"),
        (c5, "Total Today",  len(all_alerts), "var(--text-secondary)"),
    ]:
        col.markdown(
            f'<div class="kpi-card"><div class="kpi-label">{lbl}</div>'
            f'<div class="kpi-value" style="color:{clr}">{val}</div></div>',
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    if not enriched:
        st.markdown(
            f'<p style="color:var(--text-muted);font-size:12px">'
            f'No {tier_filter} / {lifetime_filter} alerts.</p>',
            unsafe_allow_html=True,
        )
        return

    # ── Alert table ───────────────────────────────────────────────────────────
    # cols: ⭐ | Time | Symbol | Exch | Lifetime | Tier+Trend | Score | Price | Move | Vol | Age
    grid = "28px 48px 110px 48px 72px 110px 56px 90px 80px 72px 52px"
    header_html = (
        f'<div style="display:grid;grid-template-columns:{grid};'
        "gap:0;padding:6px 10px;background:var(--bg-glass);border-radius:8px 8px 0 0;"
        "border:1px solid var(--border);font-family:var(--font-mono);font-size:10px;"
        'color:var(--text-muted);font-weight:700;letter-spacing:0.04em">'
        "<div></div>"
        "<div>Time</div>"
        "<div>Symbol</div>"
        "<div>Exch</div>"
        "<div>Status</div>"
        "<div>Tier</div>"
        "<div style='text-align:right'>Score</div>"
        "<div style='text-align:right'>Price</div>"
        "<div style='text-align:right'>Move</div>"
        "<div style='text-align:right'>Vol</div>"
        "<div style='text-align:right'>Age</div>"
        "</div>"
    )
    st.markdown(header_html, unsafe_allow_html=True)

    # Track which symbol is expanded
    expanded = st.session_state.get("alerts_expanded_sym")

    for i, a in enumerate(enriched):
        tier     = a.get("tier", "MEDIUM")
        sym      = a.get("symbol", "—")
        age      = a["_age"]
        score    = a["_score"]
        lifetime = a["_lifetime"]
        pinned   = sym in watchlist
        border_t = "" if i == 0 else "border-top:none;"

        bg = ""
        if pinned:
            bg = "background:rgba(245,158,11,.05);"
        elif tier == "CRITICAL":
            bg = "background:rgba(239,68,68,0.06);"
        elif tier == "HIGH":
            bg = "background:rgba(245,158,11,0.04);"

        price_str = f"₹{a['price']:,.2f}" if a.get("price") else "—"
        trend_html = _trend_html(sym, tier, history)
        age_clr   = "var(--gain)" if age < 15 else ("var(--text-muted)" if age < 60 else "var(--loss)")
        age_str   = _age_label(age)
        pin_icon  = "⭐" if pinned else "☆"

        row_html = (
            f'<div style="display:grid;grid-template-columns:{grid};'
            f"gap:0;padding:7px 10px;border:1px solid var(--border);{border_t}{bg}"
            f'font-family:var(--font-mono);font-size:11px;color:var(--text-primary);align-items:center">'
            f"<div style='color:var(--warn);cursor:pointer'>{pin_icon if pinned else '☆'}</div>"
            f"<div style='color:var(--text-muted);font-size:10px'>{_fmt_time(a.get('logged_at',''))}</div>"
            f"<div style='font-weight:700;color:var(--accent)'>{sym}</div>"
            f"<div>{_exch_badge(a.get('exchange',''))}</div>"
            f"<div>{_lifetime_badge(a.get('logged_at',''))}</div>"
            f"<div>{_tier_badge(tier)} {trend_html}</div>"
            f"<div style='text-align:right;color:{_score_color(score)};font-weight:700'>{score}</div>"
            f"<div style='text-align:right;color:var(--text-secondary)'>{price_str}</div>"
            f"<div style='text-align:right'>{_move_cell(a.get('price_chg',0))}</div>"
            f"<div style='text-align:right'>{_vol_cell(a.get('vol_ratio',0))}</div>"
            f"<div style='text-align:right;color:{age_clr}'>{age_str}</div>"
            f"</div>"
        )
        st.markdown(row_html, unsafe_allow_html=True)

        # Expand / pin buttons per row
        btn_c1, btn_c2, btn_c3, _ = st.columns([1, 1, 1, 6])
        with btn_c1:
            expand_label = "▲ Close" if expanded == sym else "▼ Detail"
            if st.button(expand_label, key=f"expand_{sym}_{i}", use_container_width=True):
                st.session_state["alerts_expanded_sym"] = None if expanded == sym else sym
                st.rerun()
        with btn_c2:
            pin_label = "★ Unpin" if pinned else "☆ Pin"
            if st.button(pin_label, key=f"pin_{sym}_{i}", use_container_width=True):
                if pinned:
                    _remove_watchlist(sym)
                else:
                    _add_watchlist(sym)
                st.rerun()

        # Drill-down panel
        if expanded == sym:
            _render_drilldown(a, history)

    st.markdown(
        '<div style="height:2px;border-radius:0 0 8px 8px;border:1px solid var(--border);border-top:none"></div>',
        unsafe_allow_html=True,
    )

    # ── Footer ────────────────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(
        '<p style="color:var(--text-muted);font-size:11px;font-family:var(--font-mono)">'
        "Data via yfinance (~15 min delay). Always run pretrade check before acting on an alert. "
        "🔴/🟠 triggers email · 🟡 logged only · 60 min cooldown per symbol."
        "</p>",
        unsafe_allow_html=True,
    )

TIER_CFG = {
    "CRITICAL": {"icon": "🔴", "css": "var(--loss)",  "badge": "badge-skip",  "label": "CRITICAL"},
    "HIGH":     {"icon": "🟠", "css": "var(--warn)",  "badge": "badge-watch", "label": "HIGH"},
    "MEDIUM":   {"icon": "🟡", "css": "#64748B",      "badge": "",            "label": "MEDIUM"},
}
TIER_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}


# ── Data loader ────────────────────────────────────────────────────────────────

def _log_path(date_str: str = None) -> str:
    d = date_str or datetime.date.today().isoformat()
    return os.path.join(_SCREENER_DIR, f"intraday_log_{d}.json")


def _load_alerts(date_str: str = None) -> list:
    path = _log_path(date_str)
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


# ── HTML helpers ───────────────────────────────────────────────────────────────

def _tier_badge(tier: str) -> str:
    cfg = TIER_CFG.get(tier, TIER_CFG["MEDIUM"])
    cls = f'class="badge {cfg["badge"]}"' if cfg["badge"] else f'style="color:{cfg["css"]};font-family:var(--font-mono);font-size:11px"'
    return f'<span {cls}>{cfg["icon"]} {cfg["label"]}</span>'


def _move_cell(pct: float) -> str:
    sign  = "+" if pct >= 0 else ""
    color = "var(--gain)" if pct >= 0 else "var(--loss)"
    return f'<span style="color:{color};font-family:var(--font-mono);font-weight:700">{sign}{pct:.1f}%</span>'


def _vol_cell(ratio: float) -> str:
    color = "var(--loss)" if ratio >= 5 else ("var(--warn)" if ratio >= 3 else "#64748B")
    return f'<span style="color:{color};font-family:var(--font-mono);font-weight:700">{ratio:.1f}×</span>'


def _exch_badge(exch: str) -> str:
    color = "#7C6EFA" if exch == "NSE" else "#00D4AA"
    return f'<span style="color:{color};font-family:var(--font-mono);font-size:10px">{exch}</span>'


def _fmt_time(ts: str) -> str:
    if not ts:
        return "—"
    try:
        return datetime.datetime.fromisoformat(ts).strftime("%H:%M")
    except Exception:
        return ts[:5]


# ── Main renderer ──────────────────────────────────────────────────────────────

def render_alerts_tab():
    # ── Auto-refresh ──────────────────────────────────────────────────────────
    now  = datetime.datetime.now()
    last = st.session_state.get("alerts_last_refreshed")
    if last and (now - last).total_seconds() >= AUTO_REFRESH_SECS:
        st.session_state["alerts_last_refreshed"] = now
        st.rerun()

    # ── Header ────────────────────────────────────────────────────────────────
    col_title, col_meta, col_btn = st.columns([3, 3, 1])
    with col_title:
        st.markdown(
            '<div class="section-header">🚨 Volume Spike Alerts</div>',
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
        if st.button("🔄 Refresh", key="btn_refresh_alerts", use_container_width=True):
            st.session_state["alerts_last_refreshed"] = datetime.datetime.now()
            st.rerun()

    st.markdown(
        '<p style="color:var(--text-muted);font-size:12px;margin-top:-8px">'
        "Adaptive scan: NSE + BSE ~3-5K stocks every 10 min. "
        "🔴 CRITICAL / 🟠 HIGH trigger email. 🟡 MEDIUM logged only."
        "</p>",
        unsafe_allow_html=True,
    )

    # ── Tier filter ───────────────────────────────────────────────────────────
    filt_col, _, __ = st.columns([2, 2, 2])
    with filt_col:
        tier_filter = st.selectbox(
            "Filter by tier",
            options=["All", "CRITICAL", "HIGH", "MEDIUM"],
            index=0,
            key="alerts_tier_filter",
            label_visibility="collapsed",
        )

    # ── Load data ─────────────────────────────────────────────────────────────
    alerts = _load_alerts()
    if not last:
        st.session_state["alerts_last_refreshed"] = now

    if not alerts:
        st.markdown(
            '<div style="text-align:center;padding:60px;color:var(--text-muted)">'
            "<b>No alerts logged yet today.</b><br><br>"
            "Engine runs every 10 min during market hours (9:20–15:20).<br>"
            '<code style="font-size:12px">python3 swing_screener/intraday_alert.py --scan</code>'
            " to force a scan now."
            "</div>",
            unsafe_allow_html=True,
        )
        return

    # ── Filter & sort ─────────────────────────────────────────────────────────
    if tier_filter != "All":
        alerts = [a for a in alerts if a.get("tier") == tier_filter]

    alerts = sorted(
        alerts,
        key=lambda x: (TIER_ORDER.get(x.get("tier", "MEDIUM"), 2), -abs(x.get("price_chg", 0))),
    )

    # ── KPI row ───────────────────────────────────────────────────────────────
    all_alerts = _load_alerts()
    n_crit = sum(1 for a in all_alerts if a.get("tier") == "CRITICAL")
    n_high = sum(1 for a in all_alerts if a.get("tier") == "HIGH")
    n_med  = sum(1 for a in all_alerts if a.get("tier") == "MEDIUM")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">🔴 Critical</div>'
            f'<div class="kpi-value" style="color:var(--loss)">{n_crit}</div></div>',
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">🟠 High</div>'
            f'<div class="kpi-value" style="color:var(--warn)">{n_high}</div></div>',
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">🟡 Medium</div>'
            f'<div class="kpi-value" style="color:#64748B">{n_med}</div></div>',
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">Total Today</div>'
            f'<div class="kpi-value">{len(all_alerts)}</div></div>',
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    if not alerts:
        st.markdown(
            f'<p style="color:var(--text-muted);font-size:12px">No {tier_filter} alerts today.</p>',
            unsafe_allow_html=True,
        )
        return

    # ── Alert table ───────────────────────────────────────────────────────────
    cols = "50px 120px 55px 110px 90px 90px 75px 90px"
    header_html = (
        f'<div style="display:grid;grid-template-columns:{cols};'
        "gap:0;padding:6px 10px;background:var(--bg-glass);border-radius:8px 8px 0 0;"
        "border:1px solid var(--border);font-family:var(--font-mono);font-size:10.5px;"
        'color:var(--text-muted);font-weight:700;letter-spacing:0.04em">'
        "<div>Time</div>"
        "<div>Symbol</div>"
        "<div>Exch</div>"
        "<div>Tier</div>"
        "<div style='text-align:right'>Price</div>"
        "<div style='text-align:right'>Move</div>"
        "<div style='text-align:right'>Vol Ratio</div>"
        "<div style='text-align:right'>Volume</div>"
        "</div>"
    )
    st.markdown(header_html, unsafe_allow_html=True)

    for i, a in enumerate(alerts):
        tier     = a.get("tier", "MEDIUM")
        border_t = "" if i == 0 else "border-top:none;"

        if tier == "CRITICAL":
            bg = "background:rgba(239,68,68,0.06);"
        elif tier == "HIGH":
            bg = "background:rgba(245,158,11,0.04);"
        else:
            bg = ""

        price_str  = f"₹{a['price']:,.2f}" if a.get("price") else "—"
        vol_str    = f"{a['volume']:,}" if a.get("volume") else "—"

        row_html = (
            f'<div style="display:grid;grid-template-columns:{cols};'
            f"gap:0;padding:8px 10px;border:1px solid var(--border);{border_t}{bg}"
            f'font-family:var(--font-mono);font-size:11px;color:var(--text-primary);align-items:center">'
            f"<div style='color:var(--text-muted);font-size:10px'>{_fmt_time(a.get('logged_at', ''))}</div>"
            f"<div style='font-weight:700'>{a.get('symbol', '—')}</div>"
            f"<div>{_exch_badge(a.get('exchange', ''))}</div>"
            f"<div>{_tier_badge(tier)}</div>"
            f"<div style='text-align:right;color:var(--text-secondary)'>{price_str}</div>"
            f"<div style='text-align:right'>{_move_cell(a.get('price_chg', 0))}</div>"
            f"<div style='text-align:right'>{_vol_cell(a.get('vol_ratio', 0))}</div>"
            f"<div style='text-align:right;color:var(--text-muted);font-size:10px'>{vol_str}</div>"
            "</div>"
        )
        st.markdown(row_html, unsafe_allow_html=True)

    st.markdown(
        '<div style="height:2px;border-radius:0 0 8px 8px;border:1px solid var(--border);border-top:none"></div>',
        unsafe_allow_html=True,
    )

    # ── Footer ────────────────────────────────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(
        '<p style="color:var(--text-muted);font-size:11px;font-family:var(--font-mono)">'
        "Data via yfinance (~15 min delay). Always run pretrade check before acting on an alert. "
        "🔴/🟠 triggers email · 🟡 logged only · 60 min cooldown per symbol."
        "</p>",
        unsafe_allow_html=True,
    )
