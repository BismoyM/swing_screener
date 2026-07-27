# ─────────────────────────────────────────────────────────────
# report.py — formatted output generator
# Produces the final report: top 10 candidates + trade setups
# ─────────────────────────────────────────────────────────────

import pandas as pd
from patterns import pattern_display


def _bar(value: float, max_val: float = 100, width: int = 20, char: str = '█') -> str:
    """Visual progress bar for scores."""
    filled = int(round(value / max_val * width))
    return char * filled + '░' * (width - filled)


def _fmt(value, fmt: str = '.1f', fallback: str = '—') -> str:
    """Safe format: returns fallback string if value is None."""
    if value is None:
        return fallback
    try:
        return format(value, fmt)
    except (ValueError, TypeError):
        return fallback


# ── Phase 6: AI Explanation Engine ───────────────────────────

def star_rating(score: int) -> str:
    """
    Convert score (0-100) to 5-star rating string.
    Each star = 20 points. ≥80 = 5 stars, ≥60 = 4 stars, etc.
    """
    stars = min(5, max(0, round(score / 20)))
    return '★' * stars + '☆' * (5 - stars)


def confidence_label(score: int) -> str:
    """
    HIGH  ≥75 pts  — strong conviction, multiple confirmations
    MEDIUM 60-74   — decent setup, some caveats
    LOW   <60      — borderline, check chart manually
    """
    if score >= 75:
        return 'HIGH'
    if score >= 60:
        return 'MEDIUM'
    return 'LOW'


def _rejection_reason(stock: dict) -> str:
    """
    For a near-miss stock (score 40-49), generate a one-line rejection explanation.
    Uses the stock's sub-scores to identify the weakest area.
    """
    t = stock.get('tech_score', 0)
    f = stock.get('fund_score', 0)
    m = stock.get('mkt_score', 0)

    weaknesses = []
    if t < 25:
        weaknesses.append(f"Tech weak ({t}/60)")
    if f < 10:
        weaknesses.append(f"Fundamentals thin ({f}/25)")
    if m < 5:
        weaknesses.append(f"Market context poor ({m}/15)")

    warnings = stock.get('warnings', [])
    if warnings:
        weaknesses.append(warnings[0].split('—')[0].strip())

    if weaknesses:
        return 'Near-miss: ' + ' | '.join(weaknesses[:2])
    return f"Near-miss: score {stock.get('confidence', 0)}/100 — just below qualifying bar"


def print_earnings_calendar(earnings_cal: list):
    """
    Prints upcoming earnings within 7 days with pre-results momentum assessment.
    earnings_cal: list of dicts from get_earnings_calendar()
    """
    if not earnings_cal:
        return

    print(f"\n{'═'*70}")
    print(f"  EARNINGS CALENDAR  [Results due in next 7 days — watchlist stocks]")
    print(f"{'═'*70}")

    ICONS = {'BULLISH': '🟢', 'NEUTRAL': '🟡', 'BEARISH': '🔴'}

    for item in earnings_cal:
        sym      = item['symbol']
        dt       = item['date'].strftime('%d %b')
        setup    = item['setup']
        icon     = ICONS.get(setup, '🟡')
        last_eps = item.get('last_eps')
        yoy      = item.get('eps_yoy_pct')
        est_eps  = item.get('est_eps')
        last_rev = item.get('last_rev')
        est_rev  = item.get('est_rev')

        print(f"\n  {sym:<14}  Results: {dt}   {icon} {setup} setup")

        # Last reported EPS with YoY
        if last_eps is not None:
            yoy_str = ""
            if yoy is not None:
                sign   = '+' if yoy >= 0 else ''
                color  = "BEAT" if yoy >= 10 else ("MISS" if yoy <= -10 else "~FLAT")
                yoy_str = f"  ({sign}{yoy}% YoY — {color})"
            print(f"    Last EPS    : ₹{last_eps:.2f}{yoy_str}")

        # Revenue
        if last_rev is not None:
            rev_cr = last_rev / 1e7
            print(f"    Last Revenue: ₹{rev_cr:,.0f} Cr")

        # Analyst estimates for upcoming results
        if est_eps is not None:
            print(f"    Est EPS     : ₹{est_eps:.2f}  (analyst consensus)")
        if est_rev is not None:
            est_rev_cr = est_rev / 1e7
            print(f"    Est Revenue : ₹{est_rev_cr:,.0f} Cr")

        # Momentum interpretation
        tips = {
            'BULLISH': "Stock already trending up → good results could gap further ↑  |  Bad results = sharp reversal risk",
            'NEUTRAL': "Mixed technicals → results will be the primary driver  |  Wait for post-results reaction",
            'BEARISH': "Weak setup → even decent results may not sustain  |  Better to wait for post-results dip buy",
        }
        print(f"    Possibility : {tips.get(setup, '')}")

    print(f"\n{'─'*70}\n")


def print_watchlist_movers(movers: list):
    """
    Prints watchlist stocks that moved ≥4% in the last session.
    These are news/results-driven moves that may bypass the regular screener.
    """
    if not movers:
        return

    print(f"\n{'═'*70}")
    print(f"  TODAY'S WATCHLIST MOVERS  [≥4% move — possible news/results catalyst]")
    print(f"{'═'*70}")

    for m in movers:
        sym  = m['symbol']
        chg  = m['change_pct']
        pr   = m['price']
        vol  = m['vol_ratio']
        arrow = '↑' if chg > 0 else '↓'
        color_tag = "STRONG GAP UP" if chg >= 7 else ("GAP UP" if chg >= 4 else "GAP DOWN" if chg <= -7 else "DROP")
        print(f"  {arrow} {sym:<14} {chg:+.1f}%   ₹{pr:.2f}   Vol: {vol:.1f}×avg   [{color_tag}]")
        if chg >= 5:
            print(f"    → Likely news/results catalyst. Check BSE announcements before trading.")
            print(f"    → If technicals align at 9:45 AM, this is a momentum entry opportunity.")
        elif chg <= -5:
            print(f"    → Sharp drop. Check if stop-loss triggered or news-driven. Avoid catching falling knife.")

    print()


def print_sector_heatmap(sector_data: list):
    """
    Prints a ranked heatmap of all sectors by their average RS vs Nifty.
    sector_data: [(sector_name, avg_rs, stock_count), ...] sorted best first.
    """
    if not sector_data:
        return
    W = 68
    print(f"\n{'═' * W}")
    print(f"  SECTOR MOMENTUM  [63-day RS vs Nifty  |  >1.0 = beating the index]")
    print(f"{'═' * W}")

    BAR_W = 14
    for sector, avg_rs, count in sector_data:
        # Scale bar: RS 0.7 → 0 bars, RS 1.5 → 14 bars
        filled = int(max(0, min(BAR_W, (avg_rs - 0.7) / 0.8 * BAR_W)))
        bar = '█' * filled + '░' * (BAR_W - filled)

        if avg_rs >= 1.15:
            label = 'STRONG ↑'
        elif avg_rs >= 1.05:
            label = 'RISING ↑'
        elif avg_rs >= 0.95:
            label = 'NEUTRAL →'
        else:
            label = 'LAGGING ↓'

        print(f"  {sector:<18} [{bar}]  {avg_rs:.2f}×  {label:<10}  ({count} stocks)")
    print()


def print_market_header(market: dict, capital: float, n_candidates: int, regime: dict = None):
    W = 68
    print(f"\n{'█' * W}")
    print(f"  NSE SWING SCREENER  |  {pd.Timestamp.now().strftime('%d %b %Y  %H:%M')}")
    print(f"{'█' * W}")
    print(f"  Capital   : ₹{capital:>10,.0f}  |  Candidates found : {n_candidates}")

    fii  = market.get('fii_net', 0)
    dii  = market.get('dii_net', 0)
    mood = market.get('market_mood', 'unknown').upper()
    date = market.get('date', '—')
    trend= market.get('nifty_trend', '—')

    fii_str = f"₹{fii:+,.0f} Cr" if fii != 0 else '—'
    dii_str = f"₹{dii:+,.0f} Cr" if dii != 0 else '—'

    print(f"\n  Market Snapshot  [{date}]")
    print(f"  ── Nifty Trend : {trend}")
    print(f"  ── FII Net     : {fii_str}")
    print(f"  ── DII Net     : {dii_str}")
    print(f"  ── Mood        : {mood}")

    if regime:
        lbl  = regime.get('label', 'UNKNOWN')
        sc   = regime.get('score', 0)
        desc = regime.get('description', '')
        size = regime.get('position_size_pct', 100)
        adj  = regime.get('min_score_adj', 0)

        # This line is parsed by notify.py — keep "Market Regime :" prefix and label first
        print(f"  ── Market Regime : {lbl}  (score {sc:+d})")
        if lbl == 'BULL':
            print(f"  ── Regime Action : {desc}")
        else:
            print(f"  ── Regime Action : {desc}")
            print(f"  ── Regime Impact : min score +{adj} pts  |  position size {size}%")
            for sig in regime.get('signals', []):
                print(f"     · {sig}")


def print_candidate(rank: int, stock: dict, trade: dict):
    """Full report card for one swing candidate."""
    W   = 68
    sep = '─' * W

    # Header
    print(f"\n{sep}")
    score  = stock.get('confidence', 0)
    bar    = _bar(score, 100, 18)
    stars  = star_rating(score)
    conf   = confidence_label(score)
    print(f"  #{rank}  {stock['symbol']:<12}  {stock.get('sector', '—'):<22}  [{bar}] {score}/100  {stars}  {conf}")
    sec_sc = stock.get('sec_score', 0)
    crossover_badge = "  ★ EMA CROSSOVER" if stock.get('ema20_x_sma40') else ""
    print(f"      Tech: {stock.get('tech_score', 0)}/60  "
          f"Fund: {stock.get('fund_score', 0)}/25  "
          f"Market: {stock.get('mkt_score', 0)}/15  "
          f"Sector: {sec_sc:+d}{crossover_badge}")

    # Phase 5: Pattern badges
    patterns = stock.get('patterns', [])
    if patterns:
        pdisp = pattern_display(patterns)
        print(f"      Patterns:  {pdisp}")

    # Phase 4: Earnings warning
    earn_pen = stock.get('earnings_penalty', 0)
    earn_days = stock.get('earnings_days')
    if earn_pen < 0 and earn_days is not None:
        print(f"      ⚠ Earnings in {earn_days}d  (penalty {earn_pen:+d} pts applied — avoid entering before results)")

    print(sep)

    # Price action block
    price   = stock['price']
    e21     = stock.get('ema21',   '—')
    e50     = stock.get('ema50',   '—')
    e200    = stock.get('ema200',  '—')
    h52     = stock.get('high52w', '—')
    l52     = stock.get('low52w',  '—')
    pct52h  = stock.get('pct_from_52h', 0)

    trend_emoji = '↑' if isinstance(e21, float) and price > e21 else '↓'
    print(f"\n  Price:   ₹{price:<10.2f}  {trend_emoji}EMA21: ₹{_fmt(e21):<10}  EMA50: ₹{_fmt(e50)}")
    print(f"  EMA200:  ₹{_fmt(e200):<10}  52W H: ₹{_fmt(h52):<10}  52W L: ₹{_fmt(l52)}")
    print(f"  From 52W High: {pct52h:+.1f}%     Range Position: {_fmt(stock.get('range52_pos', 0), '.0%')}")

    # Technical indicators
    rsi     = stock.get('rsi',        0)
    adx     = stock.get('adx',        0)
    atr     = stock.get('atr',        0)
    macd    = stock.get('macd',       0)
    macd_h  = stock.get('macd_hist',  0)
    bb_pct  = stock.get('bb_pct',     0)
    vol_r   = stock.get('vol_ratio',  0)
    rs      = stock.get('rs',         1.0)

    rsi_flag = '  ✓' if 45 <= rsi <= 72 else (' OVERBOUGHT' if rsi > 72 else ' WEAK')
    adx_flag = '  ✓' if adx >= 20 else '  choppy'
    vol_flag = '  ✓' if vol_r >= 1.5 else ''

    print(f"\n  RSI:     {rsi:>5.1f}{rsi_flag}")
    print(f"  ADX:     {adx:>5.1f}{adx_flag}   (DI+: {_fmt(stock.get('di_plus'))}, DI-: {_fmt(stock.get('di_minus'))})")
    print(f"  ATR:     {atr:>7.2f}")
    macd_dir = '↑' if macd_h > 0 else '↓'
    print(f"  MACD:    {macd:>+8.3f}  Hist: {macd_h:>+7.3f} {macd_dir}  BB%: {bb_pct:.2f}")
    print(f"  Volume:  {vol_r:.2f}× avg{vol_flag}    RS vs Nifty: {rs:.2f}×")

    # Fundamentals block — prefer screener.in over yfinance
    scr   = stock.get('screener_in', {})
    roe   = stock.get('roe')
    roce  = scr.get('roce')  or stock.get('roce')
    de    = stock.get('debt_to_equity')
    eps   = stock.get('eps_growth')
    rev   = stock.get('revenue_growth')
    prm   = scr.get('promoter_pct') or stock.get('promoter_holding')
    fii   = scr.get('fii_pct')
    dii   = scr.get('dii_pct')
    pe    = stock.get('pe')
    pb    = scr.get('pb')
    p_trend = scr.get('promoter_trend', '')
    mkt_cr  = scr.get('market_cap_cr')

    prm_str = f"{_fmt(prm)}%" if prm else "—"
    if p_trend == 'DECREASING':
        prm_str += ' ↓⚠'
    elif p_trend == 'INCREASING':
        prm_str += ' ↑'

    fii_str = f"{_fmt(fii)}%" if fii else "—"
    dii_str = f"{_fmt(dii)}%" if dii else "—"

    print(f"\n  Fundamentals  (screener.in):")
    print(f"  ROCE: {_fmt(roce)}%   D/E: {_fmt(de, '.2f')}×   PE: {_fmt(pe, '.1f')}×   PB: {_fmt(pb, '.2f')}×")
    print(f"  Promoter: {prm_str}   FII: {fii_str}   DII: {dii_str}")
    if mkt_cr:
        print(f"  Mkt Cap: ₹{mkt_cr:,.0f} Cr   "
              f"EPS Growth: {_fmt(eps)}%   Rev Growth: {_fmt(rev)}%")

    # Quarterly results from screener.in
    quarterly = scr.get('quarterly', [])
    if quarterly:
        print(f"\n  ── QUARTERLY RESULTS (screener.in) {'─'*30}")
        hdrs = ['Quarter', 'Sales Cr', 'Net Profit', 'EPS', 'OPM%']
        print(f"  {'Quarter':<12} {'Sales Cr':>9} {'Profit Cr':>10} {'EPS':>7} {'OPM%':>6}")
        for q in quarterly:
            qname   = q.get('quarter', '—')
            sales   = f"₹{q['sales']:,.0f}"   if q.get('sales')  is not None else '—'
            profit  = f"₹{q['profit']:,.0f}"  if q.get('profit') is not None else '—'
            eps_q   = f"₹{q['eps']:.2f}"      if q.get('eps')    is not None else '—'
            opm     = f"{q['opm_pct']:.0f}%"  if q.get('opm_pct') is not None else '—'
            print(f"  {qname:<12} {sales:>9} {profit:>10} {eps_q:>7} {opm:>6}")

        # YoY comparison (most recent vs same quarter last year)
        if len(quarterly) >= 4:
            newest = quarterly[0]
            yoy    = quarterly[3]
            if newest.get('profit') and yoy.get('profit') and yoy['profit'] != 0:
                yoy_pct = (newest['profit'] - yoy['profit']) / abs(yoy['profit']) * 100
                label   = 'vs same qtr last year'
                sign    = '+' if yoy_pct >= 0 else ''
                verdict = 'BEAT ✓' if yoy_pct >= 10 else ('MISS ⚠' if yoy_pct <= -10 else '~FLAT')
                print(f"  Net Profit YoY: {sign}{yoy_pct:.1f}% {label}  [{verdict}]")

    # TradingView recommendation
    tv = stock.get('tv', {})
    if tv and tv.get('rec') != 'N/A':
        rec     = tv['rec']
        buy     = tv.get('buy', 0)
        sell    = tv.get('sell', 0)
        neutral = tv.get('neutral', 0)
        rec_color = {'STRONG_BUY': '●●', 'BUY': '●', 'NEUTRAL': '○',
                     'SELL': '✗', 'STRONG_SELL': '✗✗'}.get(rec, '○')
        print(f"\n  TradingView Signal:  {rec_color} {rec}  "
              f"({buy} buy  {neutral} neutral  {sell} sell  — 26 indicators)")

    # Trade setup
    if trade:
        ez_lo = trade.get('entry_zone_low',  trade['entry'])
        ez_hi = trade.get('entry_zone_high', trade['entry'])

        print(f"\n  ── TRADE SETUP {'─'*50}")
        print(f"  Entry Zone:  ₹{ez_lo:.2f}  –  ₹{ez_hi:.2f}   "
              f"(ATR: ₹{stock.get('atr', 0):.2f})")
        print(f"  Stop Loss:   ₹{trade['stop_loss']:.2f}   "
              f"(−₹{trade['risk_per_share']:.2f}/share)")
        print(f"  → Place buy-limit inside this range. "
              f"Skip if price gaps past ₹{ez_hi:.2f}.")
        print()

        s1 = trade.get('exit_shares_t1', trade['shares'])
        s2 = trade.get('exit_shares_t2', 0)
        s3 = trade.get('exit_shares_t3', 0)
        e1 = trade.get('exit_pct_t1', 100)
        e2 = trade.get('exit_pct_t2', 0)
        e3 = trade.get('exit_pct_t3', 0)

        print(f"  Target 1:    ₹{trade['target_1']:<10.2f}  [{trade['rr_label_1']}]  "
              f"Exit {s1} shares ({e1}%)    profit ₹{trade['profit_t1']:>8,.0f}")
        print(f"  Target 2:    ₹{trade['target_2']:<10.2f}  [{trade['rr_label_2']}]  "
              f"Exit {s2} shares ({e2}%)    profit ₹{trade['profit_t2']:>8,.0f}")
        if s3 > 0:
            print(f"  Target 3:    ₹{trade['target_3']:<10.2f}  [{trade['rr_label_3']}]  "
                  f"Trail {s3} shares ({e3}%)   profit ₹{trade['profit_t3']:>8,.0f}")
        total = trade.get('total_max_profit', trade['profit_t1'] + trade['profit_t2'] + trade['profit_t3'])
        print(f"  {'─'*46}")
        print(f"  Total max profit:  ₹{total:,.0f}   (if all 3 targets hit)")
        print()
        print(f"  Position:  {trade['shares']} shares × ₹{trade['entry']:,.2f}"
              f"  =  ₹{trade['position_value']:>10,.0f}  ({trade['capital_pct']:.1f}% of capital)")
        print(f"  Max Loss:  ₹{trade['risk_amount']:,.0f}  "
              f"(if stop hit before any partial exits)")

    # Reasons (bull case)
    reasons = stock.get('reasons', [])
    if reasons:
        print(f"\n  ── WHY THIS STOCK {'─'*48}")
        for r in reasons:
            print(f"  ✓ {r}")

    # Warnings (bear case)
    warnings = stock.get('warnings', [])
    if warnings:
        print(f"\n  ── RISKS / WATCH OUT {'─'*45}")
        for w in warnings:
            print(f"  ⚠ {w}")


def print_ipo_section(ipo_data: dict):
    """
    Prints the full IPO section:
    - Mainboard IPOs: GMP, trend, Apply/Avoid/Watch
    - SME IPOs: same
    - Recently listed: listing day gain vs issue price
    """
    if not ipo_data:
        return

    error     = ipo_data.get('error')
    mainboard = ipo_data.get('mainboard', [])
    sme       = ipo_data.get('sme', [])
    recent    = ipo_data.get('recent', [])

    if error and not mainboard and not sme and not recent:
        print(f"\n  [IPO data unavailable: {error}]")
        return

    if not mainboard and not sme and not recent:
        return

    W = 70
    print(f"\n{'═' * W}")
    print(f"  IPO TRACKER  [GMP · Apply/Avoid · Listing Performance]")
    print(f"{'═' * W}")

    # ── Mainboard ──────────────────────────────────────────────
    if mainboard:
        print(f"\n  ── MAINBOARD IPOs {'─' * 50}")
        print(f"  {'Name':<28} {'Status':<10} {'Date':<15} {'GMP':>14}  Rec")
        print(f"  {'─' * 28} {'─' * 10} {'─' * 15} {'─' * 14}  {'─' * 14}")
        for ipo in mainboard:
            gmp_display = (
                f"₹{ipo['gmp']:.0f} ({ipo['gmp_pct']:.1f}%)"
                if ipo['gmp'] else "₹0 (0.0%)"
            )
            trend_arrow = ('▲' if '🟢' in ipo['trend'] else
                           '▼' if '🔴' in ipo['trend'] else '─')
            print(f"  {ipo['name']:<28} {ipo['status']:<10} {ipo['dates']:<15} "
                  f"{gmp_display:>14}  {trend_arrow}  {ipo['rec']}")
            print(f"    Est Listing: {ipo['est_listing']:<16} → {ipo['rec_reason']}")

    # ── SME ────────────────────────────────────────────────────
    if sme:
        print(f"\n  ── SME IPOs (Higher Risk — liquidity limited) {'─' * 22}")
        print(f"  {'Name':<28} {'Type':<10} {'Status':<10} {'GMP':>14}  Rec")
        print(f"  {'─' * 28} {'─' * 10} {'─' * 10} {'─' * 14}  {'─' * 14}")
        for ipo in sme:
            gmp_display = (
                f"₹{ipo['gmp']:.0f} ({ipo['gmp_pct']:.1f}%)"
                if ipo['gmp'] else "₹0 (0.0%)"
            )
            trend_arrow = ('▲' if '🟢' in ipo['trend'] else
                           '▼' if '🔴' in ipo['trend'] else '─')
            print(f"  {ipo['name']:<28} {ipo['type']:<10} {ipo['status']:<10} "
                  f"{gmp_display:>14}  {trend_arrow}  {ipo['rec']}")

    # ── Recent Listings ────────────────────────────────────────
    if recent:
        print(f"\n  ── RECENT IPO LISTINGS (Last ~25 Listed) {'─' * 38}")
        print(f"  {'Company':<28} {'Issue':>7} {'List':>7} {'List%':>6} {'Today ₹':>9} {'Today%':>7} {'vs IPO':>7}  Verdict")
        print(f"  {'─'*28} {'─'*7} {'─'*7} {'─'*6} {'─'*9} {'─'*7} {'─'*7}  {'─'*20}")
        for ipo in recent:
            lg   = ipo.get('listing_gain')
            lg_s = f"{lg:+.1f}%" if lg is not None else "—"

            lp   = ipo.get('live_price')
            lc   = ipo.get('live_chg_today')
            li   = ipo.get('live_gain_from_ipo')

            lp_s = f"₹{lp:.0f}" if lp else "—"
            lc_s = f"{lc:+.1f}%" if lc is not None else "—"
            li_s = f"{li:+.1f}%" if li is not None else "—"

            # color arrows
            lg_arrow = '↑' if (lg or 0) > 0 else ('↓' if (lg or 0) < 0 else '→')
            li_arrow = '↑' if (li or 0) > 0 else ('↓' if (li or 0) < 0 else '→')

            print(f"  {ipo['name']:<28} {ipo['ipo_price']:>7.0f} "
                  f"{ipo['listing_price']:>7.0f} {lg_s:>6} "
                  f"{lp_s:>9} {lc_s:>7} {li_s:>7}  "
                  f"{li_arrow} {ipo['verdict']}")

    print(f"\n  ⚠ GMP = Grey Market Premium — unofficial, not exchange data")
    print(f"  ⚠ SME IPOs: high manipulation risk, avoid unless you know the business")
    print(f"  ⚠ Always check subscription data & DRHP before applying")
    print()


def print_summary_table(candidates: list, trades: list):
    """Compact table showing all candidates side by side."""
    W = 68
    print(f"\n{'═' * W}")
    print(f"  SUMMARY TABLE")
    print(f"{'═' * W}")

    rows = []
    for s, t in zip(candidates, trades):
        ez_lo = t.get('entry_zone_low')
        ez_hi = t.get('entry_zone_high')
        zone  = f"{ez_lo:.0f}-{ez_hi:.0f}" if ez_lo and ez_hi else str(t.get('entry', '—'))
        rows.append({
            'Symbol':  s['symbol'],
            'Price':   s['price'],
            'RSI':     round(s.get('rsi', 0), 1),
            'ADX':     round(s.get('adx', 0), 1),
            'VolRatio':f"{s.get('vol_ratio', 0):.1f}×",
            'RS':      f"{s.get('rs', 1.0):.2f}×",
            'EntZone': zone,
            'Stop':    t.get('stop_loss', '—'),
            'T1':      t.get('target_1', '—'),
            'Score':   s.get('confidence', 0),
        })

    if rows:
        print(pd.DataFrame(rows).to_string(index=False))

    print(f"\n  ⚠  Algorithmic output only. Always verify on the chart before entry.")
    print(f"  ⚠  Position size = max 1-2% risk per trade. Never exceed this.")
    print(f"  ⚠  Exit immediately if price closes below your stop on daily candle.")


def print_near_misses(near_misses: list):
    """Phase 6: Print stocks that scored 40-49 — just below qualifying bar."""
    if not near_misses:
        return
    W = 68
    print(f"\n{'─'*W}")
    print(f"  NEAR-MISSES  [Score 40-49 — not qualified, but watch these]")
    print(f"{'─'*W}")
    for s in near_misses[:5]:
        score  = s.get('confidence', 0)
        reason = _rejection_reason(s)
        stars  = star_rating(score)
        print(f"  {s['symbol']:<14}  {score}/100  {stars}   {reason}")
    print()


def print_portfolio_section(portfolio_data: dict):
    """Phase 3: Print holdings momentum and sector allocation."""
    if not portfolio_data:
        return

    detail = portfolio_data.get('holdings_detail', [])
    alloc  = portfolio_data.get('sector_allocation', [])
    warns  = portfolio_data.get('concentration_risk', [])
    total  = portfolio_data.get('total_count', 0)

    if not detail:
        return

    W = 68
    print(f"\n{'═'*W}")
    print(f"  YOUR PORTFOLIO  [{total} holdings with live data]")
    print(f"{'═'*W}")

    for w in warns:
        print(f"  ⚠ {w}")
    if warns:
        print()

    MOM_ICON = {'BULLISH': '↑', 'BEARISH': '↓', 'NEUTRAL': '→', 'UNKNOWN': '?'}
    print(f"  {'Symbol':<10}  {'Sector':<18}  {'Price':>8}  {'1D%':>6}  "
          f"{'1M%':>6}  {'vs Nifty':>9}  {'RSI':>5}  Trend")
    print(f"  {'─'*10}  {'─'*18}  {'─'*8}  {'─'*6}  {'─'*6}  {'─'*9}  {'─'*5}  {'─'*7}")

    for h in detail:
        icon  = MOM_ICON.get(h.get('momentum', 'UNKNOWN'), '?')
        price = f"₹{h['price']:.2f}" if h.get('price') else '—'
        d1    = f"{h['change_1d']:+.1f}%" if h.get('change_1d') is not None else '—'
        m1    = f"{h['change_1m']:+.1f}%" if h.get('change_1m') is not None else '—'
        rs    = f"{h['rs_vs_nifty']:+.1f}%" if h.get('rs_vs_nifty') is not None else '—'
        rsi   = f"{h['rsi']:.0f}" if h.get('rsi') is not None else '—'
        print(f"  {h['symbol']:<10}  {h.get('sector','—'):<18}  {price:>8}  "
              f"{d1:>6}  {m1:>6}  {rs:>9}  {rsi:>5}  {icon} {h.get('momentum','—')}")

    if alloc:
        print(f"\n  Sector allocation:")
        for sec, cnt, pct in alloc:
            bar = '█' * int(pct / 10) + '░' * (10 - int(pct / 10))
            print(f"    {sec:<20}  [{bar}]  {cnt} stocks  ({pct:.0f}%)")
    print()


def generate_report(candidates: list, trades: list, market: dict, capital: float,
                    sector_data: list = None, earnings_cal: list = None,
                    movers: list = None, ipo_data: dict = None, regime: dict = None,
                    all_candidates: list = None, portfolio_data: dict = None):
    """Entry point — print full screening report."""
    print_market_header(market, capital, len(candidates), regime=regime)
    if movers:
        print_watchlist_movers(movers)
    if earnings_cal:
        print_earnings_calendar(earnings_cal)
    if sector_data:
        print_sector_heatmap(sector_data)
    if ipo_data:
        print_ipo_section(ipo_data)

    # Phase 3: Portfolio section
    if portfolio_data:
        print_portfolio_section(portfolio_data)

    if not candidates:
        print(f"\n  NO QUALIFYING CANDIDATES TODAY.")
        print(f"  Possible reasons:")
        print(f"    1. Market is in a corrective phase (Nifty below EMA21)")
        print(f"    2. Criteria too strict — try relaxing MIN_SCORE in config.py")
        print(f"    3. Expand WATCHLIST with more mid/small-cap stocks")
        # Phase 6: still show near-misses even if nothing qualifies
        if all_candidates:
            near = [c for c in all_candidates if 40 <= c.get('confidence', 0) <= 49]
            near.sort(key=lambda x: x['confidence'], reverse=True)
            print_near_misses(near)
        return

    for rank, (stock, trade) in enumerate(zip(candidates, trades), 1):
        print_candidate(rank, stock, trade)

    print_summary_table(candidates, trades)

    # Phase 6: Near-miss stocks (score 40-49) — shown below the table
    if all_candidates:
        near = [c for c in all_candidates
                if 40 <= c.get('confidence', 0) <= 49
                and c['symbol'] not in {s['symbol'] for s in candidates}]
        near.sort(key=lambda x: x['confidence'], reverse=True)
        print_near_misses(near)
