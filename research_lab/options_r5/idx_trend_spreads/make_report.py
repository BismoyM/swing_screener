"""
make_report.py -- deliverables from the saved outputs: trades.csv, yearly.csv, monthly_last3y.csv,
report.md.  Presentation only (the one structural table is rebuilt from entry-day data).

ai_assisted: true
"""
import json
import math

import numpy as np
import pandas as pd

import configs as C
import its_engine as E
import its_lib as L

pd.set_option("display.width", 250)
pre = json.load(open("prereg.json"))
sel = json.load(open("selection.json"))
oos = json.load(open("oos_pick.json"))
bar = json.load(open("bar.json"))
PICK = sel["pick"]
CAP = 200_000.0

# ------------------------------------------------------------------ trades.csv
ti = pd.read_csv("pick_is_trades.csv").assign(period="IS")
to = pd.read_csv("oos_pick_trades.csv").drop(columns=["slip"]).assign(period="OOS")
tr = pd.concat([ti, to], ignore_index=True)
tr["credit_rs"] = (tr["credit"] * tr["units"]).round(2)
tr["exit_cost_rs"] = (tr["exit_cost"] * tr["units"]).round(2)
cols = ["period", "config", "symbol", "side", "entry_date", "exit_date", "expiry", "sessions_entry", "dte_entry",
        "short_strike", "long_strike", "legs", "width", "lots", "lot_size", "units", "credit_raw", "credit",
        "credit_rs", "exit_cost", "exit_cost_rs", "gross", "charges", "net", "reason", "max_loss", "margin",
        "spot_entry", "spot_exit", "iv_td", "rv20", "vrp_td", "sd_pts", "st_T200", "st_S50", "st_BOTH",
        "min_leg_vol", "min_leg_oi_lots", "missing_marks", "checks"]
tr[cols].assign(ai_assisted=True).to_csv("trades.csv", index=False)

# ------------------------------------------------------------------ yearly.csv
tr["exit_month"] = tr["exit_date"].str[:7]
yrows = []
for y in ("2021", "2022", "2023", "2024", "2025", "2026"):
    g = tr[tr["exit_date"].str[:4] == y]
    m = g.groupby("exit_month")["net"].sum()
    net = float(g["net"].sum())
    yrows.append(dict(year=int(y), trades=len(g), wins=int((g["net"] > 0).sum()),
                      win_pct=round(100 * float((g["net"] > 0).mean()), 1) if len(g) else 0.0,
                      net_rs=round(net, 0), start_value=CAP, end_value=round(CAP + net, 0),
                      return_pct=round(100 * net / CAP, 2), positive_months=int((m > 0).sum()),
                      negative_months=int((m < 0).sum()), worst_trade=round(float(g["net"].min()), 0) if len(g) else 0.0,
                      note="partial: to 2026-09-18 (data end)" if y == "2026" else ""))
yearly = pd.DataFrame(yrows)
yearly.assign(ai_assisted=True).to_csv("yearly.csv", index=False)

# ------------------------------------------------------------------ monthly_last3y.csv
months = list(pd.period_range("2023-11", "2026-09", freq="M").astype(str))
v = CAP
mrows = []
for mth in months:
    g = tr[tr["exit_month"] == mth]
    net = float(g["net"].sum())
    v = v * (1.0 + net / CAP)
    mrows.append(dict(month=mth, trades_closed=len(g), wins=int((g["net"] > 0).sum()), net_rs=round(net, 0),
                      running_value=round(v, 0)))
monthly = pd.DataFrame(mrows)
monthly.assign(ai_assisted=True).to_csv("monthly_last3y.csv", index=False)

# ------------------------------------------------------------------ inputs for the report
isr = pd.read_csv("is_results.csv")
grid = pd.read_csv("postpick_oos_results.csv")
nbr = pd.read_csv("neighbours.csv")
sens = pd.read_csv("sensitivities.csv")
fv = pd.read_csv("filter_value.csv")
s_is = sel["pick_is"]
s_oos = oos["oos_1x"]

is_all = pd.read_csv("is_trades_all.csv.gz")
is_all = is_all[is_all["slip"] == "1x"].assign(period="IS")
oos_all = pd.read_csv("postpick_oos_trades_all.csv.gz").assign(period="OOS")
allt = pd.concat([is_all, oos_all], ignore_index=True)
ctl = allt[allt["config"].str.startswith("C-")]

# structural: share of window-days where one lot fits the Rs15k cap
mkt = L.Market()
tab = L.build_table(mkt, "2021-01-01", mkt.data_end)
fit = []
for s in mkt.syms:
    for d, row in tab[s].items():
        for (side, k), c in row["cand"].items():
            if c["legs"] is None:
                continue
            cr = L.slip_fill(c["px"][0], "SELL") - L.slip_fill(c["px"][1], "BUY")
            ml = (c["width"] - cr) * c["lot"]
            fit.append(dict(sym=s, year=d[:4], win="9-21" if row["n"] >= 9 else "4-8", k=k,
                            fits=(0 < cr < c["width"]) and ml <= E.MAX_LOSS_CAP, ml=ml, lot=c["lot"]))
fit = pd.DataFrame(fit)
fit_tab = (fit.groupby(["year", "win"])["fits"].mean() * 100).unstack("win").round(0)
ml_tab = fit.groupby(["year", "win"])["ml"].median().unstack("win").round(0)


def md(df, index=True):
    """Markdown table without the optional 'tabulate' dependency."""
    d = df.reset_index() if index else df.copy()
    cols = [str(c) for c in d.columns]

    def fmt(v):
        if isinstance(v, float):
            if not math.isfinite(v):
                return ""
            return f"{v:,.0f}" if abs(v) >= 1000 else (f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{v:.0f}")
        return str(v).replace("|", "\\|")
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in d.itertuples(index=False):
        out.append("| " + " | ".join(fmt(v) for v in r) + " |")
    return "\n".join(out)


def money(x):
    return f"Rs{x:,.0f}"


def pct(x):
    return f"{x:.1f}%"


L_ = []
w = L_.append
yrs_line = ", ".join(f"{r.year}: {money(r.net_rs)} ({r.trades} trades, {r.win_pct:.0f}% won)" for r in yearly.itertuples())
end_3y = monthly["running_value"].iloc[-1]
neg_m = int((monthly["net_rs"] < 0).sum())
pos_m = int((monthly["net_rs"] > 0).sum())
t_tr = grid[grid["kind"] == "trend"]
best_oos = t_tr.sort_values("OOS_net", ascending=False).iloc[0]
both_pos = t_tr[(t_tr["IS_net"] > 0) & (t_tr["OOS_net"] > 0)]
pick_fv = fv[fv["config"] == PICK].iloc[0]

w("# Trend-conditioned index credit spreads (NIFTY + BANKNIFTY monthly) -- options round 5")
w("")
w("ai_assisted: true  |  folder: research_lab/options_r5/idx_trend_spreads/  |  account: Rs2,00,000  |  data: local EOD, 2021-01-01..2026-09-18")
w("")
w("## Verdict (plain English)")
w("")
w(f"**FAIL.** Selling a monthly NIFTY/BANKNIFTY credit spread on the side the trend points to does not make money, "
  f"in-sample or out-of-sample. It wins often, but it loses money.")
w("")
w(f"* **No config passed even the in-sample bar.** All 48 trend-conditioned configs lost money or broke even in 2021-23. "
  f"The best made {money(t_tr['IS_net'].max())} in three years ({t_tr['IS_pct_per_year'].max():.2f}%/yr). The pre-registered "
  f"fallback therefore picked the \"closest\" config, `{PICK}`. In words: use the 50-day-average slope as the trend; "
  f"sell a put spread in an uptrend and a call spread in a downtrend; short strike 0.75 SD out, wing 0.5 SD further; "
  f"enter 4-8 sessions before the monthly expiry, only if IV_td - RV20 >= 0; hold to expiry; stop at a loss of 2x the credit.")
w(f"* **Its one out-of-sample pass (2024-01..2026-09):** {s_oos['trades']} trades, {s_oos['win']:.1f}% won, net "
  f"{money(s_oos['net'])} ({s_oos['pct_per_year']:.2f}%/yr on Rs2L). Max drawdown {money(s_oos['max_dd'])}, worst month "
  f"{money(s_oos['worst_month'])}, {s_oos['trades_per_year']:.1f} trades/yr. "
  f"In-sample (2021-23): {s_is['trades']} trades, {s_is['win']:.1f}% won, {money(s_is['net'])} ({s_is['pct_per_year']:.2f}%/yr).")
w("* **High win rate, losing money.** The >=70% win bar holds in both periods. But the average win is only "
  "~Rs1.7-1.8k (one lot, ~Rs1.8k credit) and the average loss is ~Rs5.5-6.4k (2x-credit stops, often gapped "
  "through at the close). Break-even therefore needs ~76-78% wins, and the strategy wins 71-75%. "
  "This is the same trade-off as the round-3 condors.")
w(f"* **Calendar years on Rs2L:** {yrs_line}. Only 3 of 6 years were positive. "
  f"Over the last 3 years (Rs2L at 31-Oct-2023, compounding monthly) it ends at {money(end_3y)} "
  f"({pos_m} positive / {neg_m} negative months).")
w(f"* **The trend filter has negative value.** Each trend config was compared with the same spreads without the "
  f"filter (UP vs bull-put-always, TS vs both-sides). The filter improved net per trade in BOTH periods for only "
  f"{int(fv['adds_value_both_periods_per_trade'].sum())} of 48 configs, and total net for "
  f"{int(fv['adds_value_both_periods_total'].sum())} of 48. On average it cost Rs{-fv['IS_d_per_trade'].mean():.0f} per trade "
  f"in-sample and Rs{-fv['OOS_d_per_trade'].mean():.0f} out-of-sample. Inside the unfiltered controls, the "
  f"'with-trend' trades lost in both periods. Puts sold while NIFTY/BANKNIFTY was above its 200-DMA lost about "
  f"Rs580-670 per trade, while puts sold below it made money and calls sold above it made a little "
  f"(Rs45/trade IS, Rs404/trade OOS). "
  f"\"Sell the side the trend points to\" is backwards on these spreads. That last point is post-hoc and is not a validated rule.")
w(f"* **It cannot scale on Rs2L.** The cap is Rs15,000 max loss per position, and a 0.5-SD-wide monthly spread is "
  f"wide. Since the Nov-2024 lot increase, one lot of a 9-21-session spread fits the cap on only "
  f"{fit_tab.loc['2025', '9-21']:.0f}% (2025) / {fit_tab.loc['2026', '9-21']:.0f}% (2026) of days, and positions are 1 lot. "
  f"Even a year with every trade a full winner earns about Rs1.8k x ~20 trades = ~Rs35k gross.")
w(f"* **Best of the rest (post-pick, not selectable):** the best trend config out-of-sample made "
  f"{money(best_oos['OOS_net'])} ({best_oos['OOS_pct_per_year']:.2f}%/yr; `{best_oos['config']}`). It lost "
  f"{money(best_oos['IS_net'])} in-sample. Only {len(both_pos)} of 48 configs were net-positive in both periods "
  f"(`S50|UP|k1|w9-21|ptN|g0` and `BOTH|UP|k1|w9-21|ptN|g0`, which took identical trades in-sample: +Rs0.4k IS, "
  f"+Rs5.7-7.0k OOS, ~1%/yr). "
  f"Nothing here beats the live paper condor's ~+2.3%/yr in both periods, let alone 10%/yr.")
w("* **Recommendation:** do not paper-trade or fund this family. Keep the existing condor book as the options data collector.")
w("")
w("## Pass bar (pre-registered, applied literally to the pick)")
w("")
w("| # | criterion | result | detail |")
w("|---|---|---|---|")
for k, c in bar["checks"].items():
    w(f"| {k[0]} | {k[2:]} | {'PASS' if c['passed'] else 'FAIL'} | {c['detail']} |")
w("")
w(f"Verdict rule: PASS needs all six; NEAR_MISS needs criterion 1 and net > 0 in both periods. Net is negative in both "
  f"periods -> **{bar['verdict']}**.")
w("")
w("## What was tested")
w("")
w("* **Instruments:** NIFTY and BANKNIFTY monthly contracts only (the front monthly of each calendar month, as in round 3), "
  "one shared Rs2L account. Defined-risk vertical credit spreads only.")
w("* **Trend states (day-d close):** T200 = close above/below the 200-DMA; S50 = 50-DMA higher/lower than 20 sessions ago; "
  "BOTH = both agree (otherwise neutral). NIFTY uses the official close. BANKNIFTY uses the panel close (2021-23 is a "
  "put-call-parity reconstruction), back-filled for 2019-06..2020-12 with a 13-bank basket so that the 200-DMA exists "
  "on day one. Validation (bn_backfill_check.out): out-of-window daily-return correlation 0.995, trend-state agreement "
  "98-99%. A sensitivity without the back-fill is reported.")
w("* **Side rules:** TS = put spread in an uptrend, call spread in a downtrend, nothing when neutral. UP = put spread in an "
  "uptrend, otherwise nothing.")
w("* **Spread:** short strike 0.75 or 1.0 SD OTM, long wing a further 0.5 SD (SD = PCP spot x ATM IV_td x "
  "sqrt(sessions/252)). Strikes must be within max(1.5 steps, 0.1 SD) of target. IV is Black-76 on a trading-day clock, "
  "the same unit as RV20.")
w("* **Entry:** window 9-21 or 4-8 sessions to expiry, at the day-d settle. At most one open position per index; "
  "re-entry while flat is allowed, but not on an exit day. Optional gate: IV_td - RV20 >= 0.")
w("* **Exits (EOD only):** stop when the loss reaches 2x the credit. Optional profit-take at 50% of credit. Both are "
  "checked at the close from the day after entry, on screened marks; otherwise cash-settled at FSP.")
w("* **Costs:** slippage max(1% of premium, Rs0.05) per leg per fill; 2x = max(2%, Rs0.10). Charges come from "
  "gamma_lab.costs.option_charges per leg with the dated STT schedule and Rs20/order, plus 0.15% sale STT from "
  "2026-04-01 (conservative) and exercise STT on long ITM legs at expiry (0.125%; 0.15% from 2026-04, conservative).")
w("* **Risk:** lots = floor(Rs15,000 / max loss per lot); skip if one lot exceeds the cap. Margin per position = width x units "
  "+ 2% of notional (+2% for expiries from 2024-11-20, reserved for expiry day). Total margin <= Rs1.8L.")
w("* **Liquidity:** every leg passes the bmc_lib no-arbitrage + put-call-parity screens, with volume >= 50 lots and "
  "OI >= 50 lots on the entry day. Stop marks must pass the price screens; otherwise the next clean day is used.")
w("* **Grid (prereg.json):** 3 trend states x 2 side rules x the half-fraction (I = -ABCD) of short SD x window x "
  "profit-take x gate = 48 trend configs, plus 16 controls (the same 8 spread settings without the trend filter: C-P = bull put "
  "always, C-B = both sides) = 64. The full 96-combination grid would exceed the 64 cap; the half-fraction keeps every value "
  "of every axis. The four out-of-fraction neighbours of the pick were run post-pick.")
w(f"* **Procedure:** prereg.json written {pre['written_at']} (sha256 of the 7 code files inside), after structural checks "
  f"only (explore_structure.out, smoke_test.out). The IS run (run_is.out) covers 64 configs x 2 slippages on 2021-01..2023-12, "
  f"and selection.json was written {sel['written_at']}. A dry run of the OOS scripts on IS dates (dry_*) came next. "
  f"The ONE OOS pass ran at {open('oos_pass.started').read().split()[0]} (oos_pass.out). The post-pick diagnostics "
  f"(postpick.out) and post-hoc descriptive diagnostics (diag_posthoc.out, audit_trades.out) followed.")
w("")
w("## The pick: in-sample vs out-of-sample")
w("")
w("| period | trades | win % | net Rs | %/yr on Rs2L | max DD (daily MTM) | worst month | trades/yr | net at 2x slip |")
w("|---|---|---|---|---|---|---|---|---|")
w(f"| IS 2021-01..2023-12 | {s_is['trades']} | {s_is['win']:.1f} | {s_is['net']:,.0f} | {s_is['pct_per_year']:.2f} | "
  f"{s_is['max_dd']:,.0f} | {s_is['worst_month']:,.0f} | {s_is['trades_per_year']:.1f} | {s_is['net_2x']:,.0f} |")
w(f"| OOS 2024-01..2026-09-18 | {s_oos['trades']} | {s_oos['win']:.1f} | {s_oos['net']:,.0f} | {s_oos['pct_per_year']:.2f} | "
  f"{s_oos['max_dd']:,.0f} | {s_oos['worst_month']:,.0f} | {s_oos['trades_per_year']:.1f} | {oos['oos_2x']['net']:,.0f} |")
w("")
p = tr.copy()
w("Exit mix: " + "; ".join(
    f"{per}: {int((g['reason'] == 'expiry').sum())} held to expiry ({100 * (g[g['reason'] == 'expiry']['net'] > 0).mean():.0f}% "
    f"of them won), {int((g['reason'] == 'stop').sum())} stopped (avg {money(g[g['reason'] == 'stop']['net'].mean())})"
    + (f", {int((g['reason'].isin(['split_end', 'data_end'])).sum())} closed at a split end" if g['reason'].isin(['split_end', 'data_end']).any() else "")
    for per, g in p.groupby("period")) + ".")
w(f"Typical position: {int(p['lots'].median())} lot, credit ~{money((p['credit'] * p['units']).median())}, max loss "
  f"~{money(p['max_loss'].median())}, charges ~{money(p['charges'].median())} per trade, margin ~{money(p['margin'].median())}.")
w("")
w("### Calendar years (each year starting from Rs2L; yearly.csv)")
w("")
w(md(yearly[["year", "trades", "wins", "win_pct", "net_rs", "end_value", "positive_months", "negative_months", "worst_trade", "note"]], index=False))
w("")
w("### Last 3 years, month by month (Rs2L at 31-Oct-2023, compounding; monthly_last3y.csv)")
w("")
w(md(monthly, index=False))
w("")
w("## The whole grid (IS = selection data; OOS = post-pick diagnostic, never used for selection)")
w("")
show = grid[["config", "IS_trades", "IS_win", "IS_net", "IS_net_2x", "OOS_trades", "OOS_win", "OOS_net", "OOS_net_2x",
             "OOS_pct_per_year", "OOS_max_dd"]].copy()
show = show.rename(columns={"IS_net_2x": "IS_net2x", "OOS_net_2x": "OOS_net2x", "OOS_pct_per_year": "OOS_%/yr"})
for c_ in ("IS_net", "IS_net2x", "OOS_net", "OOS_net2x", "OOS_max_dd"):
    show[c_] = show[c_].round(0)
w(md(show, index=False))
w("")
rc = bar["rank_corr"]
w(f"* IS net > 0: {int((t_tr['IS_net'] > 0).sum())}/48 trend configs; OOS net > 0: {int((t_tr['OOS_net'] > 0).sum())}/48 "
  f"({int((t_tr['OOS_net_2x'] > 0).sum())}/48 at 2x slippage). Controls: IS {int((grid[grid.kind == 'control']['IS_net'] > 0).sum())}/16, "
  f"OOS {int((grid[grid.kind == 'control']['OOS_net'] > 0).sum())}/16.")
w(f"* Trend configs with win >= 70% in both periods: {int(((t_tr['IS_win'] >= 70) & (t_tr['OOS_win'] >= 70)).sum())}/48. The win "
  f"rate comes from the structure; profit does not.")
w(f"* Spearman rank correlation, IS selection score vs OOS net (48 trend configs): {rc['trend48_score_vs_oos_net']:.2f}; "
  f"IS net vs OOS net: {rc['trend48_is_net_vs_oos_net']:.2f} (all 64: {rc['all64_is_net_vs_oos_net']:.2f}). The ranking "
  f"carried over, but a ranking of losers: the IS-best configs were the least-bad OOS.")
w("* Mean net by axis level (trend configs, IS / OOS): the 9-21 window, 1.0 SD shorts, no profit-take, the gate and the "
  "S50 state were each 'less bad'. The 9-21 window is less bad partly because the Rs15k cap blocks most of its entries.")
w("")
w("## Does the trend filter add value? (pre-registered control comparison)")
w("")
w(f"* Pick vs its matched control `{pick_fv['control']}`: per trade IS {pick_fv['IS_per_trade']:.0f} vs "
  f"{pick_fv['IS_ctrl_per_trade']:.0f}, OOS {pick_fv['OOS_per_trade']:.0f} vs {pick_fv['OOS_ctrl_per_trade']:.0f}; total IS "
  f"{money(pick_fv['IS_net'])} vs {money(pick_fv['IS_ctrl_net'])}, OOS {money(pick_fv['OOS_net'])} vs "
  f"{money(pick_fv['OOS_ctrl_net'])}. The filter made the pick worse in both periods.")
w(f"* Across the 48 trend configs, the filter beat its control in BOTH periods for {int(fv['adds_value_both_periods_per_trade'].sum())}/48 "
  f"configs per trade and {int(fv['adds_value_both_periods_total'].sum())}/48 on total net. The mean difference was "
  f"Rs{fv['IS_d_per_trade'].mean():.0f}/trade IS and Rs{fv['OOS_d_per_trade'].mean():.0f}/trade OOS.")
w("* Inside the 16 unfiltered controls (pooled), split by side and by the trend state at entry (diag_posthoc.out):")
w("")
rows_ = []
for st in ("T200", "S50"):
    c_ = ctl.assign(trend=np.where(ctl["st_" + st] == 1, "up", np.where(ctl["st_" + st] == -1, "down", "neutral")))
    g = c_.groupby(["period", "side", "trend"])["net"].agg(["count", "sum", "mean"]).reset_index()
    g["state"] = st
    rows_.append(g)
sp = pd.concat(rows_)
sp = sp[sp["trend"] != "neutral"].rename(columns={"count": "trades", "sum": "net_rs", "mean": "per_trade"})
sp["net_rs"] = sp["net_rs"].round(0)
sp["per_trade"] = sp["per_trade"].round(0)
w(md(sp[["state", "period", "side", "trend", "trades", "net_rs", "per_trade"]], index=False))
w("")
w("  Puts sold in an uptrend (the trend rule's main trade) lost in both periods on both trend measures. Puts sold below the "
  "200-DMA and calls sold above it made money in both periods. This is a post-hoc description of 16 overlapping "
  "configs (heavily correlated trades). It is a hypothesis at most, not a strategy.")
w("")
w("## Sensitivities of the pick (pre-registered; informational)")
w("")
w(md(sens.round({"win": 1, "net": 0, "pct_per_year": 2, "max_dd": 0, "worst_month": 0, "trades_per_year": 1, "worst_trade": 0}), index=False))
w("")
w("* t+1 entry (next day's settle) makes both periods much worse (IS -46.2k, OOS -36.9k). Entry-day margin (no "
  "expiry-day reservation) lets more trades in OOS and loses more (-24.0k). Without the BANKNIFTY back-fill, IS is "
  "-20.3k, so the back-fill does not drive the result. Both indices lose separately.")
w("")
w("## Neighbours of the pick (criterion 6, post-pick)")
w("")
w(md(nbr.round({"IS_win": 1, "IS_net": 0, "OOS_win": 1, "OOS_net": 0, "OOS_pct_per_year": 2}), index=False))
w("")
w("## Structural constraint: the Rs15k max-loss cap vs 0.5-SD-wide monthly spreads")
w("")
w("Share of window-days on which ONE lot of the spread fits the Rs15,000 cap (both indices, both sides, both SDs; %):")
w("")
w(md(fit_tab))
w("")
w("Median 1-lot max loss (Rs):")
w("")
w(md(ml_tab))
w("")
w("Lots went from NIFTY 25-50 / BANKNIFTY 15-25 (2021-24) to 65-75 / 30-35 (2025-26). Wider SD in rupees plus bigger lots "
  "means the early-cycle window is mostly untradable on Rs2L at a Rs15k risk cap. Profit per winning trade stays "
  "~Rs1.5-2k, so 10%/yr (Rs20k/yr) would need ~90% wins at ~20 trades/yr.")
w("")
w("## Caveats")
w("")
w("* EOD data only. Entries are at the day-d settle (last-30-minute VWAP) using day-d closes for the trend/IV/RV decision "
  "(the round-3 convention; a live engine deciding at ~15:00 sees slightly different numbers). Stops and profit-takes are "
  "checked at the close, never on the entry day. Intraday stop-outs and reversals are invisible, and a gap through the "
  "stop is filled at the next close (e.g. BANKNIFTY Sep-2023 sat 2 points under the stop, then gapped to 2.3x it).")
w("* 2021-23 BANKNIFTY closes are put-call-parity reconstructions, and its 2020 history is a bank-basket back-fill "
  "(validated; the no-back-fill sensitivity is close). NIFTY uses the official close.")
w("* Settles of thin strikes can be stale even after the no-arb / parity screens. The 50-lot volume / OI floor removes "
  "most of this; the pick's minimum entry-leg volume was "
  f"{int(tr['min_leg_vol'].min())} lots.")
w("* Margin is a SPAN proxy (width x units + exposure), reserving the expiry-day exposure margin for 2024-11-20+ expiries. "
  "A broker's real figure may differ. The sensitivity without the reservation is worse, not better.")
w("* The 2026-04 STT rise (0.15% on option sales and exercise) is applied conservatively and was not independently verified.")
w("* The grid is a half-fraction. Out-of-fraction combinations were not run except the pick's 4 neighbours, and every one "
  "of those also lost money in-sample.")
n_end = int(tr["reason"].isin(["data_end", "split_end"]).sum())
w("* Positions still open on the last IS day (2023-12-29) or on 2026-09-18 are closed at that day's marks with slippage; "
  + ("none of the pick's trades was open on either date (its 4-8-session window positions are short-lived)." if n_end == 0
     else f"{n_end} of the pick's trades were closed this way."))
w("* Small samples: 65 IS and 47 OOS trades for the pick. One or two gap-through stops move a year by Rs10-20k.")
w("")
w("## If someone still wanted to paper-trade it (not recommended)")
w("")
w("A live paper engine would need the NIFTY and BANKNIFTY front-monthly option chains: about 15-25 strikes around "
  "+/-1.5 SD per side, with LTP/bid/ask/volume/OI, taken once a day at ~15:00-15:10 inside the entry window. That is "
  "~60-100 quotes per index per day when a decision is due, plus 2 quotes per open leg at ~15:20 for the stop check. "
  "It would also need the official index closes (200-DMA / 50-DMA slope / RV20), a trading-session calendar for sessions "
  "to expiry, and the PCP spot for SD. Risk limits: one open spread per index, Rs15k max loss per position (skip if one "
  "lot exceeds), total margin <= Rs1.8L with the expiry-day exposure margin reserved, no entry on the day of an exit, "
  "and cash settlement at the official close on expiry day.")
w("")
w("## Files")
w("")
w("Every file in this folder is AI-generated (ai_assisted: true). Code, prereg.json, this report and the three deliverable CSVs "
  "carry the tag; machine outputs of the frozen scripts (selection.json, oos_pick.json, bar.json, *.out, intermediate CSVs) "
  "are left exactly as the hashed code wrote them.")
w("")
w("* prereg.json, selection.json, oos_pick.json, oos_pass.started, bar.json: pre-registration, IS selection, the single OOS pass, verdict")
w("* trades.csv (every trade of the pick, IS+OOS), yearly.csv, monthly_last3y.csv")
w("* is_results.csv, is_trades_all.csv.gz, is_equity_all.csv.gz (IS, all 64 configs, 1x/2x); postpick_oos_results.csv, "
  "postpick_oos_trades_all.csv.gz (post-pick OOS grid); neighbours.csv, sensitivities.csv, filter_value.csv, with_vs_counter.csv")
w("* code: its_lib.py (data, IV, spreads, costs), its_engine.py (engine, stats), configs.py (grid, selection rule), common.py, "
  "run_is.py, oos_pass.py, postpick.py, write_prereg.py; checks: bn_backfill_check.py, explore_structure.py, smoke_test.py; "
  "post-hoc: diag_posthoc.py, audit_trades.py; this report: make_report.py (outputs *.out)")
open("report.md", "w").write("\n".join(L_) + "\n")
print("written trades.csv, yearly.csv, monthly_last3y.csv, report.md")
print(yearly.to_string(index=False))
print(monthly.tail(12).to_string(index=False))
