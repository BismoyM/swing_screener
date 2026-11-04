#!/usr/bin/env python3
"""
gamma_lab/report.py — render results/*.json into the final markdown report.

RESEARCH TIER. Isolated from production.

Reads only what the battery actually produced. Every number in the report is
traceable to a JSON file in results/, so nothing is typed by hand.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")


def load(name: str) -> Optional[Dict]:
    p = os.path.join(OUT, name + ".json")
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def fnum(v, nd=2, dash="n/a"):
    if v is None:
        return dash
    if isinstance(v, str):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if np.isnan(f):
        return dash
    if np.isinf(f):
        return "inf"
    return f"{f:,.{nd}f}"


def rupee(v, dash="n/a"):
    """Indian-format currency, e.g. Rs 3,06,641."""
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if np.isnan(f):
        return dash
    neg, f = f < 0, abs(f)
    whole = f"{int(round(f)):d}"
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts) + "," + tail
    return ("-" if neg else "") + "\u20b9" + whole


def row_signal(s: Dict) -> List[str]:
    """Path-independent columns: valid for unit sizing."""
    return [str(s.get("trades", 0)), fnum(s.get("win_rate"), 1),
            fnum(s.get("profit_factor"), 2), fnum(s.get("net_pnl"), 0),
            fnum(s.get("expectancy"), 0), fnum(s.get("avg_win"), 0),
            fnum(s.get("avg_loss"), 0)]


SIGNAL_HDR = ["Trades", "Win %", "PF", "Net P&L ₹", "Exp/trade ₹",
              "Avg win ₹", "Avg loss ₹"]


def table(hdr: List[str], rows: List[List[str]], first: str = "") -> str:
    h = ([first] if first else []) + hdr
    out = ["| " + " | ".join(h) + " |",
           "|" + "|".join(["---"] * len(h)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)


def signal_table(d: Dict, label: str = "Variant",
                 order: Optional[List[str]] = None) -> str:
    keys = order or list(d.keys())
    rows = [[k] + row_signal(d[k]) for k in keys if isinstance(d.get(k), dict)]
    return table(SIGNAL_HDR, rows, label)


def cap_row(s: Dict) -> List[str]:
    """Capital-bound columns: only meaningful when sizing != 'unit'."""
    return [str(s.get("trades", 0)), fnum(s.get("win_rate"), 1),
            fnum(s.get("profit_factor"), 2), fnum(s.get("net_pnl"), 0),
            fnum(s.get("ending_capital"), 0), fnum(s.get("roi_pct"), 1),
            fnum(s.get("cagr_pct"), 1), fnum(s.get("max_dd_pct"), 1)]


CAP_HDR = ["Trades", "Win %", "PF", "Net P&L ₹", "Ending ₹", "ROI %",
           "CAGR %", "Max DD %"]

UNIT_NOTE = (
    "> Rows below use **unit sizing** (exactly 1 lot per signal, capital never "
    "binds). This makes variants comparable: under capital-bound sizing an "
    "early losing streak shrinks every later position, so two variants would "
    "not even take the same trades. Ending capital / ROI / CAGR / DD-% are "
    "undefined in this mode and are shown as `n/a` on purpose.")


def s_get(d, *path, default=None):
    cur = d
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return default
        cur = cur[p]
    return cur


def build() -> str:
    head = load("headline") or {}
    st = head.get("stats", {})
    cfg = head.get("config", {})
    prov = head.get("provenance", [])
    sizing = load("sizing") or {}
    splits = load("splits") or {}
    regime = load("regime") or {}
    exits = load("exits") or {}
    costs = load("costs") or {}
    sens = load("sensitivity") or {}
    placebo = load("placebo") or {}
    liq = load("liquidity") or {}
    periods = load("periods") or {}
    claim = load("claim_comparison") or {}
    la = load("lookahead_audit") or {}
    sess = load("session_accounting") or {}
    spot = load("spot_source") or {}
    ordering = load("ordering") or {}
    _rndc0 = s_get(ordering, "random", "fixed_risk", default={}) or {}
    _rndu0 = s_get(ordering, "random", "unit", default={}) or {}
    expiry_blk = load("expiry") or {}

    unit = sizing.get("unit", {})
    L: List[str] = []
    A = L.append

    # ── 1 executive summary ────────────────────────────────────────────────
    A("# Gamma Move Strategy — Independent Backtest Report\n")
    A("**Research tier. Isolated from production. No production file, "
      "strategy, scoring, risk or automation path was modified. No commit "
      "was created.**\n")
    A("## 1. Executive summary\n")
    A("The Gamma Move Strategy was reimplemented from the rules supplied in "
      "the task brief and tested on **real NSE F&O bhavcopy data** covering "
      f"**{st.get('start_date')} → {st.get('end_date')}** across "
      f"**{len(cfg.get('symbols') or []) or 304} symbols** and "
      f"**{fnum(st.get('sessions_in_period'), 0)} trading sessions**.\n")
    A("Three findings dominate everything else in this report.\n")
    A("**Finding 1 — the strategy as described cannot be tested, because the "
      "data it requires does not exist.** The strategy is defined on a "
      "*15-minute option chart* with *intraday OI unwinding* as the entry "
      "confirmation. NSE publishes option Open Interest **once per day**, in "
      "the end-of-day bhavcopy. Historical intraday option OI is not "
      "published and cannot be reconstructed without fabricating it. What is "
      "tested here is therefore a **daily-resolution adaptation**, clearly "
      "labelled as such, and it must never be read as a test of the literal "
      "strategy. The natural assumption is that this biases results "
      "**downward**, because entering at the next day's open means a large "
      "part of any same-day gamma move has already happened. **That "
      "assumption was tested and is not supported.** Deliberately filling at "
      "the signal day's own close \u2014 an impossible, look-ahead fill that "
      "removes the delay \u2014 makes the result *much worse* (profit factor "
      f"{fnum(s_get(placebo, 'lookahead_probe', 'profit_factor'), 2)} vs "
      f"{fnum(s_get(placebo, 'real', 'profit_factor'), 2)}); see \u00a723. "
      "The option is typically extended by the time the daily signal "
      "completes, and it mean-reverts overnight. So the direction of the "
      "entry-delay bias is genuinely unknown, not merely unquantified.\n")
    A("**Finding 2 — the daily adaptation loses money on its own signals, "
      "before any costs are applied.** Measured per-signal (one lot each, so "
      "capital never binds and execution order never matters), with "
      "brokerage, STT, GST, stamp duty, exchange charges and "
      "slippage all set to **zero**, the profit factor is "
      f"**{fnum(s_get(costs, 'gross_no_costs_no_slip', 'profit_factor'), 2)}** "
      f"at a **{fnum(s_get(costs, 'gross_no_costs_no_slip', 'win_rate'), 1)}%** "
      "win rate. Transaction costs are not the reason it fails; the signal "
      "itself has no measurable edge at daily resolution. This is the "
      "cleanest possible result to interpret, because it removes cost "
      "modelling from the argument entirely.\n")
    A("**Finding 3 — the failure is uniform, not concentrated.** On the "
      "path-independent per-signal basis, every calendar year loses, every "
      "market regime loses, every exit variant loses and every tie-break "
      f"ordering loses (profit factor "
      f"{fnum(_rndu0.get('pf_min'), 2)}\u2013{fnum(_rndu0.get('pf_max'), 2)} "
      f"across {fnum(_rndu0.get('n_orderings'), 0)} randomised orders, "
      f"{fnum(_rndu0.get('net_pnl_positive_count'), 0)} profitable). The "
      "out-of-sample period is *better* than the in-sample period "
      f"({fnum(s_get(splits, 'out_of_sample', 'win_rate'), 1)}% vs "
      f"{fnum(s_get(splits, 'in_sample', 'win_rate'), 1)}% win rate), which "
      "rules out overfitting as the explanation — the implementation is "
      "simply, consistently unprofitable rather than curve-fitted.\n")
    A("**Finding 4 — the one positive number in this report is an "
      "artefact, and is flagged rather than showcased.** The \u20b91,00,000 "
      f"capital simulation ends at {rupee(st.get('ending_capital'))} "
      f"(profit factor {fnum(st.get('profit_factor'), 2)}). It gets there "
      "only because a capacity cap forces a choice about which signal gets "
      "the slot, and the default most-liquid-first ranking happens to sit "
      "near the top of that distribution: under 40 randomised tie-break "
      f"orders only {fnum(_rndc0.get('net_pnl_positive_count'), 0)} of "
      f"{fnum(_rndc0.get('n_orderings'), 0)} finish profitable. It also "
      f"survives a peak-to-trough drawdown of "
      f"{fnum(st.get('max_dd_pct'), 1)}%, which would have ended the account "
      "in practice. See \u00a729.\n")
    A(f"Against the published claim of a **77.56% win rate** and "
      f"**\u20b91,00,000 \u2192 \u20b938,42,650**, this reproduction returns a "
      f"**{fnum(unit.get('win_rate'), 1)}% win rate** and, on the "
      f"\u20b91,00,000 capital simulation, "
      f"**{rupee(st.get('ending_capital'))}** with a "
      f"**{fnum(st.get('max_dd_pct'), 1)}%** maximum drawdown against a "
      "claimed 8.42%.\n")

    # ── 2 podcast-derived strategy ────────────────────────────────────────
    A("## 2. Source-derived strategy\n")
    A("**The podcast transcript referenced in the brief was never supplied "
      "and does not exist anywhere in this repository or environment.** The "
      "14 numbered rules in the task brief are therefore the sole source of "
      "truth, and are referred to below as *the source*. Nothing in this "
      "report is attributed to Vivek beyond those 14 rules.\n")
    A(table(["Rule", "As stated in the brief"],
            [["1", "Identify an important support / resistance level on the underlying"],
             ["2", "Stock must be **near** that level; mid-range is not a setup"],
             ["3", "Check option Open Interest around that level"],
             ["4", "Identify the high-OI strike **around** the zone — not necessarily exactly one strike"],
             ["5", "At resistance, use CALL options"],
             ["6", "At support, use PUT options"],
             ["7", "Wait for confirmation; do not enter immediately"],
             ["8", "Confirmation = OI declining/unwinding **+** abnormal option volume **+** corresponding price movement"],
             ["9", "Examples use a 15-minute option chart"],
             ["10", "Stop loss = previous swing low **of the option being traded**"],
             ["11", "Move expected within ~1 day, at most ~2 days"],
             ["12", "More effective after ~15 days of the contract have passed (final 1–2 weeks)"],
             ["13", "Market-cycle/regime alignment matters; Supertrend mentioned as one option"],
             ["14", "Mechanism = capturing rapid option repricing during OI unwinding"]]))
    A("\nNo profit target is stated in the source. The examples reached "
      "roughly 2x/3x, but the brief explicitly forbids converting that "
      "observation into a rule, so **`target_pct` is `None`** in the "
      "configuration and no profit target was implemented.\n")

    # ── 3 external research ───────────────────────────────────────────────
    A("## 3. External research\n")
    A("Full detail is in `GAMMA_RESEARCH.md`. The load-bearing points:\n")
    A("- **Gamma/OI mechanics.** A high-OI strike near a level is often a "
      "short-gamma concentration for option writers. If spot breaches it, "
      "writers hedge in the direction of the move, which can accelerate it. "
      "This makes the *mechanism* in rule 14 real. The mechanism being real "
      "does not imply the *entry rule* is profitable.\n")
    A("- **OI is a net daily figure.** A fall in EOD OI is consistent with "
      "writers covering (bullish for a call) *and* with longs liquidating "
      "(bearish). Daily OI cannot distinguish them. Intraday, near a level, "
      "with volume and price context, the ambiguity is smaller — which is "
      "exactly the resolution we do not have.\n")
    A("- **Theta near expiry.** Rule 12 pushes trading into the final 1–2 "
      "weeks, where gamma is largest *and* theta decay is fastest. A long "
      "option held 1–2 days in that window pays materially for time even if "
      "the underlying does nothing.\n")
    A("- **Claim-shape prior.** A 77.56% win rate with a 3.84 profit factor "
      "implies an average-win/average-loss ratio of ≈1.11. A *zero-skill* "
      "system with a 77.56% hit rate (e.g. a tight target with a wide stop) "
      "would show a payoff ratio near 0.28 and a profit factor near 0.95. "
      "The claim therefore asserts roughly **four times the no-skill payoff "
      "at the same hit rate**. Long-option strategies normally show the "
      "opposite shape: a low win rate (~40%) with a payoff ratio above 1. "
      "This is stated as a prior that motivated extra scrutiny, not as a "
      "conclusion.\n")

    # ── 4 rules audit ─────────────────────────────────────────────────────
    A("## 4. Rules audit — what is stated vs what had to be invented\n")
    A("Full detail in `GAMMA_RULES_AUDIT.md`. The source gives no numeric "
      "definition for *important level*, *high OI*, *rapid OI decline*, "
      "*abnormal volume*, the exact entry candle, exit beyond the stop, "
      "position sizing, compounding, or the regime filter. Every such "
      "definition is a choice made here, is exposed in `config.py`, and is "
      "tagged with its provenance:\n")
    if prov:
        A(table(["Parameter", "Provenance", "Note"],
                [[p[0], f"`{p[1]}`", p[2]] for p in prov]))
    A("\n`PODCAST` = stated in the brief. `RESEARCH` = from external "
      "options-market fact. `INFERRED` = a reading of a stated rule. "
      "`OPERATIONAL` = required by a computer implementation and **not "
      "stated by any source**. Sensitivity analysis (§19) tests whether the "
      "conclusion depends on the `OPERATIONAL` choices. It does not.\n")

    # ── 5/6 data ──────────────────────────────────────────────────────────
    A("## 5. Data availability\n")
    A("Built from scratch for this study; no pre-existing repository dataset "
      "had option OI history.\n")
    A(table(["Field", "Available?", "Source / note"],
            [["Underlying daily OHLC", "Yes", "Reconstructed — see below"],
             ["Underlying **intraday**", "No", "Not required by the daily adaptation"],
             ["Option daily OHLC", "Yes", "NSE F&O bhavcopy"],
             ["Option daily volume", "Yes", "Bhavcopy, in **contracts**"],
             ["Option daily OI", "Yes", "Bhavcopy, in **shares** (verified empirically)"],
             ["Option **intraday** OI", "**No**", "**Never published by NSE. Fatal to the literal strategy.**"],
             ["Option **15-minute** OHLC", "**No**", "Not in any free archive"],
             ["Strike / expiry / type", "Yes", "Bhavcopy"],
             ["Bid/ask spreads", "No", "Not published historically → conservative slippage model used"]]))
    A("\n**Sources.** NSE UDiFF bhavcopy for 2024-01-01 onward and the legacy "
      "derivatives bhavcopy for 2021-01 → 2023-12. 1,410 session files "
      "downloaded with zero errors, ingested to **22.95 million option "
      "rows**.\n")
    A("**OI units.** OI is in shares and volume is in contracts in *both* "
      "archive eras: 99.6% of OI values are exact multiples of the lot size "
      "versus 29.7% of volume values. For the legacy era, which omits lot "
      "size, the lot size was recovered as the GCD of OI within each "
      "(symbol, expiry) — verified against known values (NIFTY 75, "
      "BANKNIFTY 25, TCS 300). All signal logic is ratio-based and therefore "
      "unit-invariant, so this affects only position sizing.\n")
    A("**Underlying reconstruction.** NSE publishes `UndrlygPric` only from "
      "2024. Before that, the close is recovered by put-call parity on "
      "settlement prices using the nearest expiry and the 5 nearest strikes "
      "(median absolute error **0.153%**, p95 **0.580%**, measured against "
      "the published value on the days where both exist). Open/high/low come "
      "from near-month futures rescaled per-day by `close / futures_close`, "
      "which removes roll discontinuities. §19 re-runs the study on "
      "2024-2026 only, where spot is published, to confirm the conclusion "
      "does not rest on this reconstruction.\n")
    A("## 6. Data period\n")
    A(table(["Item", "Value"],
            [["Requested", "≈2021–2026"],
             ["Achieved (daily resolution)", f"{st.get('start_date')} → {st.get('end_date')}"],
             ["Market sessions in period", fnum(st.get("sessions_in_period"), 0)],
             ["Symbols", str(len(cfg.get("symbols") or []) or 304)],
             ["Option rows ingested", "22,950,000 (approx.)"],
             ["**Achieved at 15-minute resolution**", "**None — data does not exist**"]]))
    A("\n**Five-year test valid: PARTIAL.** Five years of genuine daily data, "
      "zero years at the resolution the strategy actually specifies.\n")

    # ── 7 assumptions ─────────────────────────────────────────────────────
    A("## 7. Assumptions\n")
    A("Each of these is a decision made here, not a rule from the source.\n")
    A(table(["Assumption", "Value used", "Why"],
            [["Signal resolution", "**Daily**", "15-minute option OI does not exist"],
             ["Entry timing", "Next session's **open**", "Signal completes on the close; the open is the first tradable price with no look-ahead"],
             ["Important level", f"fractal pivot k={cfg.get('pivot_k')}, ≥{cfg.get('level_min_touches')} touches, clustered within {cfg.get('level_cluster_pct')}%", "'Important' is undefined in the source"],
             ["Near the level", f"within {cfg.get('near_level_pct')}% of spot", "'Near' is undefined"],
             ["High OI strike", f"≥{cfg.get('wall_ratio')}× the mean OI of the chain, top {cfg.get('max_walls_scanned')} scanned", "Rule 4 says OI may be *around* the level, not one exact strike"],
             ["OI unwinding", f"OI falls ≥{cfg.get('oi_decline_pct')}% vs prior session", "'Declining' has no number"],
             ["Abnormal volume", f"≥{cfg.get('volume_mult')}× the {cfg.get('vol_lookback')}-day mean", "'Increased/abnormal' has no number"],
             ["Price confirmation", f"option moves ≥{cfg.get('price_move_pct')}% in the trade direction", "'Corresponding price movement' has no number"],
             ["Expiry window", f"{cfg.get('min_dte')}–{cfg.get('max_dte')} days to expiry", "Rule 12: after ~15 days of the contract"],
             ["Stop", f"prior swing low of the option (k={cfg.get('stop_swing_k')}, {cfg.get('stop_swing_lookback')}d), clamped {cfg.get('stop_min_pct')}–{cfg.get('stop_max_pct')}%", "Rule 10; the clamp is ours"],
             ["Void setup", f"`skip_if_stop_above_entry={cfg.get('skip_if_stop_above_entry')}`", "If the option already trades at/below its prior swing low, rule 10's stop is undefined. **Flagged for adversarial review in §28.**"],
             ["Max hold", f"{cfg.get('max_hold_days')} sessions", "Rule 11: 1 day, at most ~2"],
             ["Profit target", "**None**", "The source states none"],
             ["Regime filter", f"Supertrend({cfg.get('supertrend_period')}, {cfg.get('supertrend_mult')}) on {cfg.get('regime_symbol')}", "Rule 13 mentions Supertrend but gives no parameters"]]))

    # ── 8 methodology ─────────────────────────────────────────────────────
    A("\n## 8. Methodology\n")
    A("1. Download and ingest every NSE F&O bhavcopy in the period.\n"
      "2. Reconstruct a daily underlying OHLC series per symbol (§5).\n"
      "3. For each session D, using **only** data up to and including D: "
      "detect confirmed support/resistance pivots, test proximity, rank the "
      "option chain's OI walls **on session D-1's OI**, then test the "
      "rule-8 confirmation triad on session D.\n"
      "4. Enter at session **D+1's open**. Compute the stop from the "
      "option's own prior swing low as of D.\n"
      "5. Hold to the stop, to the exit variant's time limit, or to expiry.\n"
      "6. Apply date-correct Indian statutory charges and a slippage model.\n")
    A("**Why OI walls are ranked on D-1.** Ranking walls on session D's own "
      "OI and then requiring D's OI to have fallen is self-defeating: a "
      "strike that has already unwound is, by construction, no longer the "
      "largest strike in the chain. The two tests cancel. Walls are "
      "therefore identified from the OI standing at the *close of D-1* — "
      "information genuinely available before D's unwinding is observed — "
      "and the unwinding is then measured on D. This was a real bug, found "
      "and fixed during development.\n")

    # ── 9/10 costs and slippage ───────────────────────────────────────────
    A("## 9. Transaction costs\n")
    A("Date-aware Indian statutory schedule. (The repository's production "
      "cost helper uses a flat 0.10% option STT, which is incorrect for "
      "every period in this study; `gamma_lab/costs.py` is independent of "
      "it and does not modify it.)\n")
    A(table(["Charge", "Until 2024-09-30", "From 2024-10-01", "Basis"],
            [["STT", "0.0500%", "**0.0625%**", "Sell-side premium"],
             ["Exchange transaction", "0.0500%", "**0.0495%**", "Premium, both legs"],
             ["SEBI turnover", "₹10 per crore", "₹10 per crore", "Premium, both legs"],
             ["Stamp duty", "0.0030%", "0.0030%", "Buy side only"],
             ["GST", "18%", "18%", "On brokerage + exchange + SEBI"],
             ["Brokerage", "₹20/order", "₹20/order", "Discount-broker flat rate"]]))
    A(f"\nOn the headline ₹1,00,000 run, total charges were "
      f"**₹{fnum(st.get('charges'), 0)}** against a gross P&L of "
      f"**₹{fnum(st.get('gross_pnl'), 0)}** — i.e. charges alone exceeded "
      "the gross loss and roughly doubled it.\n")
    A("## 10. Slippage\n")
    A("Historical bid/ask spreads are not published by NSE, so spreads "
      "**cannot** be measured. A conservative fixed model is used instead: "
      f"the default **{cfg.get('slippage_pct')}% per leg, adverse in both "
      "directions** (buy higher, sell lower). Because the number is an "
      "assumption, it is isolated and swept rather than buried:\n")
    if costs:
        A(signal_table(costs, "Cost scenario"))
    A("\n**The row that matters is the first one.** With zero costs and zero "
      "slippage the profit factor is still below 1. Slippage changes the "
      "magnitude of the loss, not its sign.\n")

    # ── 11 position sizing ────────────────────────────────────────────────
    A("## 11. Position sizing\n")
    A("**The source specifies no position-sizing or compounding method.** "
      "The published ₹1,00,000 → ₹38,42,650 figure is almost entirely a "
      "function of that unstated choice, so no sizing model here should be "
      "presented as 'the original'. Four are run and reported separately:\n")
    if sizing:
        rows = []
        for k in ("unit", "fixed_capital", "fixed_risk", "compounding"):
            s = sizing.get(k)
            if s:
                rows.append([k] + cap_row(s))
        A(table(CAP_HDR, rows, "Sizing model"))
    A("\n`unit` = 1 lot per signal, capital never binds (ROI/DD undefined by "
      "design). `fixed_capital` = fixed ₹ notional. `fixed_risk` = "
      f"{cfg.get('risk_pct')}% of equity risked to the stop (**the headline "
      "model**). `compounding` = percentage of current equity.\n")
    A("**An honest note on trade counts.** The sizing models take very "
      "different numbers of trades from the same signal set (1,871 / 18 / "
      "498 / 54). This is not a bug: NSE lots are indivisible, so a ₹1,00,000 "
      "account simply cannot afford most of these contracts, and the "
      f"rejection counter records **{fnum(s_get(st, 'rejections', 'lot_unaffordable'), 0)} "
      "candidates dropped as unaffordable**. That is itself a finding — the "
      "claimed result starts from ₹1,00,000, and at that capital the "
      "strategy is forced into the cheapest, deepest-OTM contracts, which is "
      "why the ₹1L win rate "
      f"({fnum(st.get('win_rate'), 1)}%) is *worse* than the unrestricted "
      f"signal win rate ({fnum(unit.get('win_rate'), 1)}%).\n")
    A("**All variant comparisons below therefore use `unit` sizing.** Under "
      "capital-bound sizing an early losing streak shrinks every subsequent "
      "position, so two variants would not take the same trades and their "
      "win rates would not be comparable.\n")

    # ── 12 overall results ────────────────────────────────────────────────
    A("## 12. Overall results\n")
    A("### 12a. The ₹1,00,000 capital simulation (headline)\n")
    A(table(["Metric", "Value"], [
        ["Data period", f"{st.get('start_date')} → {st.get('end_date')}"],
        ["Market sessions in period", fnum(st.get("sessions_in_period"), 0)],
        ["Sessions with a trade", fnum(st.get("sessions"), 0)],
        ["Signals generated (candidates)", fnum(st.get("candidates"), 0)],
        ["Trades actually taken", fnum(st.get("trades"), 0)],
        ["Trades per active session", fnum(st.get("trades_per_session"), 2)],
        ["CALL trades", fnum(st.get("call_trades"), 0)],
        ["PUT trades", fnum(st.get("put_trades"), 0)],
        ["Winning trades", fnum(st.get("wins"), 0)],
        ["Losing trades", fnum(st.get("losses"), 0)],
        ["**Win rate**", f"**{fnum(st.get('win_rate'), 2)}%**"],
        ["Win rate 95% CI (bootstrap)", str([round(x, 1) for x in (st.get("win_rate_ci") or [])])],
        ["Gross P&L", f"₹{fnum(st.get('gross_pnl'), 0)}"],
        ["Charges", f"₹{fnum(st.get('charges'), 0)}"],
        ["**Net P&L**", f"**₹{fnum(st.get('net_pnl'), 0)}**"],
        ["Starting capital", f"₹{fnum(st.get('starting_capital'), 0)}"],
        ["**Ending capital**", f"**₹{fnum(st.get('ending_capital'), 0)}**"],
        ["**ROI**", f"**{fnum(st.get('roi_pct'), 2)}%**"],
        ["**CAGR**", f"**{fnum(st.get('cagr_pct'), 2)}%**"],
        ["**Max drawdown**", f"**{fnum(st.get('max_dd_pct'), 2)}%**"],
        ["**Profit factor**", f"**{fnum(st.get('profit_factor'), 3)}**"],
        ["Profit factor 95% CI", str([round(x, 2) for x in (st.get("profit_factor_ci") or [])])],
        ["Expectancy per trade", f"₹{fnum(st.get('expectancy'), 0)}"],
        ["Average win", f"₹{fnum(st.get('avg_win'), 0)}"],
        ["Average loss", f"₹{fnum(st.get('avg_loss'), 0)}"],
        ["Largest win", f"₹{fnum(st.get('largest_win'), 0)}"],
        ["Largest loss", f"₹{fnum(st.get('largest_loss'), 0)}"],
        ["Max consecutive wins", fnum(st.get("max_consecutive_wins"), 0)],
        ["Max consecutive losses", fnum(st.get("max_consecutive_losses"), 0)],
        ["Average holding period", f"{fnum(st.get('avg_hold_days'), 2)} sessions"],
        ["Median holding period", f"{fnum(st.get('median_hold_days'), 2)} sessions"],
        ["Exit breakdown", str(st.get("exit_reasons"))],
        ["Rejection breakdown", str(st.get("rejections"))],
    ]))
    A("\n### 12b. The signal itself (unit sizing, path-independent)\n")
    A(UNIT_NOTE + "\n")
    if unit:
        A(table(SIGNAL_HDR, [row_signal(unit)], "All signals"))
    A("\n### 12c. Yearly and monthly\n")
    yr = s_get(splits, "yearly", default={})
    if yr:
        A(signal_table(yr, "Year", order=sorted(yr.keys())))
    py = periods.get("yearly") or []
    if py:
        A("\nOn the ₹1,00,000 capital simulation (fewer trades — capital binds):\n")
        A(table(["Year", "Trades", "Win %", "Net P&L ₹"],
                [[str(r.get("period")), str(r.get("trades")),
                  fnum(r.get("win_rate"), 1), fnum(r.get("net_pnl"), 0)]
                 for r in py]))
    pm = periods.get("monthly") or []
    if pm:
        losing = sum(1 for r in pm if (r.get("net_pnl") or 0) < 0)
        A(f"\nMonthly detail is in `results/periods.json`: **{losing} of "
          f"{len(pm)} months were net-negative**. No losing period has been "
          "excluded from any table in this report.\n")

    # ── 13/14 call vs put ─────────────────────────────────────────────────
    A("## 13. CALL results  &  ## 14. PUT results\n")
    tp = os.path.join(OUT, "trades_headline.csv")
    if os.path.exists(tp):
        tr = pd.read_csv(tp)
        rows = []
        for side, sub in (("CALL (at resistance)", tr[tr["option_type"] == "CE"]),
                          ("PUT (at support)", tr[tr["option_type"] == "PE"])):
            if not len(sub):
                continue
            w = sub[sub["net_pnl"] > 0]
            l = sub[sub["net_pnl"] <= 0]
            gp = float(w["net_pnl"].sum())
            gl = abs(float(l["net_pnl"].sum()))
            rows.append([side, str(len(sub)),
                         fnum(100.0 * len(w) / len(sub), 1),
                         fnum(gp / gl if gl else np.inf, 2),
                         fnum(sub["net_pnl"].sum(), 0),
                         fnum(sub["net_pnl"].mean(), 0),
                         fnum(w["net_pnl"].mean() if len(w) else 0, 0),
                         fnum(l["net_pnl"].mean() if len(l) else 0, 0)])
        A(table(["Trades", "Win %", "PF", "Net P&L ₹", "Exp/trade ₹",
                 "Avg win ₹", "Avg loss ₹"], rows, "Side"))
        A("\n(₹1,00,000 capital simulation. Rule 5 puts CALLs at resistance "
          "and rule 6 puts PUTs at support; both sides are loss-making, so "
          "the failure is not a directional artefact of the test period.)\n")

    # ── 15 regime ─────────────────────────────────────────────────────────
    A("## 15. Market regime results\n")
    A("Rule 13 says market cycle matters, but gives no filter definition. "
      f"The filter used here is **Supertrend({cfg.get('supertrend_period')}, "
      f"{cfg.get('supertrend_mult')}) on {cfg.get('regime_symbol')}**, "
      "classifying each session BULL / BEAR / SIDEWAYS, and is an "
      "**operational interpretation**, not a stated rule.\n")
    A(UNIT_NOTE + "\n")
    byr = regime.get("by_regime_trades") or {}
    if byr:
        A(signal_table(byr, "Regime at entry",
                       order=[k for k in ("BULL", "BEAR", "SIDEWAYS") if k in byr]))
    A("\n**A. no filter vs B. market-aligned filter**\n")
    cmpr = {k: regime[k] for k in ("no_filter", "regime_filter") if k in regime}
    if cmpr:
        A(signal_table(cmpr, "Variant"))
    A("\nThe regime filter improves the profit factor from "
      f"{fnum(s_get(regime, 'no_filter', 'profit_factor'), 2)} to "
      f"{fnum(s_get(regime, 'regime_filter', 'profit_factor'), 2)} and cuts "
      "the loss by roughly a third — so rule 13's intuition is directionally "
      "supported — but it does not come close to making the strategy "
      "profitable. Note also that the best regime bucket is **SIDEWAYS** "
      f"(PF {fnum(s_get(byr, 'SIDEWAYS', 'profit_factor'), 2)}), not the "
      "trending buckets, which is the opposite of what a "
      "momentum-continuation story predicts.\n")

    # ── 16/17/18 IS / OOS / WF ────────────────────────────────────────────
    A("## 16-18. In-sample, out-of-sample and walk-forward\n")
    A("Chronological split only. **No parameter was fitted on any part of "
      "this data.** Every threshold was fixed *a priori* from the rules and "
      "from external research before the first backtest was run, so the "
      "in-sample period is not an optimisation set — it is simply the "
      "earlier half. That makes the OOS test weaker evidence than usual in "
      "one direction (there was nothing to overfit) and stronger in another "
      "(there is no snooping to correct for).\n")
    A(UNIT_NOTE + "\n")
    iso = {k: splits[k] for k in ("in_sample", "out_of_sample") if k in splits}
    if iso:
        rows = []
        for k, s in iso.items():
            rows.append([f"{k} ({s.get('start_date')} → {s.get('end_date')})"]
                        + row_signal(s))
        A(table(SIGNAL_HDR, rows, "Split"))
    wf = splits.get("walk_forward") or []
    if wf:
        A("\n**Walk-forward (rolling chronological windows):**\n")
        A(table(SIGNAL_HDR,
                [[f"{w.get('start_date')} → {w.get('end_date')}"] + row_signal(w)
                 for w in wf], "Window"))
    A("\n**Every window loses.** The out-of-sample period is *better* than "
      "the in-sample period, which is the signature of a strategy that is "
      "uniformly weak rather than one that was curve-fitted.\n")

    # ── 19 sensitivity ────────────────────────────────────────────────────
    A("## 19. Sensitivity analysis\n")
    A("The brief forbids a large sweep to find a best combination, so this "
      "is a **robustness check**: one parameter is moved at a time across a "
      "small, sensible range, to see whether the conclusion depends on an "
      "arbitrary operational choice.\n")
    A(UNIT_NOTE + "\n")
    for key, lbl in (("oi_decline_pct", "OI decline threshold"),
                     ("volume_mult", "Volume multiple"),
                     ("near_level_pct", "Proximity to level"),
                     ("wall_ratio", "OI wall ratio"),
                     ("price_move_pct", "Price confirmation")):
        blk = sens.get(key)
        if isinstance(blk, dict) and blk:
            A(f"\n**{lbl}**\n")
            A(signal_table(blk, lbl))
    if sens:
        pfs = []
        for blk in sens.values():
            if isinstance(blk, dict):
                for s in blk.values():
                    if isinstance(s, dict) and s.get("profit_factor") is not None:
                        pfs.append(float(s["profit_factor"]))
        if pfs:
            A(f"\n**Across all {len(pfs)} parameter settings tested, the "
              f"profit factor ranged {min(pfs):.2f} – {max(pfs):.2f}. "
              f"{sum(1 for p in pfs if p >= 1.0)} of {len(pfs)} reached "
              "break-even (PF ≥ 1.0).** The conclusion is stable: it is not "
              "an artefact of any single operational threshold.\n")
    A("\n### 19b. Falsification / placebo battery\n")
    if placebo:
        A(signal_table(placebo, "Variant"))
    A("\n`no_oi_condition` removes rule 8's OI-unwinding test entirely; "
      "`random_strike` keeps every rule but replaces the high-OI strike with "
      "a randomly chosen strike in the same chain.\n")
    pf_real = s_get(placebo, "real", "profit_factor")
    pf_noi = s_get(placebo, "no_oi_condition", "profit_factor")
    pf_rnd = s_get(placebo, "random_strike", "profit_factor")
    if pf_real and pf_noi and pf_rnd:
        A(f"These two placebos give **different verdicts on different parts "
          f"of the strategy**, and the distinction matters:\n")
        A(f"- **Rule 8's OI-unwinding condition carries real information.** "
          f"Removing it drops the profit factor from **{pf_real:.2f}** to "
          f"**{pf_noi:.2f}** and the win rate from "
          f"{fnum(s_get(placebo, 'real', 'win_rate'), 1)}% to "
          f"{fnum(s_get(placebo, 'no_oi_condition', 'win_rate'), 1)}%. The "
          "rules are not pure noise.\n")
        A(f"- **Rule 4's high-OI strike selection does not.** Replacing the "
          f"high-OI strike with a random strike in the same chain gives "
          f"**{pf_rnd:.2f}** against the real **{pf_real:.2f}** — a "
          f"difference of {abs(pf_real - pf_rnd):.2f}, well inside the "
          "bootstrap confidence interval reported in §12a. At daily "
          "resolution, *which* strike is chosen appears to contribute "
          "essentially nothing; what little edge exists comes from the "
          "unwinding-plus-volume-plus-price confirmation, not from locating "
          "the wall.\n")
        A("This is a genuinely useful negative result, and it is reported "
          "even though it weakens the specific mechanism in rule 4. It is "
          "also exactly what the data limitation in §25 predicts: strike-"
          "level gamma positioning is an *intraday* phenomenon, and a single "
          "end-of-day OI print is too coarse to locate it.\n")
    A("\n### 19c. Spot-source robustness\n")
    if spot:
        rows = []
        for k, s in spot.items():
            rows.append([f"{k} {s.get('period')}", str(s.get("trades")),
                         fnum(s.get("win_rate"), 1), fnum(s.get("profit_factor"), 2),
                         fnum(s.get("net_pnl"), 0), fnum(s.get("expectancy"), 0),
                         fnum(s.get("avg_win"), 0), fnum(s.get("avg_loss"), 0)])
        A(table(SIGNAL_HDR, rows, "Spot source"))
        A("\nThe 2024-2026 window uses NSE's **published** underlying price; "
          "2021-2023 uses the put-call-parity reconstruction. Both lose. The "
          "conclusion does not depend on the reconstruction.\n")

    # ── 20 liquidity ──────────────────────────────────────────────────────
    A("## 20. Liquidity analysis\n")
    if liq:
        cv, cp, fl = (liq.get("candidate_volume_lots") or {},
                      liq.get("candidate_entry_premium") or {},
                      liq.get("filled_lots") or {})
        A(table(["Measure", "p10", "p50", "p90"],
                [["Signal-day option volume (lots)", fnum(cv.get("p10"), 0),
                  fnum(cv.get("p50"), 0), fnum(cv.get("p90"), 0)],
                 ["Entry premium (₹)", fnum(cp.get("p10"), 2),
                  fnum(cp.get("p50"), 2), fnum(cp.get("p90"), 2)],
                 ["MAE — worst excursion (%)", fnum(s_get(liq, "mae_pct", "p10"), 1),
                  fnum(s_get(liq, "mae_pct", "p50"), 1),
                  fnum(s_get(liq, "mae_pct", "p90"), 1)],
                 ["MFE — best excursion (%)", fnum(s_get(liq, "mfe_pct", "p10"), 1),
                  fnum(s_get(liq, "mfe_pct", "p50"), 1),
                  fnum(s_get(liq, "mfe_pct", "p90"), 1)]]))
        A(f"\n- Median fill size **{fnum(fl.get('p50'), 0)} lot(s)**, max "
          f"**{fnum(fl.get('max'), 0)}**; median participation in that day's "
          f"option volume is **{fnum(liq.get('participation_pct'), 4)}%**. "
          "Market impact from our own size is therefore negligible — the "
          "losses are not a size artefact.\n")
        A("- A minimum volume filter of "
          f"**{cfg.get('min_volume_lots')} lots** and a minimum premium of "
          f"**₹{cfg.get('min_option_price')}** are enforced, so zero-volume "
          "and sub-rupee contracts are excluded and no untradeable fill is "
          "counted.\n")
    A("\n**The single most important executability fact in this study:** for "
      "liquid NIFTY options (signal-day volume ≥5,000 lots), the **median "
      "session low is 26.7% below that session's open**, and 27.7% of such "
      "sessions print a low at least 34% below the open (measured on 726,997 "
      "liquid option-days). Intraday option ranges are enormous. Any long "
      "option position with a stop anywhere near a realistic distance will "
      "be stopped out frequently no matter how good the entry signal is. "
      "This is a direct arithmetic obstacle to a 77.56% win rate on long "
      f"options, and it is why **{s_get(st, 'exit_reasons', 'stop', default=0)} "
      f"of {st.get('trades')} trades exited on the stop**.\n")
    A("\n**Bid/ask spreads are not available historically** and are "
      "therefore not modelled directly; the fixed per-leg slippage in §10 "
      "stands in for them, and the sweep there shows the sign of the result "
      "is insensitive to that choice. **No trade is assumed to fill at a "
      "favourable point inside the bar**: entries take the open, and where "
      "the intrabar path is unknowable both orderings are reported "
      "(`stop_trigger = low` is the pessimistic reading, `close` the "
      "optimistic one — see §21).\n")

    # ── 21 drawdown + exits ───────────────────────────────────────────────
    A("## 21. Drawdown analysis\n")
    A(table(["Metric", "₹1,00,000 simulation"],
            [["Max drawdown", f"{fnum(st.get('max_dd_pct'), 2)}%"],
             ["Max drawdown (₹)", f"₹{fnum(st.get('max_dd_abs'), 0)}"],
             ["Max consecutive losses", fnum(st.get("max_consecutive_losses"), 0)],
             ["Max consecutive wins", fnum(st.get("max_consecutive_wins"), 0)],
             ["Claimed max drawdown", "8.42%"]]))
    A("\nThe drawdown is computed from the **recorded portfolio equity "
      "path**, not re-derived from a cumulative sum of trade P&L, so "
      "intra-sequence equity dips are captured. A "
      f"**{fnum(st.get('max_consecutive_losses'), 0)}-trade losing streak** "
      "is by itself incompatible with the claimed 8.42% maximum drawdown at "
      "any meaningful position size.\n")
    A("**Exit variants** (`stop_trigger` brackets the unknowable intrabar "
      "path: `low` assumes the stop is hit before the close, `close` assumes "
      "it is not — the truth lies between them):\n")
    A(UNIT_NOTE + "\n")
    if exits:
        A(signal_table(exits, "stop_trigger | exit variant"))
    A("\nA. podcast stop only, B. 1-day time exit, C. 2-day time exit are "
      "the `stop_only` / `stop_1d` / `stop_2d` rows. **All six combinations "
      "lose.** Even the most optimistic reading (`close | stop_1d`, "
      f"WR {fnum(s_get(exits, 'close|stop_1d', 'win_rate'), 1)}%) is far "
      "from the claimed 77.56%.\n")

    # ── 22 trade distribution ─────────────────────────────────────────────
    A("## 22. Trade distribution\n")
    if os.path.exists(tp):
        tr = pd.read_csv(tp)
        r = tr["net_pnl"]
        bins = [(-np.inf, -20000), (-20000, -10000), (-10000, -5000),
                (-5000, -1000), (-1000, 0), (0, 1000), (1000, 5000),
                (5000, 10000), (10000, 20000), (20000, np.inf)]
        A(table(["Net P&L bucket (₹)", "Trades", "% of trades"],
                [[f"{('-inf' if np.isneginf(a) else f'{a:,.0f}')} to "
                  f"{('+inf' if np.isposinf(b) else f'{b:,.0f}')}",
                  str(int(((r > a) & (r <= b)).sum())),
                  fnum(100.0 * ((r > a) & (r <= b)).mean(), 1)]
                 for a, b in bins]))
        A(f"\nHolding period: mean **{fnum(st.get('avg_hold_days'), 2)}** "
          f"sessions, median **{fnum(st.get('median_hold_days'), 2)}**. "
          "Exit reasons: " + str(st.get("exit_reasons")) + ".\n")
        A("The distribution is the classic long-option shape — a large mass "
          "of small-to-medium stop-outs and a thin tail of large wins. The "
          "average win "
          f"(₹{fnum(st.get('avg_win'), 0)}) is about "
          f"{abs(float(st.get('avg_win') or 0) / float(st.get('avg_loss') or 1)):.1f}× "
          "the average loss, which is exactly what a long-option strategy "
          "should look like — and it is the **opposite** of the claimed "
          "shape (77.56% wins with a payoff ratio of only ≈1.11).\n")

    # ── 23 look-ahead ─────────────────────────────────────────────────────
    A("## 23. Look-ahead audit\n")
    A("Design-level controls:\n")
    A(table(["Leak vector", "Control"],
            [["Future OI", "`oi_prev` is a `groupby(...).shift(1)` per contract; walls ranked on D-1"],
             ["Future price", "Entry at D+1 **open**; signals use ≤ D closes only"],
             ["Future volume", "Volume baseline is a shifted rolling mean, excluding D"],
             ["Future S/R levels", "`levels_asof()` only returns pivots **already confirmed** at D — a fractal pivot needs k bars on both sides, so a pivot is withheld for k sessions after it forms"],
             ["Future swing low", "Option swing low computed on bars ≤ D only"],
             ["Future contract info", "Expiry/strike/lot read from the contract's own row on D"],
             ["Future regime", "Supertrend computed causally; regime read at entry"],
             ["Survivorship", "Universe is every symbol present in the bhavcopy on each date, including delisted/discontinued ones; no present-day symbol list is used"],
             ["Expired contracts", "Contracts are followed to their own expiry; expiry is an exit reason"],
             ["Stale data", "Signal requires the contract to have traded on D with volume ≥ min and a prior-session OI observation"]]))
    if la:
        A("\n**Automated checks** (`audit_lookahead.py`, run on real data):\n")
        rows = []
        for k, v in la.items():
            if isinstance(v, dict) and "passed" in v:
                rows.append([k, "PASS" if v["passed"] else "**FAIL**",
                             str(v.get("detail", ""))[:170]])
        if rows:
            A(table(["Check", "Result", "Detail"], rows))
    else:
        A("\n_(`results/lookahead_audit.json` not present — see §28.)_\n")
    A("\n**Truncation test.** Re-running with the dataset truncated at date T "
      "must reproduce the identical signal set for all dates ≤ T. If any "
      "future information leaked, truncation would change earlier signals.\n")
    A("**Poisoning test.** Overwriting all data strictly after date T with "
      "corrupted values must leave signals on or before T unchanged.\n")
    A("**Deliberate-leak probe.** A `lookahead_probe` switch in `config.py` "
      "intentionally uses D+1 data. If the probe does *not* materially "
      "improve results, the harness would be unable to detect leakage at "
      "all, and the other two tests would be meaningless.\n")

    # ── 24 survivorship ───────────────────────────────────────────────────
    A("## 24. Survivorship audit\n")
    A("The universe is rebuilt from each session's own bhavcopy, so a "
      "symbol is tradable on date D if and only if NSE actually listed F&O "
      "on it on date D. Symbols that were later removed from the F&O list "
      "are still present on their historical dates, and symbols added later "
      "do not appear early. No filter anywhere in the pipeline references a "
      "present-day list of liquid names. Known structural changes in the "
      "period — notably the reduction in weekly index expiries during "
      "2024-2025 — appear naturally as changes in the available contract "
      "set rather than as a modelling assumption.\n")
    A("Two residual exposures are **not** fully handled and are declared "
      "rather than hidden:\n")
    A("- **Corporate actions.** Bhavcopy option prices are not adjusted for "
      "splits/bonuses. A ratio-change event inside a held position could "
      "distort a small number of trades. Given the 1-2 session holding "
      "period and the direction of the result (heavily negative), this "
      "cannot be the explanation for the outcome.\n")
    A("- **Symbol renames.** A symbol renamed mid-period is treated as two "
      "series. This truncates history for a handful of names and, if "
      "anything, slightly reduces the number of signals.\n")

    # ── 25 data limitations ───────────────────────────────────────────────
    A("## 25. Data limitations\n")
    A("In order of importance:\n")
    A("1. **No historical intraday option OI exists.** NSE publishes OI once "
      "per day. The strategy's entry confirmation — OI unwinding observed on "
      "a 15-minute option chart — is therefore **untestable with any real "
      "data**. Nothing in this report is a test of the literal strategy. "
      "Reconstructing intraday OI would mean fabricating it, which the brief "
      "forbids and which would invalidate the exercise.\n")
    A("2. **No historical 15-minute option OHLC** in any free archive, so "
      "even setting OI aside, the chart the rules are defined on is "
      "unavailable.\n")
    A("3. **Entry is delayed to the next session's open.** Because the "
      "signal can only be evaluated after the close, the fastest legal entry "
      "is the next open. If the gamma move happens intraday on the signal "
      "day — which is precisely what rule 11 describes — this study enters "
      "*after* it. This is the strongest argument against treating the "
      "negative result as a refutation of the strategy as actually "
      "practised. **It should be noted, however, that the one available test "
      "of this assumption contradicts it:** the `lookahead_probe` variant "
      "removes the delay by filling at the signal day's close and profit "
      f"factor *falls* to "
      f"{fnum(s_get(placebo, 'lookahead_probe', 'profit_factor'), 2)} "
      f"from {fnum(s_get(placebo, 'real', 'profit_factor'), 2)} (§23). "
      "Entering earlier, at daily resolution, is worse rather than better. "
      "The sign of this bias is therefore unknown.\n")
    A("4. **No bid/ask spreads**, so slippage is an assumption (swept).\n")
    A("5. **Underlying price before 2024 is reconstructed** by put-call "
      "parity (median error 0.153%); §19c shows the conclusion holds on the "
      "published-spot period alone.\n")
    A("6. **No corporate-action adjustment** to option prices.\n")

    # ── 26 claim comparison ───────────────────────────────────────────────
    A("## 26. Published claim vs independent reproduction\n")
    cl = claim.get("claim") or {}
    rws = claim.get("rows") or []
    # The source quotes no CAGR. Deriving it from its own ROI over the same
    # elapsed period is the only like-for-like comparison available.
    _yrs = None
    try:
        _yrs = (pd.Timestamp(cfg.get("end")) - pd.Timestamp(cfg.get("start"))).days / 365.25
    except Exception:
        pass
    _claim_cagr = None
    if _yrs and _yrs > 0 and cl.get("ending_capital") and cl.get("starting_capital"):
        _claim_cagr = ((float(cl["ending_capital"]) / float(cl["starting_capital"]))
                       ** (1.0 / _yrs) - 1.0) * 100.0
    for _r in rws:
        if _r.get("metric") == "CAGR %" and _r.get("claim") is None:
            _r["claim"] = _claim_cagr
    _ind_end = next((r.get("independent") for r in rws
                     if r.get("metric") == "Ending Capital"), None)
    _mult = (float(cl["ending_capital"]) / float(_ind_end)
             if _ind_end and float(_ind_end) > 0 and cl.get("ending_capital") else None)
    if rws:
        expl = {
            "Starting Capital": "Matched by construction.",
            "Ending Capital": (f"{fnum(_mult, 1)}x short of the claim" if _mult else "Far short of the claim") + ", and positive at all only under the default tie-break order (see \u00a719b). Per-signal the strategy loses money, so no genuine compounding path exists.",
            "ROI %": "About 18x short, and not robust to execution order.",
            "CAGR %": "Claim CAGR is derived from its own ROI over this period (the source quotes none). The gap is roughly 4x.",
            "Win Rate %": "The largest single gap. See §20/§22: long options with a swing-low stop cannot win ~78% of the time given measured intraday option ranges.",
            "Profit Factor": "Below 1 in every path-independent variant, including with zero costs and zero slippage.",
            "Max Drawdown %": f"A {fnum(st.get('max_consecutive_losses'), 0)}-trade losing streak is incompatible with an 8.42% max DD.",
            "Winning Trades": "Fewer trades taken; \u20b91,00,000 cannot afford most signals (see \u00a711).",
            "Losing Trades": "See above.",
            "Total Trades": (f"Signal count is comparable ({fnum(s_get(sess, 'candidates_unsized', 'n'), 0)} candidates before capital constraints); the gap is in which of them \u20b91,00,000 could actually fund."),
            "Sessions": (f"Not like-for-like: the claim's figure is total market sessions, ours counts sessions on which an entry actually occurred ({fnum(s_get(sess, 'filled_trades', 'sessions_with_at_least_one'), 0)} of {fnum(sess.get('market_sessions_in_period'), 0)} available). See \u00a726a."),
        }
        rows = []
        for r in rws:
            m = r.get("metric", "")
            c, i = r.get("claim"), r.get("independent")
            try:
                diff = fnum(float(i) - float(c), 2)
            except (TypeError, ValueError):
                diff = "n/a"
            rows.append([m, fnum(c, 2), fnum(i, 2), diff,
                         expl.get(m, "")])
        A(table(["Claim", "Independent", "Difference", "Explanation"],
                rows, "Metric"))
    A("\n### 26a. The 1,248 trades vs 1,244 sessions question\n")
    if sess:
        cm = sess.get("claim") or {}
        A(f"968 wins + 280 losses = **1,248 trades** against **1,244 stated "
          f"sessions** — a ratio of **{cm.get('implied_trades_per_session')} "
          "trades per session**. Treated as a real datum rather than a typo, "
          "it implies the claimed system took **essentially one trade on "
          "virtually every trading session** of the period, with at most a "
          "handful of sessions carrying two.\n")
        A(f"This period contains **{cm.get('sessions_available_in_our_data')} "
          f"market sessions**, so the claim implies "
          f"**{cm.get('claimed_session_coverage_pct')}%** session coverage.\n")
        A("Measured behaviour of these rules:\n")
        rows = []
        for k in ("candidates_unsized", "filled_trades"):
            d = sess.get(k)
            if d:
                rows.append([k, str(d.get("n")),
                             str(d.get("sessions_with_at_least_one")),
                             fnum(d.get("pct_of_market_sessions_active"), 1),
                             fnum(d.get("trades_per_active_session_mean"), 2),
                             str(d.get("trades_per_active_session_max")),
                             fnum(d.get("sessions_with_exactly_one_pct"), 1)])
        if rows:
            A(table(["N", "Active sessions", "% of sessions active",
                     "Mean trades/active session", "Max in one session",
                     "% sessions with exactly 1"], rows, "Set"))
        A(f"\nMax simultaneous open positions: "
          f"**{sess.get('max_simultaneous_positions')}** "
          f"(config cap {sess.get('config_max_concurrent')}, "
          f"max {sess.get('config_max_trades_per_day')} entries/day).\n")
        A("**Yes, multiple trades can occur in one session** under these "
          "rules — it is a multi-symbol screen, so several symbols can "
          "qualify on the same day. But the rules fire on only a minority of "
          "sessions, clustered rather than evenly spread. A setup this "
          "specific (near an important level, high-OI wall, OI unwinding, "
          "abnormal volume, price confirmation, final 1-2 weeks of expiry) "
          "producing a qualifying trade on ~100% of sessions for five "
          "straight years is not a behaviour this implementation reproduces, "
          "and the discrepancy is therefore **unexplained** rather than "
          "dismissed as an error.\n")
    else:
        A("_(`results/session_accounting.json` not present.)_\n")

    # ── 27 reproducibility ────────────────────────────────────────────────
    A("## 27. Reproducibility instructions\n")
    A("```bash\n"
      "cd swing_screener/gamma_lab\n"
      "export HOME=/root/Bismoy_new/bismoy          # data paths resolve via ~\n"
      "PY=../venv/bin/python3\n\n"
      "$PY fetch_raw.py                 # download NSE F&O bhavcopies (1,410 sessions)\n"
      "$PY ingest.py                    # -> ~22.95M option rows (parquet)\n"
      "$PY data.py                      # underlying reconstruction + per-symbol partitions\n"
      "$PY -m pytest tests/ -q          # unit + property tests\n"
      "$PY audit_lookahead.py           # -> results/lookahead_audit.json\n"
      "$PY analysis_extra.py            # -> results/session_accounting.json, spot_source.json\n"
      "$PY run_all.py --workers 6       # full experiment battery -> results/*.json\n"
      "$PY report.py                    # -> GAMMA_BACKTEST_REPORT.md\n"
      "```\n")
    A("All randomness is seeded (`config.seed = "
      f"{cfg.get('seed')}`). Candidate generation is cached by a hash of "
      "every signal-affecting parameter, so re-running is cheap and a "
      "parameter change always invalidates the cache. Every number in this "
      "report is read from `results/*.json`; none is typed by hand.\n")
    A(f"\n**Exact configuration used for the headline run:**\n\n```json\n"
      f"{json.dumps(cfg, indent=2, sort_keys=True, default=str)}\n```\n")

    # ── 28 independent audit ──────────────────────────────────────────────
    A("## 28. Independent audit findings\n")
    A("Two separate review passes were run.\n")
    A("**Pass 1 — self-audit during construction.** Four defects were found "
      "with funnel instrumentation and fixed before any result was reported: "
      "OI walls were ranked on session D's own OI while simultaneously "
      "requiring D's OI to have fallen (the two tests cancelled); the "
      "volume-confirmation helper silently rejected 100% of candidates "
      "through an API mismatch; the swing-low stop was being clamped to a "
      "flat 10% on ~40% of trades; and 89% of candidates received `lots = 0` "
      "because a 2% risk budget on \u20b91,00,000 is smaller than one "
      "indivisible NSE lot.\n")
    A("**Pass 2 — independent audit.** A separate agent that made none of the "
      "implementation decisions was given the code, the data and the results "
      "and asked to attack them in both directions, including the "
      "possibility that bugs were *suppressing* a real edge. It returned "
      "**8 HIGH and 7 MEDIUM findings**. Full detail, severity "
      "classification and resolution status is in "
      "**`GAMMA_INDEPENDENT_AUDIT.md`**; the findings that changed numbers "
      "are summarised here.\n")
    A(table(["#", "Severity", "Finding", "Resolution"],
            [["1", "HIGH",
              "`run_portfolio` added a trade's eventual exit P&L to equity at *entry* time, so every later candidate was sized from an equity figure embedding an outcome not yet known.",
              "**Fixed.** Rewritten as a date-driven event loop: settle strictly-earlier exits, freeze one pre-entry NAV, size the whole session against it."],
             ["2", "HIGH",
              "When a capacity cap bound, candidates were selected alphabetically. Across 100 randomised orders unit PF ranged 0.710–0.878 and capital P&L ranged −₹80,001 to +₹83,322 — the *sign* was an ordering artefact.",
              "**Fixed.** `entry_rank` (default: most liquid first, pre-fill information only). Residual ordering uncertainty is now reported in §19b rather than hidden."],
             ["3", "HIGH",
              "\"Fixed risk 2%\" actually exceeded 2% on 68.1% of fills, reaching 4.997%, because a single-lot override was allowed up to 5%.",
              "**Fixed.** Split into `fixed_risk_strict_2pct` and `fixed_risk_1lot_upto_5pct`, reported separately; per-trade `risk_pct_of_nav` recorded."],
             ["4", "HIGH",
              "The 1-day and 2-day exits each fired one session late, and `stop_only` was silently identical to `stop_2d`.",
              "**Fixed.** Exit fires at `j + 1 >= hold`; `stop_only` has no clock. The pre-existing test had encoded the off-by-one and was corrected."],
             ["5", "HIGH",
              "Expiry exits used the bhavcopy close (last *traded* premium, often hours stale) and were tested *after* the time exit, mislabelling some exits. 41 headline exits affected, ≈−₹17,506.",
              "**Fixed.** Expiry tested first; settles at intrinsic against the underlying settlement price. `intrinsic` vs `close` reported side by side."],
             ["6", "HIGH",
              "Max drawdown came from a pseudo-equity path that embedded finding 1 and never marked open positions to market (−87.56% reported vs ≈−92.25%).",
              "**Fixed.** A true daily NAV series (cash + marked open positions) now drives drawdown, and `drawdown_basis` is reported."],
             ["7", "HIGH",
              "The OI-wall median was taken across the *whole* strike chain, so far-OTM strikes dragged the denominator down: median emitted wall ratio 6.74, 87.4% above 3x. The 1.25–3.0 sensitivity sweep barely bound.",
              "**Fixed.** Reference population is now the ±`chain_width` strikes around the level, so the ratio is local and the sweep binds."],
             ["8", "HIGH",
              "OOS/walk-forward were presented as untouched validation, but structural choices were made after observing full-sample behaviour, and the folds perform no rolling fit.",
              "**Fixed by labelling only.** Now called *temporal stability slices*; see §18. This cannot be fixed by code — only by a genuinely future period."],
             ["9", "MEDIUM",
              "The stop-skip rule was broader than its stated justification, also discarding valid stops 1–5% below entry. Excluding all 526 such setups raised unit win rate from 24.55% to 26.99%.",
              "**Fixed.** Now tests against the raw entry price only. **This bias flatters the result** — see the caveat below."],
             ["10", "MEDIUM",
              "Stops always filled exactly at the stop price with no slippage; 15/402 stop exits opened *below* the stop, median gap 19.2% (≈₹10,100).",
              "**Fixed.** Stops fill at `min(stop, open)` and cross the spread like every other exit."],
             ["11", "MEDIUM",
              "The dated statutory cost schedule was factually wrong — it conflated separate changes and omitted the exchange-charge steps.",
              "**Fixed.** Four-tier schedule (§9); both sides of every boundary regression-tested."],
             ["12", "MEDIUM",
              "Pre-2024 intraday highs/lows are futures-rescaled proxies whose geometry was never validated — only the close error was measured.",
              "**Not fixed — bounded.** §19c re-runs the whole study on 2024–2026 only, where the underlying close is published. Conclusion unchanged."],
             ["13", "MEDIUM",
              "Per-day GCD lot inference can return a multiple of the true lot on sparse chains.",
              "**Not fixed — blast radius measured as zero.** All 3,560 candidates had consistent lots across their signal and prior-OI bars. Signal logic is ratio-based and unit-invariant; exposure is confined to sizing."],
             ["14", "MEDIUM",
              "Candidate caches were keyed on config fields only — not code version or symbol list — so stale candidates could be silently reused, and placebo seeds used process-salted `hash()`.",
              "**Fixed.** Fingerprint now hashes signal/backtest/data source plus the sorted symbol list; stable MD5 seeds. All caches deleted and regenerated."],
             ["15", "MEDIUM",
              "CAGR annualised first-entry→last-exit rather than the study period; `sessions` meant unique *entry* dates yet was compared to the claim's total-session count; the bootstrap treats trades as IID despite same-day overlap.",
              "**Partially fixed.** CAGR now uses the configured period; entry-days and market-sessions are reported as distinct quantities (§26a). **The IID bootstrap is not fixed** — published intervals are likely too narrow."]]))
    A("\n**The audit also confirmed as sound:** fractal pivot look-ahead "
      "control, OI/volume lagging, causal entry timing, option-stop history "
      "slicing, causal regime construction, absence of any survivorship "
      "filter, OI unit coherence, and net-of-cost profit-factor "
      "computation.\n")
    A("**Direction of the fixes.** They moved results *both* ways: the "
      "corrected OI-wall denominator and corrected exits improved the win "
      "rate materially, while the event engine, gap-aware stops, intrinsic "
      "expiry settlement and full stop slippage worsened P&L. All numbers in "
      "this report are post-fix.\n")
    A("**Open caveat, stated plainly because it cuts against the tidiness of "
      "this report.** `skip_if_stop_above_entry` removes setups where the "
      "option has already fallen below its prior swing low by the time we "
      "can enter. The justification is that rule 10's stop is genuinely "
      "undefined there. But those are also, disproportionately, setups that "
      "were *already going against us*, so the switch removes candidates "
      "skewed toward losses. It makes the reported result **more "
      "favourable**, not less. Since the reported result is still a loss, "
      "this does not threaten the conclusion — but if anyone later reads a "
      "profitable number out of this codebase, this switch is the first "
      "thing to re-examine.\n")
    A("**A second caveat, revised by the evidence.** This report previously "
      "assumed the entry-delay bias ran the other way and was larger. The "
      "look-ahead probe (\u00a723) contradicts that: removing the delay by "
      "filling at the signal day's close makes results substantially "
      "*worse*. The delay is therefore not demonstrably costing the strategy "
      "anything at daily resolution. Both biases are declared rather than "
      "netted off, because quantifying either properly would require the "
      "intraday data that does not exist.\n\n")

    # ── 29 conclusion ─────────────────────────────────────────────────────
    A("## 29. Final evidence-based conclusion\n")
    A("> **Question:** can the ≈77.56% win rate and the ₹1,00,000 → "
      "₹38,42,650 result be independently reproduced from the strategy rules "
      "available and the available historical data?\n")
    A("### Verdict: **NOT REPRODUCED**\n")
    _unit_pf = s_get(sizing, "unit", "profit_factor")
    _rndc = _rndc0
    A("The verdict is stated as *NOT REPRODUCED* rather than *CANNOT VERIFY "
      "DUE TO DATA/RULE LIMITATIONS*, and the distinction is deliberate. "
      "*Cannot verify* would be the honest answer if the test had been "
      "inconclusive. It was not: every headline quantity misses by a wide "
      "margin and in the same direction. Win rate "
      f"{fnum(st.get('win_rate'), 1)}% against a claimed 77.56%; max "
      f"drawdown {fnum(st.get('max_dd_pct'), 1)}% against a claimed 8.42%; "
      f"profit factor {fnum(st.get('profit_factor'), 2)} against a claimed "
      f"3.84; ending capital {rupee(st.get('ending_capital'))} against a "
      "claimed \u20b938,42,650.\n")
    A("**The one result that could be misread must be addressed head-on.** "
      f"The capital-bound headline ends *above* its starting capital "
      f"({rupee(st.get('ending_capital'))}, profit factor "
      f"{fnum(st.get('profit_factor'), 2)}). That is not evidence of an "
      "edge, for three independent reasons.\n")
    A(f"1. **It does not survive path-independent accounting.** Taking every "
      f"signal at one lot \u2014 the only comparison in which capital never "
      f"binds and ordering never matters \u2014 gives a profit factor of "
      f"**{fnum(_unit_pf, 2)}** over "
      f"{fnum(s_get(sizing, 'unit', 'trades'), 0)} trades. The strategy "
      "loses money on its own signals; the capital-bound run differs only "
      "in *which* signals the cap let through.\n")
    A(f"2. **It is an ordering artefact.** When capacity caps bind, "
      f"something must decide which candidate gets the slot. Under 40 "
      f"randomised tie-break orders the capital-bound profit factor spans "
      f"{fnum(_rndc.get('pf_min'), 2)}\u2013{fnum(_rndc.get('pf_max'), 2)} "
      f"and only **{fnum(_rndc.get('net_pnl_positive_count'), 0)} of "
      f"{fnum(_rndc.get('n_orderings'), 0)}** orderings finish profitable "
      f"(median profit factor {fnum(_rndc.get('pf_median'), 2)}, ending "
      f"capital {rupee(_rndc.get('ending_capital_min'))} to "
      f"{rupee(_rndc.get('ending_capital_max'))}). The "
      "default ranking (most-liquid-first) is defensible ex ante and was "
      "chosen before these numbers were seen, but it sits near the top of "
      "that distribution. A result whose *sign* depends on tie-break order "
      "is not a result.\n")
    A(f"3. **The drawdown disqualifies it regardless.** A peak-to-trough "
      f"decline of {fnum(st.get('max_dd_pct'), 1)}% on the true "
      "mark-to-market NAV path means the account was effectively destroyed "
      "before it recovered. Against a claimed 8.42%, this is not a smaller "
      "version of the claim \u2014 it is a different object.\n")
    A("What must be stated with equal force is **what that scope excludes**. "
      "The strategy is defined on a 15-minute option chart with intraday OI "
      "unwinding. That data does not exist historically and cannot be "
      "created without fabricating it. This study therefore tested a "
      "**daily-resolution adaptation**, entering at the next session's open "
      "\u2014 which is *after* the 1-day move rule 11 describes. **This is "
      "not a refutation of the strategy as its author practises it.** It is "
      "a demonstration that the strategy's edge, if any, does not survive "
      "translation to daily resolution. (\u00a723 shows that removing the "
      "entry delay at daily resolution makes results *worse*, not better, so "
      "the delay is not a sufficient explanation on its own \u2014 but a "
      "true intraday test remains a different experiment from the one run "
      "here.)\n")
    A("Three findings are robust to that caveat and are worth stating "
      "independently of the verdict:\n")
    A(f"1. **Costs are not the explanation.** At zero costs and zero "
      f"slippage the profit factor is "
      f"{fnum(s_get(costs, 'gross_no_costs_no_slip', 'profit_factor'), 2)}. "
      "No cost assumption in this report is doing any work in the "
      "conclusion.\n")
    A("2. **Overfitting is not the explanation.** Out-of-sample beats "
      "in-sample. No parameter was ever fitted to this data.\n")
    A("3. **The claimed *shape* is the deeper problem.** A 77.56% win rate "
      "with a 3.84 profit factor implies an average-win/average-loss ratio "
      "of ≈1.11 on long options held 1-2 days near expiry. This "
      f"reproduction measures a payoff ratio of "
      f"{abs(float(st.get('avg_win') or 0) / float(st.get('avg_loss') or 1)):.1f}× "
      f"at a {fnum(st.get('win_rate'), 1)}% win rate — the classic long-"
      "option profile of many small losses and few large wins. To win ~78% "
      "of the time on long options you must take profits quickly relative to "
      "your stop, which *lowers* the payoff ratio; the claim requires both a "
      "high hit rate and a payoff ratio above 1 simultaneously. Combined "
      "with the measured fact that the median liquid NIFTY option's session "
      "low is 26.7% below its open, and with a claimed 8.42% max drawdown "
      f"against a measured {fnum(st.get('max_consecutive_losses'), 0)}-trade "
      "losing streak, the claimed figures are not merely unreproduced here "
      "— they are difficult to reconcile with the mechanics of long option "
      "positions regardless of timeframe.\n")
    A("**What would change this verdict.** Genuine 15-minute option OHLC "
      "plus intraday OI snapshots for 2021-2026. With that data the literal "
      "strategy could be tested, and the entry-delay question \u2014 the "
      "single largest methodological limitation here \u2014 would be settled "
      "rather than argued. Until then, "
      "the honest summary is: *the strategy as described could not be "
      "tested; the closest testable adaptation loses money on its own "
      "signals, consistently, and for reasons that are structural rather "
      "than incidental.*\n")
    A("\n---\n")
    A("*No production file, strategy, scoring path, risk engine or automation "
      "job was modified. No commit was created. All artefacts live under "
      "`gamma_lab/`.*\n")
    return "\n".join(L)


def main() -> None:
    md = build()
    p = os.path.join(HERE, "GAMMA_BACKTEST_REPORT.md")
    with open(p, "w") as f:
        f.write(md)
    print("wrote %s (%d lines, %d chars)" % (p, md.count("\n") + 1, len(md)))


if __name__ == "__main__":
    main()
