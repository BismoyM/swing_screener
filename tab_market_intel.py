#!/usr/bin/env python3
"""tab_market_intel.py — Streamlit presentation for market intelligence."""

import datetime
import streamlit as st

from ui_components import empty_state

_PANEL_CSS = """
<style>
.mi-wrap { color:#F5F5F5; }
.mi-title { color:#F59E0B; font-weight:700; margin:0 0 8px 0; }
.mi-sub { color:#A3A3A3; font-size:12px; margin:0 0 14px 0; }
.mi-grid { border:1px solid #262626; border-radius:14px; overflow:hidden; background:#141414; }
.mi-header, .mi-row { display:grid; font-family:'JetBrains Mono', monospace; font-size:11px; }
.mi-header { background:#171717; color:#A3A3A3; font-weight:700; letter-spacing:.03em; }
.mi-header > div, .mi-row > div { padding:9px 10px; border-bottom:1px solid #262626; }
.mi-row:last-child > div { border-bottom:none; }
.mi-row.top3 { background:rgba(34,197,94,0.08); }
.mi-badge { display:inline-block; padding:4px 8px; border-radius:999px; font-size:11px; font-weight:700; margin:2px 6px 2px 0; }
.mi-badge.green { background:rgba(34,197,94,0.12); color:#86EFAC; border:1px solid rgba(34,197,94,0.25); }
.mi-badge.red { background:rgba(239,68,68,0.12); color:#FCA5A5; border:1px solid rgba(239,68,68,0.25); }
.mi-badge.amber { background:rgba(245,158,11,0.12); color:#FCD34D; border:1px solid rgba(245,158,11,0.25); }
.mi-badge.blue { background:rgba(59,130,246,0.12); color:#93C5FD; border:1px solid rgba(59,130,246,0.25); }
.mi-flow-box { background:#141414; border:1px solid #262626; border-radius:14px; padding:14px; min-height:118px; }
.mi-flow-h { color:#F59E0B; font-weight:700; margin-bottom:10px; }
.mi-bar-shell { height:10px; background:#0C0C0C; border:1px solid #262626; border-radius:999px; overflow:hidden; }
.mi-bar-fill { height:100%; background:linear-gradient(90deg,#F59E0B,#22C55E); }
.mi-mini { color:#A3A3A3; font-size:11px; font-family:'JetBrains Mono', monospace; }
</style>
"""


def _load_sector_results():
    from dataclasses import asdict
    from sector_engine import get_cached_results
    results = get_cached_results()
    # SectorResult is a dataclass — convert to dicts so render code can use .get()
    if results and hasattr(results[0], '__dataclass_fields__'):
        return [asdict(r) for r in results]
    return results  # already dicts (legacy path)


def _load_flow():
    from sector_rotation import get_rotation_flow, get_money_flow_summary
    return get_rotation_flow(), get_money_flow_summary()



@st.cache_data(ttl=300, show_spinner=False)
def _load_sector_leaders_for_tab(sector):
    from sector_leaders import get_sector_leaders
    return get_sector_leaders(sector, top_n=8)


@st.cache_data(ttl=1800, show_spinner=False)
def _load_pead():
    from pead_screener import get_pead_summary
    return get_pead_summary()


@st.cache_data(ttl=600, show_spinner=False)
def _load_reentry():
    from reentry_signals import get_reentry_candidates
    return get_reentry_candidates()


@st.cache_data(ttl=300, show_spinner=False)
def _load_breadth():
    from breadth import get_breadth_data
    return get_breadth_data()


@st.cache_data(ttl=300, show_spinner=False)
def _load_market_decision():
    from decision_engine import get_market_decision
    return get_market_decision()


_ACTION_MAP = {
    'DEPLOY':  ('ENTRY',   '#22C55E', 'rgba(34,197,94,0.12)',  'rgba(34,197,94,0.35)'),
    'WAIT':    ('WAIT',    '#F59E0B', 'rgba(245,158,11,0.12)', 'rgba(245,158,11,0.35)'),
    'CAUTION': ('HOLD',    '#F97316', 'rgba(249,115,22,0.12)', 'rgba(249,115,22,0.35)'),
    'EXIT':    ('EXIT',    '#EF4444', 'rgba(239,68,68,0.12)',  'rgba(239,68,68,0.35)'),
}

_REGIME_ICON = {
    'BULL': '📈', 'BEAR': '📉', 'SIDEWAYS': '➡️',
    'RECOVERY': '🔄', 'DISTRIBUTION': '⚠️',
}


def _render_market_pulse():
    md     = _load_market_decision() or {}
    brd    = _load_breadth() or {}
    scores = _load_sector_results() or []

    raw_action   = (md.get('action') or 'WAIT').upper()
    label, color, bg, border = _ACTION_MAP.get(raw_action, _ACTION_MAP['WAIT'])
    regime       = md.get('regime', 'UNKNOWN')
    regime_icon  = _REGIME_ICON.get(regime, '→')
    nifty        = md.get('nifty_price')
    vix          = md.get('vix')
    vix_label    = md.get('vix_label', '—')
    b_score      = brd.get('breadth_score', 0)
    b_label      = brd.get('breadth_label', '—')
    notes        = brd.get('notes') or []
    signals      = md.get('regime_signals') or []

    # LEADING/LAGGING from the same sector_rotation scores used by the chart,
    # sorted by 5-day return so pulse and table always agree
    if scores:
        _by5d    = sorted(scores, key=lambda r: float(r.get('return_5d') or 0), reverse=True)
        strongest = _by5d[0].get('name', '—')
        _ret5d_l  = float(_by5d[0].get('return_5d') or 0)
        weakest   = _by5d[-1].get('name', '—')
        _ret5d_w  = float(_by5d[-1].get('return_5d') or 0)
    else:
        strongest = brd.get('strongest_sector', '—')
        weakest   = brd.get('weakest_sector', '—')
        _ret5d_l  = 0.0
        _ret5d_w  = 0.0

    _lead_str = '{0} ({1:+.1f}%)'.format(strongest, _ret5d_l) if _ret5d_l else strongest
    _lag_str  = '{0} ({1:+.1f}%)'.format(weakest,   _ret5d_w) if _ret5d_w else weakest

    # ── Action pill ───────────────────────────────────────────────────────────
    nifty_str = '₹{:,.0f}'.format(nifty) if nifty else '—'
    vix_str   = '{:.2f}'.format(vix) if vix else '—'

    # Data-age label — _load_market_decision() TTL is 300 s; show check time so
    # the trader knows the price is at most 5 minutes old.
    _pulse_checked = datetime.datetime.now().strftime('%H:%M IST')

    pulse_html = (
        '<div style="background:{bg};border:1px solid {border};border-radius:16px;padding:18px 20px;margin-bottom:16px">'
        '<div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">'
        '<div style="background:{color};color:#0A0A0A;font-weight:900;font-size:20px;'
        'padding:8px 22px;border-radius:999px;letter-spacing:.05em;font-family:JetBrains Mono,monospace">'
        '{label}</div>'
        '<div style="display:flex;gap:24px;flex-wrap:wrap;align-items:center">'
        '<div><span style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace">REGIME</span>'
        '<br><span style="color:#F5F5F5;font-weight:700">{regime_icon} {regime}</span></div>'
        '<div><span style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace">NIFTY</span>'
        '<br><span style="color:#F5F5F5;font-weight:700">{nifty}</span>'
        '<br><span style="color:#6B7280;font-size:9px">≤5 min · {checked}</span></div>'
        '<div><span style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace">VIX</span>'
        '<br><span style="color:#F5F5F5;font-weight:700">{vix} <span style="color:#A3A3A3;font-weight:400">({vix_lbl})</span></span></div>'
        '<div><span style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace">BREADTH</span>'
        '<br><span style="color:#F5F5F5;font-weight:700">{b_score} <span style="color:#A3A3A3;font-weight:400">({b_lbl})</span></span></div>'
        '<div><span style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace">LEADING (5D)</span>'
        '<br><span style="color:#86EFAC;font-weight:700">{lead}</span></div>'
        '<div><span style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace">LAGGING (5D)</span>'
        '<br><span style="color:#FCA5A5;font-weight:700">{lag}</span></div>'
        '</div></div>'
    ).format(
        bg=bg, border=border, color=color, label=label,
        regime_icon=regime_icon, regime=regime,
        nifty=nifty_str, vix=vix_str, vix_lbl=vix_label,
        b_score=b_score, b_lbl=b_label,
        lead=_lead_str, lag=_lag_str,
        checked=_pulse_checked,
    )

    # ── Signal bullets ────────────────────────────────────────────────────────
    all_bullets = (signals[:3] + notes[:2])
    if all_bullets:
        bullets_html = ''.join(
            '<div style="color:#A3A3A3;font-size:11px;font-family:JetBrains Mono,monospace;'
            'margin-top:6px;padding-left:4px">· {0}</div>'.format(b)
            for b in all_bullets
        )
        pulse_html = pulse_html[:-6] + bullets_html + '</div>'

    pulse_html += '</div>'
    st.markdown(pulse_html, unsafe_allow_html=True)


def _score_bar(score, breakdown=None):
    score = max(0, min(100, int(round(score or 0))))
    filled = max(1, min(20, round(score / 5))) if score > 0 else 0
    empty = 20 - filled
    color = '#22C55E' if score >= 70 else ('#F59E0B' if score >= 55 else '#EF4444')
    breakdown = breakdown or {}
    title = 'Mom: {0:.1f} | Breadth: {1:.1f} | Vol: {2:.1f} | Break: {3:.1f} | Trend: {4:.1f}'.format(
        float(breakdown.get('momentum') or 0),
        float(breakdown.get('breadth') or 0),
        float(breakdown.get('vol') or 0),
        float(breakdown.get('breakout') or 0),
        float(breakdown.get('trend') or 0),
    )
    return (
        '<span title="{4}"><span style="color:{0};font-family:JetBrains Mono,monospace">{1}{2}</span> '
        '<span style="color:{0};font-family:JetBrains Mono,monospace">{3}</span></span>'
    ).format(color, '█' * filled, '░' * empty, score, title)


def _pct(value):
    try:
        value = float(value)
        color = '#22C55E' if value >= 0 else '#EF4444'
        return '<span style="color:{0};font-family:JetBrains Mono,monospace">{1:+.1f}%</span>'.format(color, value)
    except Exception:
        return '<span style="color:#A3A3A3;font-family:JetBrains Mono,monospace">—</span>'


def _coverage_cell(row):
    valid = int(row.get('downloaded_symbols') or 0)
    total = int(row.get('total_symbols') or 0)
    flag = row.get('coverage_flag') or '—'
    color = '#86EFAC' if '✅' in flag else ('#F59E0B' if '⚠' in flag else '#EF4444')
    short_flag = '✅' if '✅' in flag else ('⚠' if '⚠' in flag else '❌')
    return '<span style="color:{0}" title="{3}">{1}/{2} {4}</span>'.format(color, valid, total, flag, short_flag)


def _breadth_cell(row):
    above = int(row.get('breadth_above') or 0)
    total = int(row.get('breadth_total') or 0)
    pct = float(row.get('breadth_pct') or 0)
    color = '#22C55E' if pct >= 80 else ('#F59E0B' if pct >= 60 else '#EF4444')
    return '<span style="color:{0}">{1}/{2} ({3:.0f}%)</span>'.format(color, above, total, pct)


def _badge(text, kind):
    color_map = {
        'green': 'green',
        'red': 'red',
        'amber': 'amber',
        'blue': 'blue',
    }
    css = color_map.get(kind, 'amber')
    return '<span class="mi-badge {0}">{1}</span>'.format(css, text)


def _leader_table(rows):
    cols = '92px 48px 56px 78px 58px 64px 110px'
    parts = [
        '<div class="mi-grid">',
        '<div class="mi-header" style="grid-template-columns:{0}">'.format(cols),
        '<div>Symbol</div><div>Rank</div><div>RS</div><div>Momentum</div><div>Vol</div><div>ATH</div><div>Status</div>',
        '</div>'
    ]
    if not rows:
        parts.append('<div class="mi-row" style="grid-template-columns:{0}"><div>No data</div><div>—</div><div>—</div><div>—</div><div>—</div><div>—</div><div>—</div></div>'.format(cols))
    for row in rows:
        status = []
        if row.get('is_leader'):
            status.append(_badge('Leader', 'green'))
        if row.get('is_emerging'):
            status.append(_badge('Emerging', 'blue'))
        if not status:
            status.append(_badge('Watch', 'amber'))
        parts.append(
            '<div class="mi-row" style="grid-template-columns:{0}">'.format(cols) +
            '<div>{0}</div><div>{1}</div><div>{2:.0f}</div><div>{3:.0f}</div><div>{4:.2f}x</div><div>{5}</div><div>{6}</div></div>'.format(
                row.get('symbol', '—'),
                row.get('sector_rank', '—'),
                float(row.get('rs_score') or 0),
                float(row.get('momentum_score') or 0),
                float(row.get('vol_ratio') or 0),
                '✅' if row.get('near_52w_high') else '—',
                ''.join(status),
            )
        )
    parts.append('</div>')
    return ''.join(parts)


def _pead_class_badge(label):
    kind = {
        'Strong Growth': 'green',
        'Good': 'green',
        'Accelerating': 'green',
        'QoQ Turnaround': 'blue',
        'YoY Turnaround': 'blue',
        'Steady': 'amber',
        'Mixed': 'amber',
        'Deteriorating': 'red',
        'Loss Making': 'red',
    }.get(label, 'amber')
    return _badge(label or 'Unknown', kind)


def _render_sector_detail_panel(row):
    """Score breakdown and constituent drill-down for one sector."""
    sector = row.get('name', '—')
    score = float(row.get('score') or 0)

    # ── Score breakdown ──────────────────────────────────────────────────────
    return_score    = float(row.get('return_score') or 0)
    breadth_pct     = float(row.get('breadth_pct') or 0)
    vol_expansion   = float(row.get('vol_expansion') or 1)
    vol_ratio_score = float(row.get('vol_ratio_score') or 0)
    breakout_pct    = float(row.get('breakout_pct') or 0)
    trend_strength  = float(row.get('trend_strength') or 50)

    components = [
        ('Momentum',  return_score,    40, return_score    * 0.40, '1D/5D/1M returns weighted 20/30/50%'),
        ('Breadth',   breadth_pct,     30, breadth_pct     * 0.30, '{0}/{1} stocks above EMA20'.format(
            row.get('valid_count', 0), row.get('total_count', 0))),
        ('Volume',    vol_ratio_score, 15, vol_ratio_score * 0.15, 'vol_expansion={0:.2f}x (1.0=neutral)'.format(vol_expansion)),
        ('Breakout',  breakout_pct,    10, breakout_pct    * 0.10, '% stocks within 5% of 52w high'),
        ('Trend',     trend_strength,   5, trend_strength  * 0.05, 'price trend proxy (slope/vol)'),
    ]

    cols_w = '130px 80px 60px 90px 1fr'
    breakdown_html = (
        '<div class="mi-grid" style="margin-bottom:16px">'
        '<div class="mi-header" style="grid-template-columns:{0}">'
        '<div>Component</div><div>Score</div><div>Weight</div><div>Contribution</div><div>Source</div>'
        '</div>'.format(cols_w)
    )
    total_check = 0.0
    for comp_name, comp_score, weight, contrib, source in components:
        total_check += contrib
        bar_w = max(0, min(100, int(comp_score)))
        bar_color = '#00D4AA' if comp_score >= 60 else ('#F59E0B' if comp_score >= 40 else '#EF4444')
        breakdown_html += (
            '<div class="mi-row" style="grid-template-columns:{0}">'
            '<div style="color:#F5F5F5">{1}</div>'
            '<div><span style="color:{2};font-family:JetBrains Mono,monospace">{3:.0f}</span></div>'
            '<div style="color:#A3A3A3">{4}%</div>'
            '<div style="color:#F5F5F5;font-family:JetBrains Mono,monospace">{5:+.1f}</div>'
            '<div style="color:#737373;font-size:11px">{6}</div>'
            '</div>'.format(cols_w, comp_name, bar_color, comp_score, weight, contrib, source)
        )
    breakdown_html += (
        '<div class="mi-row" style="grid-template-columns:{0};border-top:1px solid #333;margin-top:4px">'
        '<div style="color:#F5F5F5;font-weight:600">Final Score</div>'
        '<div></div><div style="color:#A3A3A3">100%</div>'
        '<div style="color:#00D4AA;font-family:JetBrains Mono,monospace;font-weight:600">{1:.1f}</div>'
        '<div style="color:#737373;font-size:11px">∑ weighted components</div>'
        '</div></div>'.format(cols_w, score)
    )
    st.markdown(breakdown_html, unsafe_allow_html=True)

    # ── Constituent stocks ────────────────────────────────────────────────────
    stock_details = row.get('stock_details') or []
    if not stock_details:
        st.markdown(
            empty_state("📦", "No constituent stock data", "Constituent details are not available for this sector right now."),
            unsafe_allow_html=True,
        )
        return

    cols_s = '110px 90px 90px 80px 80px 80px 90px'
    stocks_html = (
        '<div class="mi-grid">'
        '<div class="mi-header" style="grid-template-columns:{0}">'
        '<div>Symbol</div><div>Close</div><div>EMA20</div>'
        '<div title="Close >= EMA20">Above EMA</div>'
        '<div title="5d avg vol / 20d avg vol">Vol Ratio</div>'
        '<div title="Within 5% of 52-week high">52w High</div>'
        '<div>Status</div>'
        '</div>'.format(cols_s)
    )
    for sd in stock_details:
        sym = sd.get('symbol', '—')
        status = sd.get('status', 'ok')
        if status != 'ok':
            label = 'No data' if status == 'no_data' else 'Insufficient'
            stocks_html += (
                '<div class="mi-row" style="grid-template-columns:{0}">'
                '<div style="color:#F5F5F5">{1}</div>'
                '<div colspan="6" style="color:#EF4444">{2}</div>'
                '<div>—</div><div>—</div><div>—</div><div>—</div><div>—</div>'
                '</div>'.format(cols_s, sym, label)
            )
            continue
        close = sd.get('close', 0)
        ema20 = sd.get('ema20', 0)
        above = sd.get('above_ema20', False)
        vr = sd.get('vol_ratio', 1.0)
        near52 = sd.get('near_52w_high', False)
        high52 = sd.get('high_52w', 0)
        above_color = '#22C55E' if above else '#EF4444'
        vr_color = '#22C55E' if vr >= 1.2 else ('#F59E0B' if vr >= 0.8 else '#EF4444')
        stocks_html += (
            '<div class="mi-row" style="grid-template-columns:{0}">'
            '<div style="color:#F5F5F5;font-weight:600">{1}</div>'
            '<div style="font-family:JetBrains Mono,monospace">{2:.2f}</div>'
            '<div style="font-family:JetBrains Mono,monospace">{3:.2f}</div>'
            '<div style="color:{4}">{5}</div>'
            '<div style="color:{6};font-family:JetBrains Mono,monospace">{7:.2f}x</div>'
            '<div>{8}</div>'
            '<div>{9}</div>'
            '</div>'.format(
                cols_s, sym, close, ema20,
                above_color, 'YES' if above else 'NO',
                vr_color, vr,
                '✅ {0:.0f}'.format(high52) if near52 else '—',
                _badge('EMA+', 'green') if above else _badge('EMA-', 'red'),
            )
        )
    stocks_html += '</div>'
    st.markdown(stocks_html, unsafe_allow_html=True)


def _render_sector_rotation_panel(results, summary):
    if not results:
        st.info("⏳ Sector data is computing in the background (~45s on first load). Refresh the page in a minute to see results.")
        return

    st.markdown('<div class="mi-title">Sector Leaderboard</div>', unsafe_allow_html=True)
    cols = '48px 130px 180px 60px 60px 60px 110px 94px 76px'
    table_parts = [
        '<div class="mi-grid">',
        '<div class="mi-header" style="grid-template-columns:{0}">'.format(cols),
        '<div>Rank</div><div>Sector</div><div>Score</div>'
        '<div>1D</div><div>5D</div><div>1M</div>'
        '<div>Breadth</div><div>Coverage</div><div>Vol Exp</div>',
        '</div>'
    ]
    medals = {1: '🥇', 2: '🥈', 3: '🥉'}
    for row in results:
        rank = row.get('rank', 0)
        top3 = ' top3' if rank <= 3 else ''
        table_parts.append(
            '<div class="mi-row{0}" style="grid-template-columns:{1}">'.format(top3, cols) +
            '<div>{0}</div>'
            '<div>{1}</div>'
            '<div>{2}</div>'
            '<div>{3}</div><div>{4}</div><div>{5}</div>'
            '<div>{6}</div>'
            '<div>{7}</div>'
            '<div>{8:.2f}x</div>'
            '</div>'.format(
                medals.get(rank, rank),
                row.get('name', '—'),
                (_badge('Unreliable', 'amber') if row.get('unreliable') else _score_bar(row.get('score', 0), row.get('score_breakdown'))),
                _pct(row.get('return_1d')),
                _pct(row.get('return_5d')),
                _pct(row.get('return_1m')),
                _breadth_cell(row),
                _coverage_cell(row),
                float(row.get('vol_expansion') or 0),
            )
        )
    table_parts.append('</div>')
    st.markdown(''.join(table_parts), unsafe_allow_html=True)

    # ── Sector Audit drill-down ────────────────────────────────────────────
    st.markdown('<br><div class="mi-title">Sector Audit</div>', unsafe_allow_html=True)
    sector_names = [r.get('name', '') for r in results if r.get('name')]
    audit_sector = st.selectbox(
        'Select a sector to inspect every intermediate calculation:',
        sector_names,
        index=0,
        key='sector_audit_select',
        label_visibility='visible',
    )
    audit_row = next((r for r in results if r.get('name') == audit_sector), None)
    if audit_row:
        _render_sector_detail_panel(audit_row)

    st.markdown('<br><div class="mi-title">Money Flow</div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="mi-flow-box"><div class="mi-flow-h">Strong Sectors</div>{0}</div>'.format(''.join(_badge(name, 'green') for name in (summary.get('strong') or [])) or _badge('None', 'amber')), unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="mi-flow-box"><div class="mi-flow-h">Weak Sectors</div>{0}</div>'.format(''.join(_badge(name, 'red') for name in (summary.get('weak') or [])) or _badge('None', 'amber')), unsafe_allow_html=True)
    st.markdown(
        '<div class="mi-flow-box" style="margin-top:12px">'
        '<div class="mi-flow-h">Rotation Signals</div>'
        '<div style="margin-bottom:10px"><span class="mi-mini">Rotating In</span><br>{0}</div>'
        '<div><span class="mi-mini">Rotating Out</span><br>{1}</div>'
        '</div>'.format(
            ''.join(_badge('↗ ' + name, 'green') for name in (summary.get('rotating_in') or [])) or _badge('None', 'amber'),
            ''.join(_badge('↘ ' + name, 'red') for name in (summary.get('rotating_out') or [])) or _badge('None', 'amber'),
        ),
        unsafe_allow_html=True,
    )

    st.markdown('<br><div class="mi-title">Sector Breadth</div>', unsafe_allow_html=True)
    breadth_parts = []
    for row in results[:5]:
        width = max(0.0, min(100.0, float(row.get('breadth_pct') or 0)))
        breadth_parts.append(
            '<div style="background:#141414;border:1px solid #262626;border-radius:14px;padding:12px;margin-bottom:10px">'
            '<div style="display:flex;justify-content:space-between;gap:12px;margin-bottom:8px">'
            '<span style="color:#F5F5F5">{0}</span>'
            '<span class="mi-mini">EMA20 {1}/{2} ({3:.0f}%) · Vol {4:.2f}x</span>'
            '</div>'
            '<div class="mi-bar-shell"><div class="mi-bar-fill" style="width:{3:.0f}%"></div></div>'
            '</div>'.format(
                row.get('name', '—'),
                int(row.get('breadth_above') or 0),
                int(row.get('breadth_total') or 0),
                float(row.get('breadth_pct') or 0),
                float(row.get('vol_expansion') or 0),
                width,
            )
        )
    st.markdown(''.join(breadth_parts), unsafe_allow_html=True)

    st.markdown('<br><div class="mi-title">Sector Leaders</div>', unsafe_allow_html=True)
    for row in results[:3]:
        sector = row.get('name')
        label_score = 'unreliable' if row.get('unreliable') else '{0:.0f}'.format(float(row.get('score') or 0))
        with st.expander('{0} {1} · score {2} · {3}/{4} {5}'.format(row.get('trend_icon', '→'), sector, label_score, int(row.get('downloaded_symbols') or 0), int(row.get('total_symbols') or 0), row.get('coverage_flag') or '—'), expanded=(row.get('rank') == 1)):
            leaders = row.get('leaders') or _load_sector_leaders_for_tab(sector) or []
            if leaders:
                st.markdown(_leader_table(leaders), unsafe_allow_html=True)
            else:
                coverage_pct = float(row.get('coverage_pct') or 0)
                downloaded = int(row.get('downloaded_symbols') or 0)
                total = int(row.get('total_symbols') or 0)
                if coverage_pct < 50:
                    msg = f'❌ Unreliable — only {downloaded}/{total} symbols downloaded'
                elif coverage_pct < 80:
                    msg = f'⚠ Downloaded {downloaded}/{total} symbols — insufficient leader data'
                else:
                    msg = f'No leader stocks identified (all {downloaded} symbols below threshold)'
                st.info(msg)


def _render_pead_panel(scores):
    pead = _load_pead() or {}
    rows = pead.get('rows') or []
    k1, k2, k3, k4 = st.columns(4)
    k1.metric('BUY', pead.get('buy_count', 0))
    k2.metric('WATCH', pead.get('watch_count', 0))
    k3.metric('Top sector', pead.get('top_sector') or '—')
    k4.metric('Scan time', pead.get('generated_at', '—')[-8:] if pead.get('generated_at') else '—')

    if st.button('Run Fresh Scan', key='mi-pead-refresh'):
        _load_pead.clear()
        st.rerun()

    st.markdown('<div class="mi-title">BUY / WATCH Signals</div>', unsafe_allow_html=True)
    cols = '90px 140px 120px 92px 92px 62px 62px 62px 86px'
    parts = [
        '<div class="mi-grid">',
        '<div class="mi-header" style="grid-template-columns:{0}">'.format(cols),
        '<div>Symbol</div><div>PEAD Class</div><div>Earnings Score</div><div>Tech Score</div><div>Combined</div><div>RSI</div><div>ADX</div><div>Vol</div><div>Signal</div>',
        '</div>'
    ]
    if not rows:
        parts.append(
            '<div class="mi-row" style="grid-template-columns:{0}">'
            '<div>No signals</div><div>—</div><div>—</div><div>—</div><div>—</div><div>—</div><div>—</div><div>—</div><div>—</div>'
            '</div>'.format(cols)
        )
    for row in rows:
        tint = 'rgba(34,197,94,0.08)' if row.get('signal') == 'BUY' else 'rgba(245,158,11,0.08)'
        parts.append(
            '<div class="mi-row" style="grid-template-columns:{0};background:{1}">'.format(cols, tint) +
            '<div>{0}</div><div>{1}</div><div>{2}</div><div>{3}</div><div>{4}</div><div>{5}</div><div>{6}</div><div>{7}</div><div>{8}</div></div>'.format(
                row.get('symbol', '—'),
                _pead_class_badge(row.get('pead_class')),
                int(round(float(row.get('earnings_score') or 0))),
                int(round(float(row.get('tech_score') or 0))),
                float(row.get('combined_score') or 0),
                '—' if row.get('rsi') is None else '{0:.1f}'.format(float(row.get('rsi'))),
                '—' if row.get('adx') is None else '{0:.1f}'.format(float(row.get('adx'))),
                '—' if row.get('vol_ratio') is None else '{0:.2f}x'.format(float(row.get('vol_ratio'))),
                _badge(row.get('signal', '—'), 'green' if row.get('signal') == 'BUY' else 'amber'),
            )
        )
    parts.append('</div>')
    st.markdown(''.join(parts), unsafe_allow_html=True)


def _render_reentry_panel():
    rows = _load_reentry() or []
    if not rows:
        st.markdown(
            empty_state("♻️", "No re-entry candidates", "No re-entry candidates were found in the last 30 days."),
            unsafe_allow_html=True,
        )
        return
    cols = '90px 100px 86px 100px 96px 60px 92px 78px'
    parts = [
        '<div class="mi-grid">',
        '<div class="mi-header" style="grid-template-columns:{0}">'.format(cols),
        '<div>Symbol</div><div>Original Exit</div><div>Days Since</div><div>Current Price</div><div>Near EMA21</div><div>RSI</div><div>Confidence</div><div>Signal</div>',
        '</div>'
    ]
    for row in rows:
        parts.append(
            '<div class="mi-row" style="grid-template-columns:{0};background:{1}">'.format(cols, 'rgba(34,197,94,0.08)' if row.get('reentry_signal') else 'rgba(245,158,11,0.08)') +
            '<div>{0}</div><div>{1}</div><div>{2}</div><div>{3}</div><div>{4}</div><div>{5}</div><div>{6}</div><div>{7}</div></div>'.format(
                row.get('symbol', '—'),
                '—' if row.get('original_exit_price') is None else '₹{0:,.2f}'.format(float(row.get('original_exit_price'))),
                row.get('days_since_exit', '—') if row.get('days_since_exit') is not None else '—',
                '—' if row.get('current_price') is None else '₹{0:,.2f}'.format(float(row.get('current_price'))),
                'Yes' if row.get('near_ema21') else 'No',
                '—' if row.get('rsi') is None else '{0:.1f}'.format(float(row.get('rsi'))),
                int(round(float(row.get('confidence') or 0))),
                _badge('RE-ENTER' if row.get('reentry_signal') else 'WATCH', 'green' if row.get('reentry_signal') else 'amber'),
            )
        )
    parts.append('</div>')
    st.markdown(''.join(parts), unsafe_allow_html=True)


def render_market_intel_tab():
    import streamlit as st
    from sector_engine import is_sector_refreshing
    st.markdown(_PANEL_CSS, unsafe_allow_html=True)
    scores = _load_sector_results() or []
    _flow, summary = _load_flow()

    if scores and is_sector_refreshing():
        st.caption("⏳ Showing cached sector data — fresh data computing in background (~45s). Page will auto-update.")

    st.markdown('<div class="mi-wrap">', unsafe_allow_html=True)
    st.markdown('<div class="mi-title">📊 Market Intelligence Engine</div><div class="mi-sub">Sector rotation, breadth, leadership, and earnings-drift setups for NSE swing trading.</div>', unsafe_allow_html=True)
    _render_market_pulse()

    _it1, _it2, _it3 = st.tabs(["📊 Sector Rotation", "🧠 PEAD + Momentum", "🔄 Re-entry"])
    with _it1:
        _render_sector_rotation_panel(scores, summary)
    with _it2:
        _render_pead_panel(scores)
    with _it3:
        _render_reentry_panel()

    st.markdown('</div>', unsafe_allow_html=True)
