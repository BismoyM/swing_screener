"""
Phase 7 — Fair OUR vs VIVEK Strategy Championship

RESEARCH ONLY. Isolated research module, no connection to live trading systems.

System A — OUR V1 (Phase-5 edge trigger):
  Entry : _is_crossup(prev_score, curr_score, MIN_SCORE=40)
          Score must cross UP through 40. One entry per setup; no re-entry while elevated.
  Exit  : close < entry_stop          → STOP    (next-day open − slippage)
          close > entry_target_1       → TARGET_1 (next-day open − slippage)
          end of window                → FORCE_CLOSE (last bar close − slippage)

System B — VIVEK (Junction-2 entry):
  Entry : VEQ_Confirmed_Buy == True
          Junction-2: Golden Cross (EMA10 > EMA20) AND trend = BULLISH
  Exit  : VEQ_Sell  → SELL       (next-day open − slippage)
          VEQ_Close → CLOSE      (next-day open − slippage)
          end of window → FORCE_CLOSE (last bar close − slippage)

Both systems use identical:
  - WATCHLIST[:20] (20-symbol universe)
  - ₹50,000 position size, 0.1% slippage/side, ₹20 txn cost/side
  - Next-day-open execution; last-bar force-close
  - Windows: 30, 60, 90, 180 calendar days

IS / OOS chronological split (no parameter fitting in either period):
  In-sample  : 4 windows anchored at _END_DATE − 180 days
  Out-of-sample: 4 windows anchored at _END_DATE (today)
  Non-overlapping: OOS 180d ends today; IS 180d ends 180 days ago.

Championship ranking (6 dimensions + consistency):
  1. Profit Factor   4. Win Rate
  2. Expectancy      5. Trade Count
  3. Max Drawdown    6. Net P&L
  + Consistency: wins more windows by PF

DO NOT: import any live trading, order management, or notification system.
DO NOT: modify score_single(), opportunity_finder.py, VIVEK engine, exits,
        thresholds, indicators, dashboard, paper trading, or broker integration.
"""

import os
import sys
from datetime import timedelta

import numpy as np
import pandas as pd

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from phase4_fair_comparison import (
    _END_DATE,
    _LOOKBACK_DAYS,
    _POSITION_SIZE,
    _SLIPPAGE_PCT,
    _SYMBOLS,
    _TXN_COST,
    _WINDOWS,
    _fmt_pnl,
    _metrics,
    _trade_table,
    precompute_our_scores,
    run_vivek_v1_backtest,
)
from phase5_edge_trigger import (
    MIN_SCORE,
    _get_init_prev_score,
    _is_crossup,
    run_our_v1_backtest_edge,
)
from market_data import get_candles
from strategy.vivek_equity_tool import generate_vivek_signals

# Chronological IS/OOS boundary: IS ends here, OOS starts here.
_IS_END_DATE = _END_DATE - timedelta(days=180)


# ── extended metrics ───────────────────────────────────────────────────────────

def _championship_metrics(trades, window_days):
    """
    _metrics() plus exposure_pct and total_txn_cost.

    exposure_pct   = min(100, sum(holding_days) / window_days * 100)
    total_txn_cost = len(trades) * _TXN_COST * 2  (entry + exit sides)
    """
    m = _metrics(trades)
    if not trades:
        m["exposure_pct"]   = 0.0
        m["total_txn_cost"] = 0.0
        return m
    total_holding       = sum(t.get("holding_days", 0) for t in trades)
    m["exposure_pct"]   = round(min(100.0, total_holding / window_days * 100), 1) if window_days > 0 else 0.0
    m["total_txn_cost"] = len(trades) * _TXN_COST * 2
    return m


# ── championship ranking ───────────────────────────────────────────────────────

_DIMENSIONS = [
    ("Profit Factor", "profit_factor", True),
    ("Expectancy",    "expectancy",    True),
    ("Max Drawdown",  "max_drawdown",  True),  # stored negative; less negative = higher = better
    ("Win Rate",      "win_rate",      True),
    ("Trade Count",   "trade_count",   True),
    ("Net P&L",       "net_pnl",       True),
]


def _rank_championship(per_window_our, per_window_vivek):
    """
    Score 6 dimensions for each of the 4 windows (24 possible points per strategy).
    Add 1 bonus point for consistency (strategy that wins more windows by PF).

    Args:
        per_window_our:   dict {window_days: championship_metrics_dict}
        per_window_vivek: same

    Returns:
        {
          'our_pts': float,
          'vivek_pts': float,
          'winner': str,           # 'OUR' | 'VIVEK' | 'TIED'
          'detail': list,          # (window, dimension_label, winner, our_val, vivek_val)
          'consistency_our': int,  # windows won by OUR on PF
          'consistency_vivek': int,
          'consistency_winner': str,
        }
    """
    our_pts   = 0.0
    vivek_pts = 0.0
    detail    = []

    for days in _WINDOWS:
        om = per_window_our.get(days, {})
        vm = per_window_vivek.get(days, {})
        for label, key, higher_better in _DIMENSIONS:
            ov = om.get(key, 0) or 0
            vv = vm.get(key, 0) or 0
            if ov == vv:
                our_pts += 0.5; vivek_pts += 0.5; w = "TIED"
            elif higher_better:
                if ov > vv:
                    our_pts += 1.0; w = "OUR"
                else:
                    vivek_pts += 1.0; w = "VIVEK"
            else:
                # lower is better (not currently used since max_drawdown stored negative)
                if ov < vv:
                    our_pts += 1.0; w = "OUR"
                else:
                    vivek_pts += 1.0; w = "VIVEK"
            detail.append((days, label, w, ov, vv))

    # Consistency bonus
    our_pf_wins   = sum(
        1 for d in _WINDOWS
        if (per_window_our.get(d) or {}).get("profit_factor", 0) >
           (per_window_vivek.get(d) or {}).get("profit_factor", 0)
    )
    vivek_pf_wins = sum(
        1 for d in _WINDOWS
        if (per_window_vivek.get(d) or {}).get("profit_factor", 0) >
           (per_window_our.get(d) or {}).get("profit_factor", 0)
    )

    if our_pf_wins > vivek_pf_wins:
        our_pts += 1.0; cons_winner = "OUR"
    elif vivek_pf_wins > our_pf_wins:
        vivek_pts += 1.0; cons_winner = "VIVEK"
    else:
        our_pts += 0.5; vivek_pts += 0.5; cons_winner = "TIED"

    winner = "OUR" if our_pts > vivek_pts else ("VIVEK" if vivek_pts > our_pts else "TIED")

    return {
        "our_pts":            our_pts,
        "vivek_pts":          vivek_pts,
        "winner":             winner,
        "detail":             detail,
        "consistency_our":    our_pf_wins,
        "consistency_vivek":  vivek_pf_wins,
        "consistency_winner": cons_winner,
    }


# ── confluence overlap (descriptive) ──────────────────────────────────────────

def _count_confluence_overlap(df, score_cache, veq, start_date, end_date):
    """
    For each bar in [start_date, end_date] count how often:
      - OUR edge signal fires (_is_crossup)
      - VIVEK entry signal fires (VEQ_Confirmed_Buy)
      - Both fire on the same bar
      - Neither fires

    Returns:
        {'our_only': int, 'vivek_only': int, 'both': int, 'neither': int, 'total_bars': int}
    """
    mask    = (df.index >= start_date) & (df.index <= end_date)
    sub_df  = df.loc[mask]
    sub_veq = veq.loc[mask]

    common = sub_df.index.intersection(sub_veq.index)
    if len(common) == 0:
        return {"our_only": 0, "vivek_only": 0, "both": 0, "neither": 0, "total_bars": 0}

    sub_df  = sub_df.loc[common]
    sub_veq = sub_veq.loc[common]

    date_to_full = {d: p for p, d in enumerate(df.index)}
    conf_buy     = sub_veq["VEQ_Confirmed_Buy"].values
    dates        = sub_df.index.to_list()
    n            = len(dates)

    prev_score = _get_init_prev_score(score_cache, df, start_date)
    our_only = vivek_only = both = neither = 0

    for i in range(n):
        full_pos   = date_to_full.get(dates[i])
        info       = score_cache.get(full_pos) if full_pos is not None else None
        curr_score = info["score"] if info is not None else None

        our_fires   = _is_crossup(prev_score, curr_score, MIN_SCORE)
        vivek_fires = bool(conf_buy[i])

        if our_fires and vivek_fires:
            both += 1
        elif our_fires:
            our_only += 1
        elif vivek_fires:
            vivek_only += 1
        else:
            neither += 1

        if curr_score is not None:
            prev_score = curr_score

    return {
        "our_only":   our_only,
        "vivek_only": vivek_only,
        "both":       both,
        "neither":    neither,
        "total_bars": n,
    }


# ── report helpers ─────────────────────────────────────────────────────────────

def _fmt_m(m, field, fmt="pnl"):
    v = m.get(field, 0)
    if fmt == "pnl":
        return _fmt_pnl(v)
    if fmt == "pct":
        return f"{v}%"
    if fmt == "f2":
        return f"{v:.2f}" if v != float("inf") else "∞"
    return str(v)


def _metrics_table(our_m, vivek_m):
    rows = [
        "| Metric | OUR V1 | VIVEK |",
        "|---|---|---|",
    ]
    fields = [
        ("Trades",            "trade_count",   ""),
        ("Win Rate",          "win_rate",       "pct"),
        ("Profit Factor",     "profit_factor",  "f2"),
        ("Expectancy",        "expectancy",     "pnl"),
        ("Net P&L",           "net_pnl",        "pnl"),
        ("Max Drawdown",      "max_drawdown",   "pnl"),
        ("Avg Winner",        "avg_winner",     "pnl"),
        ("Avg Loser",         "avg_loser",      "pnl"),
        ("Largest Winner",    "largest_win",    "pnl"),
        ("Largest Loser",     "largest_loss",   "pnl"),
        ("Avg Holding Days",  "avg_holding_days", ""),
        ("Exposure %",        "exposure_pct",   "pct"),
        ("Total Txn Cost",    "total_txn_cost", "pnl"),
    ]
    for label, key, fmt in fields:
        ov = our_m.get(key, 0)
        vv = vivek_m.get(key, 0)
        if fmt == "pnl":
            osv = _fmt_pnl(ov)
            vsv = _fmt_pnl(vv)
        elif fmt == "pct":
            osv = f"{ov}%"
            vsv = f"{vv}%"
        elif fmt == "f2":
            osv = f"{ov:.2f}" if ov != float("inf") else "∞"
            vsv = f"{vv:.2f}" if vv != float("inf") else "∞"
        else:
            osv = str(ov)
            vsv = str(vv)
        rows.append(f"| {label} | {osv} | {vsv} |")
    return "\n".join(rows)


def _championship_table(ranking):
    rows = [
        "| Window | Dimension | Winner | OUR Value | VIVEK Value |",
        "|---|---|---|---|---|",
    ]
    for (days, label, w, ov, vv) in ranking["detail"]:
        if label in ("Net P&L", "Max Drawdown", "Expectancy", "Avg Winner", "Avg Loser"):
            osv = _fmt_pnl(ov)
            vsv = _fmt_pnl(vv)
        elif label == "Profit Factor":
            osv = f"{ov:.2f}" if ov != float("inf") else "∞"
            vsv = f"{vv:.2f}" if vv != float("inf") else "∞"
        elif label == "Win Rate":
            osv = f"{ov}%"
            vsv = f"{vv}%"
        else:
            osv = str(ov)
            vsv = str(vv)
        marker = " ◀" if w != "TIED" else ""
        rows.append(f"| {days}d | {label} | {w}{marker} | {osv} | {vsv} |")
    return "\n".join(rows)


def _overlap_table(overlaps_by_window):
    rows = [
        "| Window | OUR Only | VIVEK Only | Both | Neither | Total Bars |",
        "|---|---|---|---|---|---|",
    ]
    for days, ov in overlaps_by_window.items():
        total = ov["total_bars"]
        pct_both = f"{ov['both']/total*100:.1f}%" if total else "—"
        rows.append(
            f"| {days}d | {ov['our_only']} | {ov['vivek_only']} | "
            f"{ov['both']} ({pct_both}) | {ov['neither']} | {total} |"
        )
    return "\n".join(rows)


def _build_report(
    oos_results,
    is_results,
    symbols_run,
    symbols_skipped,
    overlaps_by_window,
    end_date,
    is_end_date,
):
    lines = [
        "# PHASE 7 — FAIR OUR vs VIVEK STRATEGY CHAMPIONSHIP",
        "",
        f"**Run date:** {end_date}",
        f"**Symbols:** {', '.join(symbols_run)}",
    ]
    if symbols_skipped:
        lines.append(f"**Skipped (insufficient data):** {', '.join(symbols_skipped)}")
    lines += [
        "",
        "---",
        "",
        "## Entry Validation",
        "",
        "### System A — OUR V1 (Phase-5 Edge Trigger)",
        "",
        "- **Entry condition**: `_is_crossup(prev_score, curr_score, MIN_SCORE=40)`",
        "  — score must transition from `< 40` to `>= 40` on this bar.",
        "- **No re-entry** while score stays elevated. Score must drop below 40 and recover.",
        "- **Exit**: close < `entry_stop` → STOP | close > `entry_target_1` → TARGET_1 | end of window → FORCE_CLOSE",
        "- **Price**: next-day open ± 0.1% slippage. Force-close: last bar close − 0.1%.",
        "",
        "### System B — VIVEK (Junction-2 Entry)",
        "",
        "- **Entry condition**: `VEQ_Confirmed_Buy == True`",
        "  — Junction-2: EMA10 crosses above EMA20 while trend = BULLISH.",
        "- **Exit**: VEQ_Sell (structural breakdown) → SELL |",
        "  VEQ_Close (momentum failing, structure intact) → CLOSE | end of window → FORCE_CLOSE",
        "- **No stop-loss**. Exit is signal-driven or force-closed.",
        "- **Price**: next-day open − 0.1% slippage. Force-close: last bar close − 0.1%.",
        "",
        "**These are fundamentally different entry mechanisms.** OUR detects a scoring crossup;",
        "VIVEK detects a Golden Cross + trend confirmation. They can and do diverge on the same data.",
        "",
        "---",
        "",
        "## IS/OOS Chronological Split",
        "",
        "| Period | End Date | Windows | Note |",
        "|---|---|---|---|",
        f"| In-sample (IS) | {is_end_date} | 30/60/90/180d ending {is_end_date} | Older data |",
        f"| Out-of-sample (OOS) | {end_date} | 30/60/90/180d ending {end_date} | Recent data |",
        "",
        "Non-overlapping: OOS 180d ends today; IS 180d ends 180 days ago.",
        "No parameters were fit to either period — both strategies use fixed pre-specified rules.",
        "",
        "---",
        "",
        "## OUT-OF-SAMPLE (OOS) Comparison",
        "",
        f"**End date:** {end_date}",
        "",
    ]

    oos_our_metrics   = {}
    oos_vivek_metrics = {}

    for days in _WINDOWS:
        our_all   = []
        vivek_all = []
        for sym in symbols_run:
            sd = oos_results.get(days, {}).get(sym, {})
            our_all.extend(sd.get("our", []))
            vivek_all.extend(sd.get("vivek", []))

        start_dt  = str(end_date - timedelta(days=days))
        our_m     = _championship_metrics(our_all, days)
        vivek_m   = _championship_metrics(vivek_all, days)
        oos_our_metrics[days]   = our_m
        oos_vivek_metrics[days] = vivek_m

        lines += [
            f"### {days}-Day OOS Window ({start_dt} → {end_date})",
            "",
            _metrics_table(our_m, vivek_m),
            "",
            f"#### OUR V1 Trades ({len(our_all)})",
            "",
            _trade_table(our_all, "OUR V1"),
            "",
            f"#### VIVEK Trades ({len(vivek_all)})",
            "",
            _trade_table(vivek_all, "VIVEK"),
            "",
            "---",
            "",
        ]

    # Consistency matrix
    lines += [
        "## Consistency Matrix (OOS)",
        "",
        "| Metric | 30d | 60d | 90d | 180d |",
        "|---|---|---|---|---|",
    ]
    for label, key, _ in _DIMENSIONS:
        cells = []
        for days in _WINDOWS:
            ov = oos_our_metrics[days].get(key, 0) or 0
            vv = oos_vivek_metrics[days].get(key, 0) or 0
            if ov > vv:
                cells.append("**OUR**")
            elif vv > ov:
                cells.append("**VIVEK**")
            else:
                cells.append("TIED")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    lines += ["", "---", ""]

    # Championship scoring
    ranking = _rank_championship(oos_our_metrics, oos_vivek_metrics)
    lines += [
        "## Championship Scoring (OOS)",
        "",
        f"**OUR total points: {ranking['our_pts']:.1f}**",
        f"**VIVEK total points: {ranking['vivek_pts']:.1f}**",
        f"**CHAMPION: {ranking['winner']}**",
        "",
        f"Consistency (PF wins): OUR {ranking['consistency_our']}/4 windows, "
        f"VIVEK {ranking['consistency_vivek']}/4 windows → {ranking['consistency_winner']}",
        "",
        _championship_table(ranking),
        "",
        "---",
        "",
    ]

    # IS comparison
    lines += [
        "## IN-SAMPLE (IS) Validation",
        "",
        f"**End date:** {is_end_date}",
        "*(Separate chronological period — does not overlap with OOS)*",
        "",
    ]

    is_our_metrics   = {}
    is_vivek_metrics = {}

    for days in _WINDOWS:
        our_all   = []
        vivek_all = []
        for sym in symbols_run:
            sd = is_results.get(days, {}).get(sym, {})
            our_all.extend(sd.get("our", []))
            vivek_all.extend(sd.get("vivek", []))

        start_dt  = str(is_end_date - timedelta(days=days))
        our_m     = _championship_metrics(our_all, days)
        vivek_m   = _championship_metrics(vivek_all, days)
        is_our_metrics[days]   = our_m
        is_vivek_metrics[days] = vivek_m

        lines += [
            f"### {days}-Day IS Window ({start_dt} → {is_end_date})",
            "",
            _metrics_table(our_m, vivek_m),
            "",
            "---",
            "",
        ]

    is_ranking = _rank_championship(is_our_metrics, is_vivek_metrics)
    lines += [
        f"**IS Champion: {is_ranking['winner']}** "
        f"(OUR {is_ranking['our_pts']:.1f} pts vs VIVEK {is_ranking['vivek_pts']:.1f} pts)",
        "",
        "---",
        "",
    ]

    # Confluence overlap
    lines += [
        "## Confluence Signal Overlap (Descriptive Only — OOS)",
        "",
        "How often OUR edge-trigger and VIVEK Junction-2 fire on the same bar.",
        "This is observational — no strategy change is implied.",
        "",
        _overlap_table(overlaps_by_window),
        "",
        "> OUR BUY + VIVEK BUY = Confluence opportunity (high-confidence overlap).",
        "> The overlap rate informs whether Confluence testing would have a meaningful sample size.",
        "",
        "---",
        "",
    ]

    # Final verdict
    oos_winner = ranking["winner"]
    is_winner  = is_ranking["winner"]

    lines += [
        "## Final Verdict",
        "",
        "### 1. Is OUR better?",
        "",
    ]

    if oos_winner == "OUR":
        lines.append(
            f"**OUR wins the OOS championship** with {ranking['our_pts']:.1f} pts vs "
            f"VIVEK's {ranking['vivek_pts']:.1f} pts across {len(_WINDOWS)} windows."
        )
    elif oos_winner == "VIVEK":
        lines.append(
            f"**No.** VIVEK wins the OOS championship with {ranking['vivek_pts']:.1f} pts vs "
            f"OUR's {ranking['our_pts']:.1f} pts."
        )
    else:
        lines.append("**Inconclusive.** Championship is tied in the OOS period.")

    lines += ["", "### 2. Is VIVEK better?", ""]

    if oos_winner == "VIVEK":
        lines.append(
            f"**VIVEK wins** — higher championship points across the 6 ranking dimensions."
        )
    elif oos_winner == "OUR":
        lines.append(
            f"**No.** OUR is the OOS champion by championship points."
        )
    else:
        lines.append("**Inconclusive.** Too close to declare a winner.")

    lines += [
        "",
        "### 3. Are they complementary?",
        "",
        "OUR entry fires on a scoring crossup (momentum + structure quality crossing threshold).",
        "VIVEK entry fires on a Golden Cross + trend confirmation.",
        "These are structurally different signals that can — but need not — coincide.",
        "The confluence overlap table above shows how often they agree in each window.",
        "If overlap is low (< 15% of bars), they are largely independent — genuinely complementary.",
        "If overlap is high, they are detecting the same conditions in different ways.",
        "",
        "### 4. Which has better risk-adjusted performance?",
        "",
    ]

    oos_our_90  = oos_our_metrics.get(90, {})
    oos_vivek_90 = oos_vivek_metrics.get(90, {})
    our_pf   = oos_our_90.get("profit_factor", 0)
    vivek_pf = oos_vivek_90.get("profit_factor", 0)
    our_dd   = oos_our_90.get("max_drawdown", 0)
    vivek_dd = oos_vivek_90.get("max_drawdown", 0)

    lines.append(
        f"Reference: 90-day window. OUR PF={our_pf:.2f}, DD={_fmt_pnl(our_dd)}. "
        f"VIVEK PF={vivek_pf:.2f}, DD={_fmt_pnl(vivek_dd)}."
    )

    if our_pf > vivek_pf and our_dd > vivek_dd:
        lines.append("OUR has both better risk-adjusted return (PF) and lower drawdown on the 90d window.")
    elif vivek_pf > our_pf and vivek_dd > our_dd:
        lines.append("VIVEK has both better risk-adjusted return (PF) and lower drawdown on the 90d window.")
    else:
        lines.append(
            "Mixed: one strategy has better PF, the other has lower drawdown. "
            "See the consistency matrix for the full picture."
        )

    lines += [
        "",
        "### 5. Which is more consistent?",
        "",
        f"OUR wins {ranking['consistency_our']}/4 OOS windows by Profit Factor. "
        f"VIVEK wins {ranking['consistency_vivek']}/4.",
        "",
        "### 6. Which has better downside characteristics?",
        "",
    ]

    oos_our_dd_all   = [oos_our_metrics[d].get("max_drawdown", 0) for d in _WINDOWS]
    oos_vivek_dd_all = [oos_vivek_metrics[d].get("max_drawdown", 0) for d in _WINDOWS]
    our_avg_dd   = sum(oos_our_dd_all) / len(oos_our_dd_all)
    vivek_avg_dd = sum(oos_vivek_dd_all) / len(oos_vivek_dd_all)

    dd_winner = "OUR" if our_avg_dd > vivek_avg_dd else ("VIVEK" if vivek_avg_dd > our_avg_dd else "TIED")
    lines.append(
        f"Average max drawdown across 4 windows: OUR {_fmt_pnl(our_avg_dd)}, "
        f"VIVEK {_fmt_pnl(vivek_avg_dd)}. **{dd_winner} has smaller average drawdown.**"
    )

    lines += [
        "",
        "### 7. Which would you choose for paper validation?",
        "",
    ]

    if oos_winner == is_winner and oos_winner != "TIED":
        lines += [
            f"**{oos_winner}** — consistent champion across both IS and OOS periods.",
            "",
            "> This is a starting point for paper validation design, not a production recommendation.",
            "> Paper validation (real-time signals, no look-ahead) is the required next gate.",
        ]
    elif oos_winner == "TIED":
        lines += [
            "**Neither declared** — championship is too close to call.",
            "Consider running Confluence (both signals required) as a higher-confidence filter.",
            "",
            "> Paper validate both in parallel on a small capital allocation.",
        ]
    else:
        lines += [
            f"**{oos_winner}** wins OOS but **{is_winner}** wins IS.",
            "The divergence between IS and OOS suggests instability. "
            "Neither strategy has demonstrated robust cross-period dominance.",
            "",
            "> Do not rely solely on these results. Paper validation across a full market cycle is required.",
        ]

    lines += [
        "",
        "---",
        "",
        "## Important Limitations",
        "",
        "1. **Small sample sizes.** Many windows have fewer than 30 trades per strategy.",
        "   Results from sub-30 sample sizes are not statistically robust.",
        "",
        "2. **No parameter fitting.** Neither strategy's parameters were changed after",
        "   seeing results. MIN_SCORE=40 was set before Phase 4; VIVEK parameters are",
        "   the strategy author's original values.",
        "",
        "3. **20-stock universe.** A broader universe may produce different rankings.",
        "   The WATCHLIST[:20] is alphabetically first, not selected for any other property.",
        "",
        "4. **Historical data.** These are walk-forward simulations on past data,",
        "   not paper-validated real-time signals. Slippage estimates are approximate.",
        "",
        "5. **No live trading recommendation** is made or implied by this report.",
        "",
        f"*Generated by phase7_strategy_championship.py on {end_date}.*",
    ]

    return "\n".join(lines)


# ── main ───────────────────────────────────────────────────────────────────────

def main():
    end_date    = _END_DATE
    is_end_date = _IS_END_DATE

    print(f"Phase 7 Strategy Championship — {end_date}", flush=True)
    print(f"IS end date: {is_end_date}", flush=True)
    print(f"Symbols ({len(_SYMBOLS)}): {', '.join(_SYMBOLS)}", flush=True)
    print(f"Windows: {_WINDOWS} days", flush=True)
    print("", flush=True)

    oos_results: dict = {d: {} for d in _WINDOWS}
    is_results:  dict = {d: {} for d in _WINDOWS}
    overlaps_by_window: dict = {d: {"our_only": 0, "vivek_only": 0, "both": 0, "neither": 0, "total_bars": 0}
                                 for d in _WINDOWS}
    symbols_run:     list = []
    symbols_skipped: list = []

    for sym in _SYMBOLS:
        print(f"  [{sym}] Fetching {_LOOKBACK_DAYS}d of data ...", flush=True)
        df = get_candles(sym, interval="1d", days=_LOOKBACK_DAYS)
        if df is None or len(df) < 250:
            cnt = len(df) if df is not None else 0
            print(f"  [{sym}] SKIP — insufficient data ({cnt} rows)", flush=True)
            symbols_skipped.append(sym)
            continue

        try:
            from market_data import is_market_open
            if df.index[-1].date() == end_date and is_market_open():
                df = df.iloc[:-1]
        except Exception:
            pass

        if len(df) < 250:
            print(f"  [{sym}] SKIP — too short after live-candle strip", flush=True)
            symbols_skipped.append(sym)
            continue

        print(f"  [{sym}] Precomputing OUR scores ({len(df)} bars) ...", flush=True)
        score_cache = precompute_our_scores(df)

        print(f"  [{sym}] Computing VIVEK signals ...", flush=True)
        try:
            veq = generate_vivek_signals(df)
        except Exception as exc:
            print(f"  [{sym}] VIVEK error: {exc} — SKIP", flush=True)
            symbols_skipped.append(sym)
            continue

        oos_end_str = str(end_date)
        is_end_str  = str(is_end_date)

        for days in _WINDOWS:
            # OOS windows
            oos_start = str(end_date - timedelta(days=days))
            our_oos   = run_our_v1_backtest_edge(df, score_cache, oos_start, oos_end_str, sym)
            vivek_oos = run_vivek_v1_backtest(df, veq, oos_start, oos_end_str, sym)
            oos_results[days][sym] = {"our": our_oos, "vivek": vivek_oos}

            # IS windows
            is_start  = str(is_end_date - timedelta(days=days))
            our_is    = run_our_v1_backtest_edge(df, score_cache, is_start, is_end_str, sym)
            vivek_is  = run_vivek_v1_backtest(df, veq, is_start, is_end_str, sym)
            is_results[days][sym] = {"our": our_is, "vivek": vivek_is}

            # Confluence overlap (OOS only)
            ov = _count_confluence_overlap(df, score_cache, veq, oos_start, oos_end_str)
            for k in overlaps_by_window[days]:
                overlaps_by_window[days][k] += ov.get(k, 0)

            o_pnl = sum(t["net_pnl"] for t in our_oos)
            v_pnl = sum(t["net_pnl"] for t in vivek_oos)
            print(
                f"    {days}d OOS: OUR {len(our_oos)}T {_fmt_pnl(o_pnl)} | "
                f"VIVEK {len(vivek_oos)}T {_fmt_pnl(v_pnl)}",
                flush=True,
            )

        symbols_run.append(sym)

    print("\n  Generating report ...", flush=True)
    report = _build_report(
        oos_results,
        is_results,
        symbols_run,
        symbols_skipped,
        overlaps_by_window,
        end_date,
        is_end_date,
    )

    out_path = os.path.join(_ROOT, "PHASE7_STRATEGY_CHAMPIONSHIP_REPORT.md")
    with open(out_path, "w") as fh:
        fh.write(report)
    print(f"  Saved: {out_path}", flush=True)

    # Console summary
    print("\n" + "=" * 72, flush=True)
    print("CHAMPIONSHIP AGGREGATE SUMMARY", flush=True)
    print("=" * 72, flush=True)

    oos_our_m   = {}
    oos_vivek_m = {}
    for days in _WINDOWS:
        our_all   = []
        vivek_all = []
        for sym in symbols_run:
            sd = oos_results[days].get(sym, {})
            our_all.extend(sd.get("our", []))
            vivek_all.extend(sd.get("vivek", []))
        om = _championship_metrics(our_all, days)
        vm = _championship_metrics(vivek_all, days)
        oos_our_m[days]   = om
        oos_vivek_m[days] = vm
        print(
            f"\n{days}d OOS: OUR {om['trade_count']}T | WR {om['win_rate']}% | "
            f"PF {om['profit_factor']:.2f} | Net {_fmt_pnl(om['net_pnl'])}",
            flush=True,
        )
        print(
            f"         VIVEK {vm['trade_count']}T | WR {vm['win_rate']}% | "
            f"PF {vm['profit_factor']:.2f} | Net {_fmt_pnl(vm['net_pnl'])}",
            flush=True,
        )

    ranking = _rank_championship(oos_our_m, oos_vivek_m)
    print(f"\nChampionship: OUR {ranking['our_pts']:.1f} pts vs VIVEK {ranking['vivek_pts']:.1f} pts", flush=True)
    print(f"WINNER: {ranking['winner']}", flush=True)


if __name__ == "__main__":
    main()
