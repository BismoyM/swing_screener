#!/usr/bin/env python3
"""
dashboard/app.py — Phase 9: Streamlit Dashboard

Run: streamlit run dashboard/app.py
     (from the swing_screener/ directory)

Tabs:
  1. Today's Picks  — top candidates with scores and trade setup
  2. Market Regime  — Nifty regime + sector heatmap
  3. Portfolio      — holdings momentum, sector allocation
  4. Journal        — open trades, stats, P&L
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
import pandas as pd
from datetime import datetime

# ── Page config ──────────────────────────────────────────────
st.set_page_config(
    page_title="NSE Swing Screener",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Styling ───────────────────────────────────────────────────
st.markdown("""
<style>
    .metric-card {background:#f0f2f6;border-radius:8px;padding:12px;margin:4px 0}
    .bull {color:#27ae60;font-weight:bold}
    .bear {color:#e74c3c;font-weight:bold}
    .neutral {color:#f39c12;font-weight:bold}
    .stTabs [data-baseweb="tab"] {font-size:15px;font-weight:600}
</style>
""", unsafe_allow_html=True)

st.title("📊 NSE Swing Screener Dashboard")
st.caption(f"Last updated: {datetime.now().strftime('%d %b %Y  %H:%M')}")


# ── Data loaders (cached for 10 minutes) ──────────────────────

@st.cache_data(ttl=600)
def load_screener_data():
    """Run screener (fast mode) and return top candidates + regime info."""
    try:
        from config import (CAPITAL, RISK_PER_TRADE_PCT, ATR_STOP_MULTIPLIER,
                            RR_T1, RR_T2, RR_T3, EXIT_PCT_T1, EXIT_PCT_T2, EXIT_PCT_T3,
                            WATCHLIST, BENCHMARK, RS_PERIOD, MIN_SCORE,
                            SECTOR_MAP, MY_WATCHLIST, CRITERIA)
        from fetch import get_ohlcv, get_fii_dii, tv_batch
        from technical import add_all, relative_strength
        from regime import detect_regime
        from main import (analyse_stock, nifty_trend_label, sector_performance,
                          _build_sym_sector_map, score_sector_rotation,
                          get_watchlist_movers)
        from risk import atr_stop, calculate_trade, entry_zone
        from technical import add_ema

        scan_list   = list(dict.fromkeys(WATCHLIST + MY_WATCHLIST))
        fii_dii     = get_fii_dii()
        all_syms    = list(dict.fromkeys(scan_list + [BENCHMARK]))
        price_data  = get_ohlcv(all_syms, days=450)
        nifty_raw   = price_data.pop(BENCHMARK, None)

        if nifty_raw is not None:
            nifty_df    = add_ema(nifty_raw.copy(), [21, 50, 200])
            nifty_trend = nifty_trend_label(nifty_df)
            regime      = detect_regime(nifty_df)
        else:
            nifty_df    = None
            nifty_trend = 'Unknown'
            regime      = detect_regime(None)

        for sym in list(price_data.keys()):
            try:
                price_data[sym] = add_all(price_data[sym], CRITERIA)
            except Exception:
                del price_data[sym]

        sym_sector   = _build_sym_sector_map()
        sector_rs_map = {}
        if nifty_df is not None:
            for sec_name, avg_rs, _ in sector_performance(price_data, nifty_df):
                sector_rs_map[sec_name] = avg_rs

        candidates = []
        for symbol, df in price_data.items():
            if len(df) < 200:
                continue
            sym_sec = sym_sector.get(symbol, 'Unknown')
            sec_rs  = sector_rs_map.get(sym_sec, 1.0)
            result  = analyse_stock(symbol, df, {}, nifty_df, fii_dii, nifty_trend,
                                    sector_rs=sec_rs)
            if result:
                candidates.append(result)

        effective_min_score = MIN_SCORE + regime['min_score_adj']
        qualified = [c for c in candidates if c['confidence'] >= effective_min_score]
        qualified.sort(key=lambda x: x['confidence'], reverse=True)
        top = qualified[:10]

        trades = []
        eff_risk = RISK_PER_TRADE_PCT * regime['position_size_pct'] / 100
        for stock in top:
            stop            = atr_stop(stock['price'], stock['atr'], ATR_STOP_MULTIPLIER)
            ez_low, ez_high = entry_zone(stock['price'], stock['atr'], stock.get('ema21'))
            trade           = calculate_trade(stock['price'], stop, CAPITAL, eff_risk,
                                              RR_T1, RR_T2, RR_T3,
                                              EXIT_PCT_T1, EXIT_PCT_T2, EXIT_PCT_T3)
            if trade:
                trade['entry_zone_low']  = ez_low
                trade['entry_zone_high'] = ez_high
            trades.append(trade or {})

        sector_data = sector_performance(price_data, nifty_df) if nifty_df is not None else []
        movers      = get_watchlist_movers(price_data)

        return {
            'candidates': top,
            'trades':     trades,
            'regime':     regime,
            'sector_data': sector_data,
            'movers':     movers,
            'fii_dii':    fii_dii,
            'nifty_trend': nifty_trend,
            'error':      None,
        }
    except Exception as e:
        return {'error': str(e), 'candidates': [], 'trades': [],
                'regime': {}, 'sector_data': [], 'movers': [], 'fii_dii': {}}


@st.cache_data(ttl=600)
def load_portfolio_data():
    """Load holdings momentum via portfolio.py."""
    try:
        from notify import HOLDINGS
        from portfolio import analyse_portfolio
        from fetch import get_ohlcv
        from technical import add_ema
        from config import SECTOR_MAP, BENCHMARK, CRITERIA
        from technical import add_all

        syms     = list(dict.fromkeys(HOLDINGS + [BENCHMARK]))
        price_data = get_ohlcv(syms, days=200)
        nifty_df = price_data.pop(BENCHMARK, None)
        if nifty_df is not None:
            nifty_df = add_ema(nifty_df.copy(), [21, 50, 200])
        for sym in list(price_data.keys()):
            try:
                price_data[sym] = add_all(price_data[sym], CRITERIA)
            except Exception:
                del price_data[sym]

        return analyse_portfolio(price_data, HOLDINGS, nifty_df, SECTOR_MAP)
    except Exception as e:
        return {'error': str(e)}


def load_journal_data():
    """Load open trades and stats from SQLite journal."""
    try:
        from journal import get_open_trades, get_all_trades, get_stats
        return {
            'open':   get_open_trades(),
            'recent': get_all_trades(limit=20),
            'stats':  get_stats(),
            'error':  None,
        }
    except Exception as e:
        return {'open': [], 'recent': [], 'stats': {}, 'error': str(e)}


# ── Tabs ──────────────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs(
    ["🎯 Today's Picks", "📈 Market Regime", "💼 Portfolio", "📓 Journal"]
)


# ── TAB 1: Today's Picks ──────────────────────────────────────
with tab1:
    col_a, col_b = st.columns([3, 1])
    with col_a:
        st.subheader("Today's Top Candidates")
    with col_b:
        if st.button("🔄 Refresh Data"):
            st.cache_data.clear()

    with st.spinner("Running screener (fast mode)..."):
        data = load_screener_data()

    if data.get('error'):
        st.error(f"Screener error: {data['error']}")
    else:
        candidates = data.get('candidates', [])
        trades     = data.get('trades', [])
        regime     = data.get('regime', {})
        fii_dii    = data.get('fii_dii', {})

        # Market snapshot bar
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            lbl   = regime.get('label', 'UNKNOWN')
            color = {'BULL': 'normal', 'SIDEWAYS': 'off', 'BEAR': 'inverse'}.get(lbl, 'off')
            st.metric("Market Regime", lbl, delta=regime.get('description', ''))
        with c2:
            fii = fii_dii.get('fii_net', 0)
            st.metric("FII Net", f"₹{fii:+,.0f} Cr")
        with c3:
            dii = fii_dii.get('dii_net', 0)
            st.metric("DII Net", f"₹{dii:+,.0f} Cr")
        with c4:
            st.metric("Nifty Trend", data.get('nifty_trend', '—'))

        st.divider()

        if not candidates:
            st.warning("No qualifying candidates today. Market may be in a corrective phase.")
        else:
            st.write(f"**{len(candidates)} qualifying stocks** (score ≥ {50 + regime.get('min_score_adj', 0)})")

            rows = []
            for s, t in zip(candidates, trades):
                ez = f"₹{t.get('entry_zone_low',0):.0f}–₹{t.get('entry_zone_high',0):.0f}" if t else "—"
                rows.append({
                    'Rank':    f"#{candidates.index(s)+1}",
                    'Symbol':  s['symbol'],
                    'Sector':  s.get('sector', '—'),
                    'Score':   s['confidence'],
                    'Price':   f"₹{s['price']:.2f}",
                    'RSI':     round(s.get('rsi', 0), 1),
                    'ADX':     round(s.get('adx', 0), 1),
                    'Vol':     f"{s.get('vol_ratio', 0):.1f}×",
                    'RS':      f"{s.get('rs', 1.0):.2f}×",
                    'EntZone': ez,
                    'Stop':    f"₹{t.get('stop_loss', 0):.2f}" if t else '—',
                    'T1':      f"₹{t.get('target_1', 0):.2f}" if t else '—',
                })

            df_picks = pd.DataFrame(rows)
            st.dataframe(df_picks, use_container_width=True, hide_index=True)

        # Movers section
        movers = data.get('movers', [])
        if movers:
            st.subheader(f"📊 Watchlist Movers ({len(movers)})")
            mrows = [{'Symbol': m['symbol'], 'Change': f"{m['change_pct']:+.1f}%",
                      'Price': f"₹{m['price']:.2f}", 'Volume': f"{m['vol_ratio']:.1f}×avg"}
                     for m in movers]
            st.dataframe(pd.DataFrame(mrows), use_container_width=True, hide_index=True)


# ── TAB 2: Market Regime ──────────────────────────────────────
with tab2:
    st.subheader("Market Regime & Sector Heatmap")
    with st.spinner("Loading..."):
        data = load_screener_data()

    if data.get('error'):
        st.error(data['error'])
    else:
        regime = data.get('regime', {})
        lbl    = regime.get('label', 'UNKNOWN')
        col1, col2 = st.columns([1, 2])
        with col1:
            st.markdown(f"### Regime: {lbl}")
            st.write(regime.get('description', ''))
            st.write(f"Score: **{regime.get('score', 0):+d}**")
            st.write(f"Min score adjustment: **+{regime.get('min_score_adj', 0)}**")
            st.write(f"Position size: **{regime.get('position_size_pct', 100)}%**")

            st.subheader("Signals")
            for sig in regime.get('signals', []):
                st.write(f"• {sig}")

        with col2:
            sector_data = data.get('sector_data', [])
            if sector_data:
                st.subheader("Sector RS vs Nifty (63-day)")
                sec_df = pd.DataFrame(
                    [{'Sector': s, 'RS': rs, 'Stocks': cnt,
                      'Signal': 'STRONG' if rs >= 1.15 else ('RISING' if rs >= 1.05 else
                                'NEUTRAL' if rs >= 0.95 else 'LAGGING')}
                     for s, rs, cnt in sector_data]
                )
                st.dataframe(sec_df, use_container_width=True, hide_index=True)


# ── TAB 3: Portfolio ──────────────────────────────────────────
with tab3:
    st.subheader("Your Holdings")
    with st.spinner("Loading portfolio data..."):
        port = load_portfolio_data()

    if port.get('error'):
        st.error(f"Portfolio error: {port['error']}")
    elif not port:
        st.warning("No portfolio data available.")
    else:
        warnings = port.get('concentration_risk', [])
        for w in warnings:
            st.warning(w)

        col1, col2 = st.columns([2, 1])
        with col1:
            st.subheader(f"Holdings Detail ({port.get('total_count', 0)} stocks)")
            hrows = []
            for h in port.get('holdings_detail', []):
                mom   = h.get('momentum', 'UNKNOWN')
                color = '🟢' if mom == 'BULLISH' else ('🔴' if mom == 'BEARISH' else '🟡')
                hrows.append({
                    'Symbol':    h['symbol'],
                    'Sector':    h.get('sector', '—'),
                    'Price':     f"₹{h['price']:.2f}" if h.get('price') else '—',
                    '1D%':       f"{h.get('change_1d', 0):+.1f}%" if h.get('price') else '—',
                    '1M%':       f"{h.get('change_1m', 0):+.1f}%" if h.get('price') else '—',
                    'vs Nifty':  f"{h.get('rs_vs_nifty', 0):+.1f}%" if h.get('price') else '—',
                    'Momentum':  f"{color} {mom}",
                    'RSI':       h.get('rsi', '—'),
                })
            if hrows:
                st.dataframe(pd.DataFrame(hrows), use_container_width=True, hide_index=True)

        with col2:
            st.subheader("Sector Allocation")
            for sec, cnt, pct in port.get('sector_allocation', []):
                st.write(f"**{sec}** — {cnt} stocks ({pct:.0f}%)")
                st.progress(pct / 100)


# ── TAB 4: Journal ────────────────────────────────────────────
with tab4:
    st.subheader("Trading Journal")
    jdata = load_journal_data()

    if jdata.get('error'):
        st.warning(f"Journal: {jdata['error']}")
    else:
        stats = jdata.get('stats', {})
        if stats.get('total_trades', 0) > 0:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Trades",   stats.get('total_trades', 0))
            c2.metric("Win Rate",       f"{stats.get('win_rate', 0):.1f}%")
            pnl = stats.get('total_pnl', 0)
            c3.metric("Total P&L",      f"₹{pnl:+,.0f}")
            pf  = stats.get('profit_factor', 0)
            c4.metric("Profit Factor",  f"{pf:.2f}" if pf != float('inf') else "∞")
            st.divider()

        # Open trades
        open_trades = jdata.get('open', [])
        st.subheader(f"Open Trades ({len(open_trades)})")
        if not open_trades:
            st.info("No open trades. Use `python3 journal_cli.py add` to record one.")
        else:
            ot_rows = []
            for t in open_trades:
                rps  = t['entry_price'] - t['stop_loss']
                risk = rps * t['shares']
                ot_rows.append({
                    'ID':       t['id'],
                    'Symbol':   t['symbol'],
                    'Entry':    f"₹{t['entry_price']:.2f}",
                    'Stop':     f"₹{t['stop_loss']:.2f}",
                    'Shares':   t['shares'],
                    'Risk ₹':   f"₹{risk:,.0f}",
                    'Date':     t['entry_date'],
                    'Notes':    (t.get('setup_notes') or '')[:30],
                })
            st.dataframe(pd.DataFrame(ot_rows), use_container_width=True, hide_index=True)

        # Recent closed trades
        recent = [t for t in jdata.get('recent', []) if t['status'] == 'CLOSED']
        if recent:
            st.subheader(f"Recent Closed Trades ({len(recent)})")
            rc_rows = []
            for t in recent:
                pnl = t.get('pnl') or 0
                rc_rows.append({
                    'Symbol': t['symbol'],
                    'Entry':  f"₹{t['entry_price']:.2f}",
                    'Exit':   f"₹{t.get('exit_price', 0):.2f}",
                    'Shares': t['shares'],
                    'P&L ₹':  f"₹{pnl:+,.0f}",
                    'P&L%':   f"{t.get('pnl_pct', 0):+.1f}%",
                    'Reason': t.get('exit_reason') or '—',
                    'Lesson': (t.get('lesson') or '')[:30],
                })
            st.dataframe(pd.DataFrame(rc_rows), use_container_width=True, hide_index=True)

        st.divider()
        st.caption("To add/close trades, use: `python3 journal_cli.py add AZAD 1838 --stop 1782 --shares 15`")
