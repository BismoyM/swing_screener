#!/usr/bin/env python3
"""
morning_brief.py — Pre-Market Morning Briefing
Run this every morning BEFORE the market opens to know exactly what to do today.

Usage: python3 morning_brief.py

What it does:
  1. Capital health — drawdown status, sizing rules for today
  2. Exit signals   — EXIT NOW / WATCH / HOLD for every open trade
  3. Daily rules    — discipline reminders and pretrade checklist pointer
"""

import sys
from datetime import datetime

from journal import get_open_trades, get_stats
from exit_signals import run_exit_signals, print_exit_report
from drawdown import get_drawdown_stats, print_drawdown_panel

# Decision engine modules (imported lazily inside run_full_brief to avoid
# slowing down run_morning_brief which doesn't need them)



def _print_banner(now: str):
    W = 72
    print(f"\n{'═' * W}")
    print(f"  MORNING BRIEF  —  Swing Screener")
    print(f"  {now}")
    print(f"{'═' * W}")


def _print_journal_summary():
    """Compact summary of total journal performance."""
    stats = get_stats()
    if stats['total_trades'] == 0:
        return
    sign = '+' if stats['total_pnl'] >= 0 else ''
    pf   = f"{stats['profit_factor']:.2f}" if stats['profit_factor'] != float('inf') else "∞"
    print(f"\n  Journal summary: {stats['total_trades']} closed trades  |  "
          f"Win rate: {stats['win_rate']:.0f}%  |  "
          f"Total P&L: {sign}₹{stats['total_pnl']:,.0f}  |  "
          f"Profit factor: {pf}")


def _print_open_summary(trades: list):
    """Show total open-position count and capital at risk."""
    if not trades:
        return
    total_risk = sum(
        (t['entry_price'] - t['stop_loss']) * t['shares']
        for t in trades
        if t['stop_loss'] and t['entry_price']
    )
    symbols = ', '.join(t['symbol'] for t in trades)
    print(f"\n  Open positions  : {len(trades)}/5  →  {symbols}")
    print(f"  Capital at risk : ₹{total_risk:,.0f}  (worst-case if all stops hit)")


def _print_pead_section(pead_summary):
    if not pead_summary:
        return

    buy_rows = pead_summary.get('top_buys') or []
    watch_rows = [row for row in (pead_summary.get('rows') or []) if row.get('signal') == 'WATCH']
    buy_line = ', '.join('{0} ({1})'.format(row.get('symbol', '—'), row.get('pead_class', 'Unknown')) for row in buy_rows[:5]) or 'None'
    watch_line = ', '.join('{0} ({1})'.format(row.get('symbol', '—'), row.get('pead_class', 'Unknown')) for row in watch_rows[:5]) or 'None'

    print(f"\n{'─' * 72}")
    print("  🧠 PEAD Watchlist (Earnings + Momentum)")
    print(f"{'─' * 72}")
    print(f"  BUY signals : {buy_line}")
    print(f"  WATCH       : {watch_line}")


def _print_rules(drawdown_stats: dict, open_count: int):
    """Print today's trading rules, adjusted for current portfolio state."""
    W = 72
    alert = drawdown_stats['alert_level']
    size  = drawdown_stats['size_multiplier']
    risk  = drawdown_stats['effective_risk']

    print(f"\n{'─' * W}")
    print(f"  TODAY'S RULES")

    if alert == 'STOP_TRADING':
        print(f"  🚨 DO NOT ENTER NEW TRADES — drawdown > 10%. Review first.")
    elif alert == 'DANGER':
        print(f"  🔴 Size 50% only — max ₹{risk:,} risk per trade")
    elif alert == 'CAUTION':
        print(f"  🟡 Size 75% only — max ₹{risk:,} risk per trade")
    else:
        print(f"  🟢 Full sizing — max ₹{risk:,} risk per trade (1% of ₹3L)")

    slots = 5 - open_count
    if slots <= 0:
        print(f"  ❌ Max positions reached ({open_count}/5) — no new entries today")
    else:
        print(f"  ✅ {slots} position slot(s) available")

    print(f"  ─")
    print(f"  Enter only after 9:45 AM. Never average down on a loser.")
    print(f"  Before any new entry → python3 pretrade_check.py <SYMBOL>")
    print(f"{'═' * W}\n")


def run_morning_brief():
    now = datetime.now().strftime("%d %b %Y  %I:%M %p")
    _print_banner(now)

    # 1. Capital health
    d = get_drawdown_stats()
    print_drawdown_panel(d)
    _print_journal_summary()

    # 2. Open positions + exit signals
    trades = get_open_trades()
    _print_open_summary(trades)

    if not trades:
        print("\n  No open trades — full capital available for new setups.")
        print("  Run: python3 main.py --fast    (quick screener scan)")
    else:
        print(f"\n  Checking exit signals for {len(trades)} open trade(s)...\n")
        results = run_exit_signals(verbose=False)
        print_exit_report(results)

    # 3. Rules
    _print_rules(d, len(trades))


def run_full_brief():
    """
    Full Morning Decision Engine — 10-section briefing.
    Existing run_morning_brief() is left completely untouched.
    """
    from decision_engine import (
        get_market_decision, get_capital_allocation,
        get_portfolio_health, build_ai_summary,
        print_market_panel, print_capital_panel,
        print_portfolio_panel, print_ai_summary,
    )
    from holdings_advisor  import get_all_holdings_actions, print_holdings_panel
    from opportunity_finder import get_top_opportunities, print_opportunities_panel
    from breadth           import get_breadth_data, print_breadth_panel
    from pead_screener     import get_pead_summary
    from sector_rotation     import get_money_flow_summary
    from learning          import get_todays_lesson, print_lesson
    from weekly_review     import is_weekend, print_weekly_review

    W   = 72
    now = datetime.now().strftime("%d %b %Y  %I:%M %p")

    print(f"\n{'═' * W}")
    print(f"  MORNING DECISION ENGINE  —  Swing Screener")
    print(f"  {now}")
    print(f"{'═' * W}")

    # ── Fetch shared data once ────────────────────────────────
    print("\n  Fetching live data...", flush=True)

    drawdown_stats  = get_drawdown_stats()
    open_trades     = get_open_trades()
    open_symbols    = [t['symbol'] for t in open_trades]

    print("  ▸ Market regime & VIX...", end=' ', flush=True)
    market_decision = get_market_decision(drawdown_stats=drawdown_stats)
    print("done")

    print("  ▸ Holdings analysis...", end=' ', flush=True)
    holdings_actions = get_all_holdings_actions(skip_fundamentals=True)
    print("done")

    print("  ▸ Market breadth...", end=' ', flush=True)
    breadth_data = get_breadth_data()
    flow_data = get_money_flow_summary()
    print("done")

    print("  ▸ Top swing opportunities...", end=' ', flush=True)
    opportunities = get_top_opportunities(n=None, exclude_symbols=open_symbols)
    print("done")

    print("  ▸ PEAD watchlist...", end=' ', flush=True)
    try:
        pead_summary = get_pead_summary()
    except Exception:
        pead_summary = {}
    print("done")

    print("  ▸ Exit signals...", end=' ', flush=True)
    exit_results = run_exit_signals(verbose=False)
    print("done")

    print("  ▸ Macro context (USD/INR, MF flows)...", end=' ', flush=True)
    _macro_brief = {}
    try:
        from external_apis import get_macro_context as _get_macro_brief
        _macro_brief = _get_macro_brief()
    except Exception:
        pass
    print(_macro_brief.get("summary_line", "unavailable"))

    print("  ▸ NSE institutional (FII/DII)...", end=' ', flush=True)
    _nse_brief = {}
    try:
        from nse_data import get_fii_dii as _get_fd
        _fd_brief = _get_fd()
        _nse_brief = _fd_brief
        if _fd_brief.get("available"):
            print(f"FII ₹{_fd_brief['fii_net']:+,.0f}Cr | DII ₹{_fd_brief['dii_net']:+,.0f}Cr ({_fd_brief['signal']})")
        else:
            print("unavailable")
    except Exception:
        print("skipped")

    try:
        from notify import HOLDINGS_META as _hm_brief
    except ImportError:
        _hm_brief = {}
    _hd_brief       = sum(m.get('allocated', 0) for m in _hm_brief.values())
    capital_alloc   = get_capital_allocation(market_decision, drawdown_stats, open_trades,
                                             holdings_deployed=_hd_brief)
    portfolio_health = get_portfolio_health(holdings_actions, open_trades, drawdown_stats,
                                            holdings_deployed=_hd_brief)
    ai_summary_text  = build_ai_summary(
        market_decision, holdings_actions, exit_results, capital_alloc, breadth_data
    )
    # Optional: phrase the rule-based executive summary more naturally via NVIDIA
    # NIM. Fact-preserving (no new numbers) and fail-safe — if NIM is unavailable
    # or errors, the original rule-based summary is used unchanged.
    try:
        import ai_insights
        _polished = ai_insights.executive_summary(ai_summary_text)
        if _polished:
            ai_summary_text = _polished
    except Exception:
        pass

    # ── Journal summary line ─────────────────────────────────
    _print_journal_summary()

    # ── Section 1: Market Environment ────────────────────────
    print_market_panel(market_decision)

    # ── Section 2: Long-Term Holdings ────────────────────────
    print_holdings_panel(holdings_actions)

    # ── Section 3: Top Swing Opportunities ───────────────────
    print_opportunities_panel(opportunities, exclude_symbols=open_symbols)

    # ── Section 4: Capital Allocation ────────────────────────
    print_capital_panel(capital_alloc)

    # ── Section 5: Market Breadth ─────────────────────────────
    print_breadth_panel(breadth_data)

    print(f"\n{'─' * W}")
    print("  SECTION 5B — MONEY FLOW")
    print(f"{'─' * W}")
    print(f"  Strong Sectors : {', '.join(flow_data.get('strong') or ['None'])}")
    print(f"  Weak Sectors   : {', '.join(flow_data.get('weak') or ['None'])}")
    print(f"  Rotating In    : {', '.join(flow_data.get('rotating_in') or ['None'])}")
    print(f"  Rotating Out   : {', '.join(flow_data.get('rotating_out') or ['None'])}")
    _print_pead_section(pead_summary)

    # ── Section 6: Exit Engine ────────────────────────────────
    print(f"\n{'─' * W}")
    print(f"  SECTION 6 — EXIT ENGINE  ({len(open_trades)} open swing trade(s))")
    print(f"{'─' * W}")
    if open_trades:
        _print_open_summary(open_trades)
        print()
        print_exit_report(exit_results)
    else:
        print(f"\n  No open swing trades — full capital available.")

    # ── Section 7: Portfolio Health ───────────────────────────
    print_portfolio_panel(portfolio_health)

    # ── Section 8: AI Summary ─────────────────────────────────
    print_ai_summary(ai_summary_text)

    # ── Section 9: Daily Learning ─────────────────────────────
    lesson = get_todays_lesson()
    print_lesson(lesson)

    # ── Section 9b: Stocks in the News ────────────────────────
    # Delegation only (ADR-011). All ranking lives in news_picks.
    try:
        from news_picks import get_news_picks, format_picks
        print("\n" + "=" * 60)
        print("STOCKS IN THE NEWS")
        print("=" * 60)
        print(format_picks(get_news_picks()))
    except Exception as _e:
        print(f"\n{'='*60}\nNEWS ERROR: {_e}\nNews did not run — rest of brief unaffected.\n{'='*60}")

    # ── Section 10: Weekly Review (weekends only) ─────────────
    if is_weekend():
        print_weekly_review(
            market_decision=market_decision,
            drawdown_stats=drawdown_stats,
        )

    # ── Phase 9 Paper Trading ──────────────────────────────────
    try:
        from phase9_morning_section import get_phase9_morning_data, format_phase9_morning_text
        _p9 = get_phase9_morning_data()
        print(format_phase9_morning_text(_p9))
    except Exception as _e:
        print(f"\n{'='*60}\nPHASE 9 ERROR: {_e}\nPhase 9 did not run — rest of brief unaffected.\n{'='*60}")

    # ── Footer ────────────────────────────────────────────────
    print(f"\n{'═' * W}")
    print(f"  Enter only after 9:45 AM  |  Never average down on a loser")
    print(f"  Before any new entry → python3 pretrade_check.py <SYMBOL>")
    print(f"{'═' * W}\n")


# ─────────────────────────────────────────────────────────────
# HTML FORMATTER
# ─────────────────────────────────────────────────────────────

def format_morning_html() -> str:
    """
    Morning Decision Engine v4.0 — 8-section card-based HTML email.

    Section order:
      Header → TODAY'S PLAN → Market Status → Portfolio Health →
      Open Positions → Top Opportunities → Capital Deployment →
      Risk Warnings → Checklist → AI Coach → Lesson → Footer

    All business logic lives in plan_engine.py (ADR-011).
    No business logic in this function — orchestrator only.
    """
    import html as _h
    from decision_engine import (
        get_market_decision, get_capital_allocation,
        get_portfolio_health, build_ai_summary,
    )
    from holdings_advisor  import get_all_holdings_actions
    from opportunity_finder import get_top_opportunities
    try:
        from notify import HOLDINGS_META as _holdings_meta
    except ImportError:
        _holdings_meta = {}
    from breadth  import get_breadth_data
    from pead_screener import get_pead_summary
    from sector_rotation import get_money_flow_summary
    from learning import get_todays_lesson
    import plan_engine as _pe

    now_label = datetime.now().strftime('%A, %d %b %Y  %I:%M %p')

    # ── Fetch data ────────────────────────────────────────────
    drawdown_stats   = get_drawdown_stats()
    open_trades      = get_open_trades()
    open_symbols     = [t['symbol'] for t in open_trades]
    market           = get_market_decision(drawdown_stats=drawdown_stats)
    exit_results     = run_exit_signals(verbose=False)
    opportunities    = get_top_opportunities(n=None, exclude_symbols=open_symbols)
    format_phase9_morning_html = None
    try:
        from phase9_morning_section import (
            format_phase9_morning_html,
            get_phase9_morning_data,
            get_vivek_primary_action,
            tag_opportunities,
        )
        _p9_data = get_phase9_morning_data()
        opportunities = tag_opportunities(opportunities, _p9_data)
        _vivek_action = get_vivek_primary_action(_p9_data)
    except Exception:
        _p9_data = {}
        _vivek_action = None

    # Kronos discoveries (short-horizon 5–20D confirmation) — embedded inline, fail-safe.
    try:
        from daily_engine.morning_kronos import build_kronos_section_html
        _kronos_html = build_kronos_section_html()
    except Exception:
        _kronos_html = ''
    breadth_data     = get_breadth_data()
    flow_data        = get_money_flow_summary()
    try:
        pead_summary  = get_pead_summary()
    except Exception:
        pead_summary  = {}
    lesson           = get_todays_lesson()
    stats            = get_stats()
    holdings_actions   = get_all_holdings_actions(skip_fundamentals=True)
    _holdings_deployed = sum(m.get('allocated', 0) for m in _holdings_meta.values())
    capital_alloc      = get_capital_allocation(market, drawdown_stats, open_trades,
                                                holdings_deployed=_holdings_deployed)
    portfolio_health   = get_portfolio_health(holdings_actions, open_trades, drawdown_stats,
                                              holdings_deployed=_holdings_deployed)
    ai_text          = build_ai_summary(market, holdings_actions, exit_results,
                                        capital_alloc, breadth_data)

    # ── Macro context (USD/INR + MF flows, free APIs, non-blocking) ──────────
    _macro = {}
    try:
        from external_apis import get_macro_context as _get_macro
        _macro = _get_macro()
    except Exception:
        pass

    # ── NSE institutional data (FII/DII, block deals, corp actions) ──────────
    _nse = {}
    try:
        from nse_data import get_nse_context as _get_nse
        _nse = _get_nse()
    except Exception:
        pass

    # ── plan_engine synthesis ─────────────────────────────────
    position_data  = _pe.build_position_data(exit_results)
    plan           = _pe.get_todays_plan(
        market, capital_alloc, open_trades, exit_results,
        opportunities, drawdown_stats, stats, breadth_data,
        vivek_action=_vivek_action,
    )
    risk_warnings  = _pe.get_risk_warnings(
        market, open_trades, opportunities, portfolio_health, breadth_data
    )

    flow_html = ""
    if flow_data:
        flow_html = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 10px;color:#2c3e50">&#128176; Money Flow</h3>
          <div style="font-size:13px;color:#555;line-height:1.7">
            <div><strong>Strong sectors:</strong> {_h.escape(', '.join(flow_data.get('strong') or ['None']))}</div>
            <div><strong>Weak sectors:</strong> {_h.escape(', '.join(flow_data.get('weak') or ['None']))}</div>
            <div><strong>Rotating in:</strong> {_h.escape(', '.join(flow_data.get('rotating_in') or ['None']))}</div>
            <div><strong>Rotating out:</strong> {_h.escape(', '.join(flow_data.get('rotating_out') or ['None']))}</div>
          </div>
        </div>"""

    # ── Macro context card (USD/INR + MF flows) ───────────────
    macro_html = ""
    if _macro and _macro.get("usd_inr", {}).get("rate"):
        fx   = _macro["usd_inr"]
        mf   = _macro.get("mf_flows", {})
        sig  = _macro.get("overall_signal", "NEUTRAL")
        sig_colors = {"BULLISH": "#27ae60", "BEARISH": "#e74c3c", "NEUTRAL": "#7f8c8d", "MIXED": "#f39c12"}
        sig_color  = sig_colors.get(sig, "#7f8c8d")
        mf_rows = "".join(
            f'<div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid #eee">'
            f'<span>{_h.escape(f["name"][:38])}</span>'
            f'<span style="color:{"#27ae60" if f["change_pct"] >= 0 else "#e74c3c"};font-weight:bold">'
            f'{"+" if f["change_pct"] >= 0 else ""}{f["change_pct"]:.2f}%</span></div>'
            for f in mf.get("funds", [])
        )
        macro_html = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 10px;color:#2c3e50">&#127758; Macro Context</h3>
          <div style="display:flex;gap:20px;flex-wrap:wrap">
            <div style="flex:1;min-width:180px;background:#f8f9fa;border-radius:6px;padding:12px">
              <div style="font-size:11px;color:#888;margin-bottom:4px">USD / INR</div>
              <div style="font-size:22px;font-weight:bold;color:#2c3e50">{_h.escape(fx['label'])}</div>
              <div style="font-size:12px;color:{'#e74c3c' if fx['signal']=='WEAK_INR' else '#27ae60' if fx['signal']=='STRONG_INR' else '#7f8c8d'};margin-top:4px">
                {_h.escape(fx['note'])}
              </div>
            </div>
            <div style="flex:2;min-width:240px">
              <div style="font-size:11px;color:#888;margin-bottom:6px">EQUITY MF NAV (5-day change)</div>
              <div style="font-size:13px">{mf_rows if mf_rows else '<span style="color:#aaa">Data unavailable</span>'}</div>
              <div style="margin-top:8px;font-size:12px;color:{sig_color};font-weight:bold">
                {sig} &#8212; {_h.escape(mf.get('note', ''))}
              </div>
            </div>
          </div>
        </div>"""

    # ── NSE FII/DII + Block Deals + Corp Actions card ─────────
    nse_html = ""
    _fd = _nse.get("fii_dii", {})
    if _fd.get("available"):
        fii_color = "#27ae60" if _fd["fii_net"] >= 0 else "#e74c3c"
        dii_color = "#27ae60" if _fd["dii_net"] >= 0 else "#e74c3c"
        sig_label = _fd.get("signal", "").replace("_", " ")

        # Block deals rows
        bd_rows = ""
        for bd in _nse.get("block_deals", [])[:5]:
            bd_color = "#27ae60" if bd["deal_type"].upper() == "BUY" else "#e74c3c"
            bd_rows += (
                f'<div style="font-size:12px;padding:3px 0;border-bottom:1px solid #eee">'
                f'<span style="font-weight:bold">{_h.escape(bd["symbol"])}</span> '
                f'<span style="color:{bd_color}">{_h.escape(bd["deal_type"])}</span> '
                f'{bd["quantity"]:,.0f} shares @ ₹{bd["price"]:,.0f} '
                f'(₹{bd["value_cr"]:.1f}Cr) — {_h.escape(bd["client"][:30])}</div>'
            )

        # Corp action warnings
        ca_rows = ""
        for ca in _nse.get("corp_actions_today", [])[:5]:
            ca_rows += (
                f'<div style="font-size:12px;padding:3px 0;border-bottom:1px solid #eee;color:#e67e22">'
                f'⚠️ <strong>{_h.escape(ca["symbol"])}</strong> '
                f'{_h.escape(ca["action_type"])} ex-date {_h.escape(ca["ex_date"])} '
                f'({ca["days_away"]}d) — {_h.escape(ca["subject"][:50])}</div>'
            )

        nse_html = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 12px;color:#2c3e50">🏦 NSE Institutional Data ({_h.escape(_fd.get("date",""))})</h3>
          <div style="display:flex;gap:16px;flex-wrap:wrap;margin-bottom:12px">
            <div style="flex:1;min-width:150px;background:#f8f9fa;border-radius:6px;padding:12px;text-align:center">
              <div style="font-size:11px;color:#888">FII/FPI Net</div>
              <div style="font-size:20px;font-weight:bold;color:{fii_color}">₹{_fd["fii_net"]:+,.0f}Cr</div>
              <div style="font-size:11px;color:#888">B:{_fd["fii_buy"]:,.0f} S:{_fd["fii_sell"]:,.0f}</div>
            </div>
            <div style="flex:1;min-width:150px;background:#f8f9fa;border-radius:6px;padding:12px;text-align:center">
              <div style="font-size:11px;color:#888">DII Net</div>
              <div style="font-size:20px;font-weight:bold;color:{dii_color}">₹{_fd["dii_net"]:+,.0f}Cr</div>
              <div style="font-size:11px;color:#888">B:{_fd["dii_buy"]:,.0f} S:{_fd["dii_sell"]:,.0f}</div>
            </div>
            <div style="flex:2;min-width:200px;background:#f8f9fa;border-radius:6px;padding:12px">
              <div style="font-size:11px;color:#888;margin-bottom:4px">Signal</div>
              <div style="font-size:14px;font-weight:bold;color:#2c3e50">{_h.escape(sig_label)}</div>
              <div style="font-size:12px;color:#555;margin-top:4px">{_h.escape(_fd.get("note",""))}</div>
            </div>
          </div>
          {f'<div style="margin-bottom:8px"><strong style="font-size:12px;color:#888">BLOCK DEALS</strong>{bd_rows}</div>' if bd_rows else ''}
          {f'<div><strong style="font-size:12px;color:#888">CORPORATE ACTION ALERTS</strong>{ca_rows}</div>' if ca_rows else ''}
        </div>"""

    pead_html = ''
    if pead_summary:
        buy_rows = pead_summary.get('top_buys') or []
        watch_rows = [row for row in (pead_summary.get('rows') or []) if row.get('signal') == 'WATCH']
        buy_line = ', '.join('{0} ({1})'.format(row.get('symbol', '—'), row.get('pead_class', 'Unknown')) for row in buy_rows[:5]) or 'None'
        watch_line = ', '.join('{0} ({1})'.format(row.get('symbol', '—'), row.get('pead_class', 'Unknown')) for row in watch_rows[:5]) or 'None'
        pead_html = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 10px;color:#2c3e50">&#129504; PEAD Watchlist (Earnings + Momentum)</h3>
          <div style="font-size:13px;color:#555;line-height:1.7">
            <div><strong>BUY signals:</strong> {_h.escape(buy_line)}</div>
            <div><strong>WATCH:</strong> {_h.escape(watch_line)}</div>
          </div>
        </div>"""

    # ── Lesson HTML ───────────────────────────────────────────
    lesson_html = ''
    if lesson:
        lesson_html = f"""
        <div style="background:white;padding:20px;margin-top:2px">
          <h3 style="margin:0 0 10px;color:#2c3e50">&#128214; Daily Learning</h3>
          <div style="border-left:4px solid #2980b9;padding:10px 14px;background:#f0f7ff;border-radius:0 6px 6px 0">
            <div style="font-weight:bold;color:#2c3e50;margin-bottom:6px">{_h.escape(lesson.get('title',''))}</div>
            <div style="font-size:13px;color:#555;line-height:1.6">{_h.escape(lesson.get('body',''))}</div>
            <div style="margin-top:8px;font-size:12px;color:#2980b9;font-style:italic">
              &#128204; Application: {_h.escape(lesson.get('application',''))}
            </div>
          </div>
        </div>"""

    # ── Header journal summary ────────────────────────────────
    j_stats = ''
    if stats.get('total_trades', 0) > 0:
        pnl     = stats.get('total_pnl', 0)
        pnl_col = '#27ae60' if pnl >= 0 else '#e74c3c'
        pf      = stats.get('profit_factor', 0)
        pf_s    = f"{pf:.2f}" if pf != float('inf') else '&#8734;'
        j_stats = f"""
        <div style="font-size:12px;color:rgba(255,255,255,0.6);margin-top:8px">
          {stats['total_trades']} closed trades &nbsp;&#124;&nbsp;
          Win rate {stats.get('win_rate',0):.0f}% &nbsp;&#124;&nbsp;
          P&amp;L <span style="color:{pnl_col};font-weight:bold">{'+'if pnl>=0 else ''}&#8377;{abs(pnl):,.0f}</span> &nbsp;&#124;&nbsp;
          Profit factor {pf_s}
        </div>"""

    return f"""<html><body style="font-family:Arial,sans-serif;max-width:900px;margin:auto;padding:20px;background:#f5f6fa">

    <!-- HEADER -->
    <div style="background:#2c3e50;color:white;padding:20px;border-radius:8px 8px 0 0">
      <h2 style="margin:0">&#127758; Morning Decision Engine</h2>
      <p style="margin:5px 0;opacity:0.8">Swing Screener &nbsp;&#124;&nbsp; {_h.escape(now_label)}</p>
      {j_stats}
    </div>

    <!-- SECTION 1: TODAY'S PLAN -->
    {_pe.format_plan_html(plan)}

    <!-- SECTION 2: PORTFOLIO HEALTH -->
    {_pe.format_portfolio_health_html(portfolio_health, drawdown_stats, stats, capital_alloc)}

    <!-- SECTION 3: OPEN POSITIONS -->
    {_pe.format_positions_html(position_data)}

    <!-- SECTION 4: HOLDINGS REVIEW -->
    {_pe.format_holdings_html(holdings_actions, _holdings_meta)}

    <!-- SECTION 5: TOP OPPORTUNITIES (OUR research when VIVEK has no entry) -->
    {_pe.format_opportunities_html(
        opportunities, n=5,
        our_is_research=bool(_vivek_action and _vivek_action.get('action') == 'WAIT')
    )}

    <!-- PHASE 9: VIVEK + OUR STRATEGY -->
    {format_phase9_morning_html(_p9_data) if (_p9_data and format_phase9_morning_html) else ''}

    <!-- KRONOS DISCOVERIES (short-horizon 5-20D confirmation, embedded inline) -->
    {_kronos_html}

    <!-- SECTION 6: CAPITAL DEPLOYMENT -->
    {_pe.format_capital_html(capital_alloc, market)}

    <!-- SECTION 7: RISK WARNINGS -->
    {_pe.format_risk_warnings_html(risk_warnings)}

    <!-- SECTION 8: CHECKLIST -->
    {_pe.format_checklist_html(plan)}

    <!-- SECTION 9: AI COACH -->
    {_pe.format_coach_html(ai_text)}

    <!-- MONEY FLOW -->
    {flow_html}

    <!-- MACRO CONTEXT (USD/INR + MF Flows) -->
    {macro_html}

    <!-- NSE INSTITUTIONAL (FII/DII + Block Deals + Corp Actions) -->
    {nse_html}

    <!-- PEAD WATCHLIST -->
    {pead_html}

    <!-- LESSON -->
    {lesson_html}

    <!-- FOOTER -->
    <div style="background:#fff3cd;padding:15px;margin-top:2px;border-radius:0 0 8px 8px;font-size:13px;color:#856404">
      &#9888; Enter only after 9:45 AM. Never average down on a loser.<br>
      &#9888; Before any new entry &#8594; <strong>python3 pretrade_check.py SYMBOL</strong>
    </div>

    </body></html>"""


if __name__ == '__main__':
    run_full_brief()
